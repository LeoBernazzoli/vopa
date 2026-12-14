"""Quality Validator — Haiku 4.5 rubric check for generated modules.

Evaluates each module against 7 dimensions using Claude Haiku 4.5
(cost-efficient) and optionally triggers regeneration for failing modules.

Dimensions:
  1. Accuracy — factual correctness vs source entities/relations
  2. Completeness — covers assigned entities from structure
  3. Pedagogical soundness — follows Gagné template, appropriate Bloom level
  4. Readability — sentence length, vocabulary for target audience
  5. Coherence — logical flow, transitions
  6. Engagement — hooks, examples, real-world connections
  7. Assessment alignment — quiz matches content, appropriate difficulty
"""

from __future__ import annotations

import json
import logging
import uuid

import redis.asyncio as aioredis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.config import get_settings
from backend.models.material import Material, MaterialModule
from backend.services.llm import call_llm
from backend.services.sse import publish_material_progress

logger = logging.getLogger(__name__)

DIMENSIONS = [
    "accuracy",
    "completeness",
    "pedagogical_soundness",
    "readability",
    "coherence",
    "engagement",
    "assessment_alignment",
]

# Thresholds
PASS_THRESHOLD = 0.7
FLAG_THRESHOLD = 0.5  # below this → flag_for_review


# ---------------------------------------------------------------------------
# Prompt builder
# ---------------------------------------------------------------------------

def _build_validation_prompt(
    module: MaterialModule,
    material: Material,
    module_spec: dict,
) -> list[dict]:
    """Build messages for the quality validation LLM call."""
    config = material.config or {}
    audience = config.get("audience", "professionals")
    language = config.get("language", "Italian")
    bloom_target = module_spec.get("bloom_target", "understand")
    entities = module_spec.get("entities", [])

    system_prompt = f"""You are a strict quality evaluator for educational content on the VOPA platform.
Evaluate the module content against 7 dimensions. Be critical and precise.

## Context
- Target audience: {audience}
- Language: {language}
- Bloom's taxonomy target: {bloom_target}
- Assigned entities to cover: {', '.join(entities) if entities else 'Not specified'}

## Scoring
Rate each dimension from 0.0 to 1.0 (two decimal places).

## Dimensions
1. **accuracy** — Factual correctness. Are claims grounded in the assigned entities? Any hallucinations?
2. **completeness** — Does the module cover ALL assigned entities: {', '.join(entities[:10]) if entities else 'N/A'}?
3. **pedagogical_soundness** — Does it follow Gagné's 9 Events structure? Is the Bloom level appropriate ({bloom_target})?
4. **readability** — Appropriate sentence length and vocabulary for {audience}? Clear explanations?
5. **coherence** — Logical flow between sections? Good transitions? No abrupt jumps?
6. **engagement** — Has hooks, real-world examples, scenarios? Avoids dry/textbook tone?
7. **assessment_alignment** — Do knowledge checks test the actual content taught? Appropriate difficulty?

## Output
Return ONLY valid JSON (no markdown fences, no extra text):
{{
  "overall_score": <float 0.0-1.0>,
  "dimensions": {{
    "accuracy": <float>,
    "completeness": <float>,
    "pedagogical_soundness": <float>,
    "readability": <float>,
    "coherence": <float>,
    "engagement": <float>,
    "assessment_alignment": <float>
  }},
  "issues": ["<specific actionable issue 1>", "<issue 2>", ...],
  "strengths": ["<strength 1>", ...],
  "recommendation": "pass" | "regenerate" | "flag_for_review"
}}

Rules for recommendation:
- "pass" if overall_score >= {PASS_THRESHOLD} and no dimension below {FLAG_THRESHOLD}
- "regenerate" if overall_score < {PASS_THRESHOLD} or any critical dimension (accuracy, completeness) below {FLAG_THRESHOLD}
- "flag_for_review" if borderline or only non-critical dimensions are weak"""

    user_message = f"""Evaluate this module:

## Module: "{module.title}" (Module {module.order_index + 1})
Bloom level: {module.bloom_level or bloom_target}
Duration: {module.duration_minutes or 'N/A'} minutes

## Content
{(module.content_md or '')[:12000]}"""

    return [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": user_message},
    ]


# ---------------------------------------------------------------------------
# Response parser
# ---------------------------------------------------------------------------

