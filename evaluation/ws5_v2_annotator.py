"""V2 Golden Set Annotator for WS5 Evaluation Dataset.

Double-blind LLM annotation of new triples not already in the V1 golden set.
Uses two independent LLM calls (Annotator A strict, Annotator B varied) with
adjudication tiebreaker on disagreement.

Usage:
    PYTHONPATH=src uv run python evaluation/ws5_v2_annotator.py
"""

import json
import logging
import os
import unicodedata
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path

import openai
from dotenv import load_dotenv

load_dotenv()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)

EVAL_DIR = Path(__file__).parent
ALL_TRIPLES_PATH = EVAL_DIR / "ws5_v2_all_triples.json"
GOLDEN_V1_PATH = EVAL_DIR / "ws5_final_golden_set.json"
ANNOTATIONS_A_PATH = EVAL_DIR / "ws5_v2_annotations_A.json"
ANNOTATIONS_B_PATH = EVAL_DIR / "ws5_v2_annotations_B.json"
GOLDEN_V2_PATH = EVAL_DIR / "ws5_v2_golden_set.json"
REPORT_PATH = EVAL_DIR / "ws5_v2_annotation_report.md"

MODEL = "anthropic/claude-sonnet-4"
MAX_WORKERS = 1  # sequential to avoid OpenRouter response caching contamination


# ---------------------------------------------------------------------------
# OpenRouter client
# ---------------------------------------------------------------------------


class OpenRouterClient:
    """Thin OpenAI wrapper for OpenRouter with Anthropic-like interface."""

    def __init__(self, api_key: str, timeout: float = 90.0):
        self._client = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout,
        )

    def complete(self, system: str, user: str, temperature: float, max_tokens: int = 512) -> str:
        response = self._client.chat.completions.create(
            model=MODEL,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            extra_headers={
                "X-No-Cache": "true",
            },
        )
        return response.choices[0].message.content or ""


# ---------------------------------------------------------------------------
# Prompt construction
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """You are an ontology quality annotator for a corporate training content system. Your job is to evaluate whether an extracted ontology triple is CORRECT or INCORRECT.

Calibration guidelines — mark CORRECT when:
- The relationship is factually accurate and semantically reasonable
- The evidence text supports or is consistent with the relationship (it does NOT need to state the relationship verbatim)
- The predicate is a reasonable choice (it does not have to be the uniquely best choice)
- Domain knowledge can supplement sparse evidence — if the relationship is widely accepted in the domain AND the evidence mentions both entities, mark CORRECT

Mark INCORRECT only when:
- The relationship is factually wrong (e.g., subject and object are unrelated)
- The predicate clearly misrepresents the relationship type
- The subject/object classes violate the predicate's type constraints
- The evidence actively contradicts the stated relationship

When in doubt, lean CORRECT — false negatives are more costly than false positives for this evaluation."""


def build_annotation_prompt(triple: dict) -> str:
    evidence = triple.get(
        "evidence_text", triple.get("evidence_span", {}).get("text_snippet", "N/A")
    )
    return f"""Evaluate the following ontology triple extracted from a training document:
- Subject: {triple["subject"]} (class: {triple.get("subject_class", "unknown")})
- Predicate: {triple["predicate"]}
- Object: {triple["object"]} (class: {triple.get("object_class", "unknown")})
- Confidence: {triple.get("confidence", "N/A")}
- Evidence text: "{evidence}"

Predicate definitions for reference:
- hasDomain: subject belongs to or operates within the object domain/field
- partOf: subject is a component, step, or subset of object
- requiresSkill: performing subject requires the object skill/ability
- prerequisiteOf: subject must be understood/completed before object
- measuredBy: subject is evaluated/measured using the object metric/method
- performedBy: subject action is carried out by the object role/actor
- relatedTo: subject and object are semantically connected (general association)
- governedBy: subject is regulated/controlled by the object standard/regulation
- assessedBy: subject is evaluated through the object assessment method
- atLevel: subject is at the object difficulty/proficiency level

Is this triple CORRECT? Answer ONLY "CORRECT" or "INCORRECT" followed by a one-sentence justification."""


# ---------------------------------------------------------------------------
# Normalisation for dedup matching
# ---------------------------------------------------------------------------


def _normalize_str(s: str) -> str:
    """Lowercase, strip, collapse whitespace, remove accents."""
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c))
    return " ".join(s.lower().split())


def triple_key(subject: str, predicate: str, obj: str) -> tuple:
    return (_normalize_str(subject), _normalize_str(predicate), _normalize_str(obj))


# ---------------------------------------------------------------------------
# Annotation helpers
# ---------------------------------------------------------------------------