def _parse_validation_result(raw: str) -> dict:
    """Parse the LLM JSON response, with fallback for malformed output."""
    # Strip markdown fences if present
    text = raw.strip()
    if text.startswith("```"):
        lines = text.split("\n")
        # Remove first and last fence lines
        lines = [line for line in lines if not line.strip().startswith("```")]
        text = "\n".join(lines)

    try:
        result = json.loads(text)
    except json.JSONDecodeError:
        logger.warning("Failed to parse validation JSON, returning error result")
        return {
            "overall_score": 0.0,
            "dimensions": {d: 0.0 for d in DIMENSIONS},
            "issues": ["Validation failed: could not parse LLM response"],
            "strengths": [],
            "recommendation": "flag_for_review",
            "parse_error": True,
        }

    # Ensure all expected fields exist
    result.setdefault("overall_score", 0.0)
    result.setdefault("dimensions", {})
    result.setdefault("issues", [])
    result.setdefault("strengths", [])
    result.setdefault("recommendation", "flag_for_review")

    # Ensure all dimensions present
    for dim in DIMENSIONS:
        result["dimensions"].setdefault(dim, 0.0)

    # Clamp scores to [0, 1]
    result["overall_score"] = max(0.0, min(1.0, float(result["overall_score"])))
    for dim in DIMENSIONS:
        result["dimensions"][dim] = max(
            0.0, min(1.0, float(result["dimensions"][dim]))
        )

    return result


# ---------------------------------------------------------------------------
# Single module validation
# ---------------------------------------------------------------------------

async def validate_module(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    module_id: uuid.UUID,
) -> dict:
    """Validate a single module against the quality rubric.

    Returns the validation result dict. If recommendation is "regenerate"
    and the module hasn't been regenerated yet, triggers regeneration
    automatically (max 1 attempt to avoid infinite loops).
    """
    module = await db.get(MaterialModule, module_id)
    if module is None:
        raise ValueError(f"Module {module_id} not found")

    material = await db.get(Material, module.material_id)
    if material is None:
        raise ValueError(f"Material {module.material_id} not found")

    if not module.content_md or not module.content_md.strip():
        return {
            "overall_score": 0.0,
            "dimensions": {d: 0.0 for d in DIMENSIONS},
            "issues": ["Module has no content"],
            "strengths": [],
            "recommendation": "regenerate",
            "module_id": str(module_id),
            "module_title": module.title,
        }

    # Get module spec from structure
    structure = material.proposed_structure or {}
    module_specs = structure.get("modules", [])
    spec_by_index = {s["order_index"]: s for s in module_specs}
    module_spec = spec_by_index.get(module.order_index, {})

    # Build prompt and call Haiku 4.5
    settings = get_settings()
    messages = _build_validation_prompt(module, material, module_spec)
    raw_response = await call_llm(
        messages=messages,
        model=settings.analysis_model,
        temperature=0.1,
        max_tokens=2048,
    )

    result = _parse_validation_result(raw_response)
    result["module_id"] = str(module_id)
    result["module_title"] = module.title

    # Check if regeneration is needed and hasn't been attempted yet
    gen_stats = material.generation_stats or {}
    regen_tracker = gen_stats.get("quality_regenerations", {})
    module_key = str(module_id)

    if result["recommendation"] == "regenerate" and module_key not in regen_tracker:
        logger.info(
            "Module %s (%s) failed quality check (score=%.2f), triggering regeneration",
            module.order_index + 1,
            module.title,
            result["overall_score"],
        )

        # Track this regeneration attempt before triggering
        regen_tracker[module_key] = {
            "pre_regen_score": result["overall_score"],
            "issues": result["issues"][:5],
        }
        gen_stats["quality_regenerations"] = regen_tracker
        material.generation_stats = gen_stats
        await db.commit()

        # Build regeneration instructions from issues
        instructions = (
            "Quality validation failed. Fix these issues:\n"
            + "\n".join(f"- {issue}" for issue in result["issues"][:5])
        )

        # Trigger regeneration
        from backend.services.content_generator import regenerate_module as regen

        try:
            await regen(
                db=db,
                redis_conn=redis_conn,
                material_id=material.id,
                module_id=module_id,
                instructions=instructions,
            )
            result["regenerated"] = True
            logger.info("Module %s regenerated successfully", module.title)
        except Exception as exc:
            logger.error("Regeneration failed for module %s: %s", module.title, exc)
            result["regeneration_error"] = str(exc)

    elif result["recommendation"] == "regenerate" and module_key in regen_tracker:
        logger.info(
            "Module %s already regenerated once (score=%.2f), skipping re-regen",
            module.title,
            result["overall_score"],
        )
        result["recommendation"] = "flag_for_review"
        result["note"] = "Already regenerated once; flagged for manual review"

    return result