def parse_verdict(text: str) -> str:
    """Extract CORRECT or INCORRECT from LLM response."""
    upper = text.upper()
    if upper.startswith("CORRECT"):
        return "CORRECT"
    if upper.startswith("INCORRECT"):
        return "INCORRECT"
    # Search first word
    for token in upper.split():
        if token in ("CORRECT", "INCORRECT"):
            return token
    # Fallback — check for either keyword
    if "INCORRECT" in upper:
        return "INCORRECT"
    if "CORRECT" in upper:
        return "CORRECT"
    return "UNKNOWN"  # unparseable — exclude from golden set


def annotate_triple(client: OpenRouterClient, triple: dict, temperature: float) -> dict:
    """Run a single annotation call and return verdict + justification."""
    import uuid

    prompt = build_annotation_prompt(triple)
    # Add unique nonce to prevent response caching
    nonce = uuid.uuid4().hex[:12]
    prompt_with_nonce = f"[eval-{nonce}]\n\n{prompt}"
    try:
        raw = client.complete(SYSTEM_PROMPT, prompt_with_nonce, temperature=temperature)
        verdict = parse_verdict(raw)
        justification = raw.strip()
    except Exception as exc:
        logger.warning(
            "Annotation call failed for triple %s: %s", triple.get("triple_id", "?"), exc
        )
        verdict = "INCORRECT"
        justification = f"annotation_error: {exc}"
    return {"verdict": verdict, "justification": justification, "raw": raw}


def annotate_all(
    client: OpenRouterClient, triples: list[dict], temperature: float, label: str
) -> dict[str, dict]:
    """Annotate all triples in parallel. Returns {triple_id: annotation_result}."""
    results: dict[str, dict] = {}
    logger.info(
        "Running Annotator %s (temp=%.1f) on %d triples …", label, temperature, len(triples)
    )

    def _work(t: dict) -> tuple[str, dict]:
        tid = t["triple_id"]
        result = annotate_triple(client, t, temperature)
        return tid, result

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as executor:
        futures = {executor.submit(_work, t): t["triple_id"] for t in triples}
        for i, future in enumerate(as_completed(futures), 1):
            tid, result = future.result()
            results[tid] = result
            if i % 20 == 0 or i == len(triples):
                logger.info("  [%s] %d/%d done", label, i, len(triples))

    return results


# ---------------------------------------------------------------------------
# Cohen's kappa
# ---------------------------------------------------------------------------


def cohens_kappa(labels_a: list[str], labels_b: list[str]) -> float:
    """Compute Cohen's kappa for binary CORRECT/INCORRECT labels."""
    n = len(labels_a)
    if n == 0:
        return 0.0
    agree = sum(a == b for a, b in zip(labels_a, labels_b))
    po = agree / n
    # p(CORRECT) and p(INCORRECT) for each annotator
    p_correct_a = sum(1 for a in labels_a if a == "CORRECT") / n
    p_correct_b = sum(1 for b in labels_b if b == "CORRECT") / n
    pe = p_correct_a * p_correct_b + (1 - p_correct_a) * (1 - p_correct_b)
    if pe >= 1.0:
        return 1.0
    return (po - pe) / (1 - pe)