# ---------------------------------------------------------------------------
# Full material validation
# ---------------------------------------------------------------------------

async def validate_material(
    db: AsyncSession,
    redis_conn: aioredis.Redis,
    material_id: uuid.UUID,
) -> dict:
    """Validate all modules of a material.

    Returns an aggregate report with per-module results.
    Stores results in material.generation_stats["quality_validation"].
    """
    material = await db.get(Material, material_id)
    if material is None:
        raise ValueError(f"Material {material_id} not found")

    stmt = (
        select(MaterialModule)
        .where(MaterialModule.material_id == material_id)
        .order_by(MaterialModule.order_index)
    )
    result = await db.execute(stmt)
    modules = list(result.scalars().all())

    if not modules:
        raise ValueError(f"Material {material_id} has no modules")

    total = len(modules)
    module_results: list[dict] = []
    dimension_totals = {d: 0.0 for d in DIMENSIONS}
    scored_count = 0

    await publish_material_progress(
        redis_conn,
        material_id,
        step="quality_validation_started",
        progress=0.0,
        message=f"Validating quality: {total} modules",
        total_modules=total,
    )

    for i, module in enumerate(modules):
        await publish_material_progress(
            redis_conn,
            material_id,
            step="validating_module",
            progress=i / total,
            message=f"Validating module {i + 1}/{total}: {module.title}",
            current_module=i + 1,
            total_modules=total,
        )

        mod_result = await validate_module(db, redis_conn, module.id)
        module_results.append(mod_result)

        if mod_result["overall_score"] > 0:
            scored_count += 1
            for dim in DIMENSIONS:
                dimension_totals[dim] += mod_result["dimensions"].get(dim, 0.0)

    # Aggregate scores
    avg_dimensions = {}
    avg_overall = 0.0
    if scored_count > 0:
        avg_dimensions = {
            d: round(dimension_totals[d] / scored_count, 2) for d in DIMENSIONS
        }
        avg_overall = round(
            sum(avg_dimensions.values()) / len(DIMENSIONS), 2
        )

    # Count recommendations
    recommendation_counts = {"pass": 0, "regenerate": 0, "flag_for_review": 0}
    for mr in module_results:
        rec = mr.get("recommendation", "flag_for_review")
        recommendation_counts[rec] = recommendation_counts.get(rec, 0) + 1

    # Determine overall recommendation
    if recommendation_counts.get("regenerate", 0) > 0:
        overall_rec = "flag_for_review"
    elif recommendation_counts.get("flag_for_review", 0) > 0:
        overall_rec = "flag_for_review"
    else:
        overall_rec = "pass"

    report = {
        "material_id": str(material_id),
        "overall_score": avg_overall,
        "avg_dimensions": avg_dimensions,
        "recommendation": overall_rec,
        "recommendation_counts": recommendation_counts,
        "modules": module_results,
        "total_modules": total,
        "modules_passed": recommendation_counts.get("pass", 0),
        "modules_flagged": recommendation_counts.get("flag_for_review", 0),
        "modules_regenerated": sum(
            1 for mr in module_results if mr.get("regenerated")
        ),
    }

    # Store in material.generation_stats
    gen_stats = material.generation_stats or {}
    gen_stats["quality_validation"] = {
        "overall_score": avg_overall,
        "avg_dimensions": avg_dimensions,
        "recommendation": overall_rec,
        "recommendation_counts": recommendation_counts,
        "modules": [
            {
                "module_id": mr["module_id"],
                "module_title": mr["module_title"],
                "overall_score": mr["overall_score"],
                "dimensions": mr["dimensions"],
                "issues": mr.get("issues", []),
                "recommendation": mr["recommendation"],
                "regenerated": mr.get("regenerated", False),
            }
            for mr in module_results
        ],
    }
    material.generation_stats = gen_stats
    await db.commit()

    await publish_material_progress(
        redis_conn,
        material_id,
        step="quality_validation_completed",
        progress=1.0,
        message=(
            f"Quality validation complete: {avg_overall:.0%} overall, "
            f"{recommendation_counts.get('pass', 0)}/{total} passed"
        ),
        total_modules=total,
        done=True,
    )

    logger.info(
        "Material %s quality validation: score=%.2f, passed=%d/%d",
        material_id,
        avg_overall,
        recommendation_counts.get("pass", 0),
        total,
    )

    return report