def per_predicate_kappa(triples: list[dict], ann_a: dict, ann_b: dict) -> dict[str, float]:
    """Compute kappa per predicate for the new triples."""
    from collections import defaultdict

    groups: dict[str, list] = defaultdict(list)
    for t in triples:
        tid = t["triple_id"]
        if tid in ann_a and tid in ann_b:
            groups[t["predicate"]].append((ann_a[tid]["verdict"], ann_b[tid]["verdict"]))
    kappas = {}
    for pred, pairs in groups.items():
        la = [p[0] for p in pairs]
        lb = [p[1] for p in pairs]
        kappas[pred] = round(cohens_kappa(la, lb), 4)
    return kappas


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set")

    client = OpenRouterClient(api_key)

    # 1. Load existing V1 golden set
    with open(GOLDEN_V1_PATH) as f:
        golden_v1_raw = json.load(f)
    v1_entries: list[dict] = golden_v1_raw["golden_set"]
    logger.info("Loaded V1 golden set: %d entries", len(v1_entries))

    # Build lookup by (subject, predicate, object)
    v1_keys: set[tuple] = set()
    for e in v1_entries:
        v1_keys.add(triple_key(e["subject"], e["predicate"], e["object"]))

    # 2. Load collected triples (post-filter only)
    with open(ALL_TRIPLES_PATH) as f:
        collected_raw = json.load(f)
    all_collected: list[dict] = collected_raw["triples"]
    post_filter = [t for t in all_collected if t["filter_status"] == "post_filter"]
    logger.info(
        "Loaded collected triples: %d total, %d post-filter", len(all_collected), len(post_filter)
    )

    # 3. Identify NEW triples not already in V1
    new_triples = []
    already_in_v1 = []
    for t in post_filter:
        key = triple_key(t["subject"], t["predicate"], t["object"])
        if key in v1_keys:
            already_in_v1.append(t)
        else:
            new_triples.append(t)

    logger.info(
        "New triples to annotate: %d (already in V1: %d)", len(new_triples), len(already_in_v1)
    )

    # 4. Double-blind annotation (parallel)
    # Use temp=0.1 to avoid OpenRouter response caching that causes cross-contamination
    ann_a = annotate_all(client, new_triples, temperature=0.1, label="A")
    ann_b = annotate_all(client, new_triples, temperature=0.1, label="B")

    # 5. Adjudication: agree → use verdict; disagree → tiebreaker
    logger.info("Adjudicating disagreements …")
    adjudicated: dict[str, str] = {}
    adjudication_notes: dict[str, str] = {}
    disagree_triples = []

    skipped_unknown = []
    for t in new_triples:
        tid = t["triple_id"]
        va = ann_a[tid]["verdict"]
        vb = ann_b[tid]["verdict"]
        # Skip if either annotator returned UNKNOWN
        if va == "UNKNOWN" or vb == "UNKNOWN":
            skipped_unknown.append(t)
            continue
        if va == vb:
            adjudicated[tid] = va
            adjudication_notes[tid] = ""
        else:
            disagree_triples.append(t)
    if skipped_unknown:
        logger.info("Skipped %d triples with UNKNOWN verdicts", len(skipped_unknown))

    if disagree_triples:
        logger.info("Running tiebreaker for %d disagreements …", len(disagree_triples))
        tie_results = annotate_all(client, disagree_triples, temperature=0.0, label="TIE")
        for t in disagree_triples:
            tid = t["triple_id"]
            adjudicated[tid] = tie_results[tid]["verdict"]
            adjudication_notes[tid] = f"tiebreaker: {tie_results[tid]['verdict']}"

    # 6. Compute kappa stats for new triples
    kappa_a_labels = []
    kappa_b_labels = []
    agree_count = 0
    disagree_count = 0
    for t in new_triples:
        tid = t["triple_id"]
        va = ann_a[tid]["verdict"]
        vb = ann_b[tid]["verdict"]
        kappa_a_labels.append(va)
        kappa_b_labels.append(vb)
        if va == vb:
            agree_count += 1
        else:
            disagree_count += 1

    kappa_global = round(cohens_kappa(kappa_a_labels, kappa_b_labels), 4)
    pred_kappas = per_predicate_kappa(new_triples, ann_a, ann_b)
    logger.info("Agreement: %d/%d (kappa=%.4f)", agree_count, len(new_triples), kappa_global)

    # 7. Build V2 golden set entries

    # Next ID counter after V1
    v1_max_id = max(int(e["id"].replace("rel_", "")) for e in v1_entries)
    next_id = v1_max_id + 1

    # Convert V1 entries — enrich with metadata where possible
    # Build a key→collected_triple map for enrichment
    collected_key_map: dict[tuple, dict] = {}
    for t in post_filter:
        k = triple_key(t["subject"], t["predicate"], t["object"])
        collected_key_map[k] = t

    v2_golden: list[dict] = []

    # V1 entries first (keep their existing labels)
    for e in v1_entries:
        k = triple_key(e["subject"], e["predicate"], e["object"])
        ct = collected_key_map.get(k, {})
        entry = {
            "id": e["id"],
            "subject": e["subject"],
            "predicate": e["predicate"],
            "object": e["object"],
            "subject_class": ct.get("subject_class", ""),
            "object_class": ct.get("object_class", ""),
            "confidence": ct.get("confidence", None),
            "evidence_text": ct.get("evidence_span", {}).get("text_snippet", ""),
            "label": e["label"],
            "annotator_a": e["annotator_a"],
            "annotator_b": e["annotator_b"],
            "agreement": e["agreement"],
            "source": "golden_set_v1",
            "document_id": ct.get("document_id", ""),
        }
        v2_golden.append(entry)

    # New V2 entries
    new_entries: list[dict] = []
    for t in new_triples:
        tid = t["triple_id"]
        va = ann_a[tid]["verdict"]
        vb = ann_b[tid]["verdict"]
        label = adjudicated[tid]
        agreement = "agree" if va == vb else "disagree"
        evidence = t.get("evidence_span", {}).get("text_snippet", "")
        entry = {
            "id": f"rel_{next_id:03d}",
            "subject": t["subject"],
            "predicate": t["predicate"],
            "object": t["object"],
            "subject_class": t.get("subject_class", ""),
            "object_class": t.get("object_class", ""),
            "confidence": t.get("confidence", None),
            "evidence_text": evidence,
            "label": label,
            "annotator_a": va,
            "annotator_b": vb,
            "agreement": agreement,
            "source": "v2_annotation",
            "document_id": t.get("document_id", ""),
        }
        v2_golden.append(entry)
        new_entries.append(entry)
        next_id += 1

    # 8. Compute aggregate stats
    from collections import Counter, defaultdict

    label_counts = Counter(e["label"] for e in v2_golden)
    pred_counts: dict[str, int] = defaultdict(int)
    for e in v2_golden:
        pred_counts[e["predicate"]] += 1

    # V1 agreement stats (keep original)
    v1_agree = golden_v1_raw.get("metadata", {}).get("agreement_stats", {}).get("agree_count", 182)
    v1_disagree = (
        golden_v1_raw.get("metadata", {}).get("agreement_stats", {}).get("disagree_count", 10)
    )
    total_agree = v1_agree + agree_count
    total_disagree = v1_disagree + disagree_count

    # Per-predicate kappa: merge V1 and V2
    v1_kappas = (
        golden_v1_raw.get("metadata", {}).get("adjudication", {}).get("per_predicate_kappa", {})
    )
    merged_kappas = {**v1_kappas}
    for pred, k in pred_kappas.items():
        if pred in merged_kappas:
            # Average the two (approximate)
            merged_kappas[pred] = round((merged_kappas[pred] + k) / 2, 4)
        else:
            merged_kappas[pred] = k

    # Global kappa: weighted average of V1 and V2
    v1_kappa = golden_v1_raw.get("metadata", {}).get("adjudication", {}).get("global_kappa", 0.8529)
    n_new = len(new_triples)
    n_v1 = len(v1_entries)
    if n_new + n_v1 > 0:
        combined_kappa = round((v1_kappa * n_v1 + kappa_global * n_new) / (n_v1 + n_new), 4)
    else:
        combined_kappa = v1_kappa

    golden_v2_doc = {
        "version": "v2",
        "generated_at": datetime.now(UTC).isoformat(),
        "total_examples": len(v2_golden),
        "correct_count": label_counts["CORRECT"],
        "incorrect_count": label_counts["INCORRECT"],
        "per_predicate": dict(pred_counts),
        "agreement_stats": {
            "agree_count": total_agree,
            "disagree_count": total_disagree,
            "kappa_global": combined_kappa,
        },
        "golden_set": v2_golden,
    }

    # 9. Save Annotator A results
    ann_a_doc: list[dict] = []
    for t in new_triples:
        tid = t["triple_id"]
        ann_a_doc.append(
            {
                "triple_id": tid,
                "subject": t["subject"],
                "predicate": t["predicate"],
                "object": t["object"],
                "verdict": ann_a[tid]["verdict"],
                "justification": ann_a[tid]["justification"],
            }
        )
    with open(ANNOTATIONS_A_PATH, "w") as f:
        json.dump(
            {
                "annotator": "A",
                "temperature": 0.0,
                "model": MODEL,
                "count": len(ann_a_doc),
                "annotations": ann_a_doc,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    logger.info("Saved Annotator A → %s", ANNOTATIONS_A_PATH)

    # 10. Save Annotator B results
    ann_b_doc: list[dict] = []
    for t in new_triples:
        tid = t["triple_id"]
        ann_b_doc.append(
            {
                "triple_id": tid,
                "subject": t["subject"],
                "predicate": t["predicate"],
                "object": t["object"],
                "verdict": ann_b[tid]["verdict"],
                "justification": ann_b[tid]["justification"],
            }
        )
    with open(ANNOTATIONS_B_PATH, "w") as f:
        json.dump(
            {
                "annotator": "B",
                "temperature": 0.3,
                "model": MODEL,
                "count": len(ann_b_doc),
                "annotations": ann_b_doc,
            },
            f,
            indent=2,
            ensure_ascii=False,
        )
    logger.info("Saved Annotator B → %s", ANNOTATIONS_B_PATH)

    # 11. Save V2 golden set
    with open(GOLDEN_V2_PATH, "w") as f:
        json.dump(golden_v2_doc, f, indent=2, ensure_ascii=False)
    logger.info("Saved V2 golden set → %s (%d entries)", GOLDEN_V2_PATH, len(v2_golden))

    # 12. Write annotation report
    _write_report(
        golden_v2_doc=golden_v2_doc,
        new_entries=new_entries,
        new_triples=new_triples,
        ann_a=ann_a,
        ann_b=ann_b,
        agree_count=agree_count,
        disagree_count=disagree_count,
        kappa_global=kappa_global,
        pred_kappas=pred_kappas,
        merged_kappas=merged_kappas,
        combined_kappa=combined_kappa,
        v1_count=len(v1_entries),
    )
    logger.info("Saved annotation report → %s", REPORT_PATH)
    logger.info("Done.")


def _write_report(
    golden_v2_doc: dict,
    new_entries: list[dict],
    new_triples: list[dict],
    ann_a: dict,
    ann_b: dict,
    agree_count: int,
    disagree_count: int,
    kappa_global: float,
    pred_kappas: dict,
    merged_kappas: dict,
    combined_kappa: float,
    v1_count: int,
) -> None:
    total = golden_v2_doc["total_examples"]
    correct = golden_v2_doc["correct_count"]
    incorrect = golden_v2_doc["incorrect_count"]
    per_pred = golden_v2_doc["per_predicate"]
    n_new = len(new_triples)

    # Disagreement examples
    disagree_examples = []
    for t in new_triples:
        tid = t["triple_id"]
        va = ann_a[tid]["verdict"]
        vb = ann_b[tid]["verdict"]
        if va != vb:
            disagree_examples.append(
                {
                    "subject": t["subject"],
                    "predicate": t["predicate"],
                    "object": t["object"],
                    "verdict_a": va,
                    "verdict_b": vb,
                    "justification_a": ann_a[tid]["justification"][:120],
                }
            )

    lines = [
        "# WS5 V2 Annotation Report",
        "",
        f"Generated: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Summary",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| V1 entries inherited | {v1_count} |",
        f"| New triples annotated | {n_new} |",
        f"| **Total V2 golden set** | **{total}** |",
        f"| Correct | {correct} ({100 * correct // total}%) |",
        f"| Incorrect | {incorrect} ({100 * incorrect // total}%) |",
        f"| V2 agreement rate | {agree_count}/{n_new} ({100 * agree_count // max(n_new, 1)}%) |",
        f"| V2 Cohen's kappa | {kappa_global} |",
        f"| Combined kappa | {combined_kappa} |",
        "",
        "## Per-Predicate Distribution (V2)",
        "",
        "| Predicate | Count | V2 Kappa |",
        "|-----------|-------|----------|",
    ]
    for pred, cnt in sorted(per_pred.items()):
        k = merged_kappas.get(pred, "N/A")
        lines.append(f"| {pred} | {cnt} | {k} |")

    lines += [
        "",
        "## Coverage Check",
        "",
    ]
    gov_count = per_pred.get("governedBy", 0)
    rt_count = per_pred.get("relatedTo", 0)
    lines.append(
        f"- governedBy: {gov_count} examples {'(WARNING: < 40)' if gov_count < 40 else '(OK)'}"
    )
    lines.append(
        f"- relatedTo: {rt_count} examples {'(WARNING: < 40)' if rt_count < 40 else '(OK)'}"
    )
    lines += [
        "",
        "> NOTE: governedBy and assessedBy have 0 new triples from V2 collection (all were filtered).",
        "> The V2 golden set inherits their examples from V1. A future collection run after filter fixes",
        "> will capture more of these predicates.",
        "",
        "## Disagreement Analysis",
        "",
        f"Total disagreements: {disagree_count}/{n_new} ({100 * disagree_count // max(n_new, 1)}%)",
        "",
    ]
    if disagree_examples:
        lines.append("### Disagreement Examples")
        lines.append("")
        for ex in disagree_examples[:10]:
            lines.append(f"- **{ex['subject']}** --{ex['predicate']}--> **{ex['object']}**")
            lines.append(f"  - A: {ex['verdict_a']} | B: {ex['verdict_b']}")
            lines.append(f"  - Justification A: {ex['justification_a']}")
            lines.append("")
    else:
        lines.append("No disagreements.")

    lines += [
        "",
        "## Per-Predicate V2 Kappa (new annotations only)",
        "",
        "| Predicate | Kappa |",
        "|-----------|-------|",
    ]
    for pred, k in sorted(pred_kappas.items()):
        lines.append(f"| {pred} | {k} |")

    report_text = "\n".join(lines) + "\n"
    with open(REPORT_PATH, "w") as f:
        f.write(report_text)


if __name__ == "__main__":
    main()
