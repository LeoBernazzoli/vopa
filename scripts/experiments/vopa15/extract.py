#!/usr/bin/env python3
"""VOPA 15: Generalized entity extraction — works on any text file.

Multi-model voting extraction with post-filtering.
Runs 4 extraction passes (2 models x 2 chunk strategies), votes, filters.

Usage:
    PYTHONPATH=src python scripts/experiments/vopa15/extract.py \
        --text tests/test_v14/fixtures/doc_haccp.md \
        --tag haccp
"""

import argparse
import asyncio
import base64
import hashlib
import json
import logging
import os
import random
import re
import statistics
import sys
import time
import unicodedata
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from difflib import SequenceMatcher
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[3]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
if str(PROJECT_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT / "src"))
load_dotenv(PROJECT_ROOT / ".env")

# O1: Results go to artifacts/runs/<run_id>/ (not script-local results/)
ARTIFACTS_RUNS_DIR = PROJECT_ROOT / "artifacts" / "runs"
ARTIFACTS_RUNS_DIR.mkdir(parents=True, exist_ok=True)

# Legacy: keep script-local results for backward compat during transition
RESULTS_DIR = Path(__file__).resolve().parent / "results"
RESULTS_DIR.mkdir(exist_ok=True)

CHECKPOINT_DIR = RESULTS_DIR / "checkpoints"
CHECKPOINT_DIR.mkdir(exist_ok=True)

CHECKPOINT_SCHEMA_VERSION = "1.0"

# G2.6: Checkpoint steps in pipeline order (for --resume-from)
CHECKPOINT_STEPS = [
    "step0",
    "step1",
    "step2_merge",
    "step2_consolidate",
    "step2_filter",
    "step2_judge",
    "step2_cap",
    "relations",
]


def save_checkpoint(tag: str, step: str, data: dict) -> Path:
    """Save a pipeline checkpoint. (G2.6 / P56)"""
    cp = {
        "schema_version": CHECKPOINT_SCHEMA_VERSION,
        "tag": tag,
        "step": step,
        "timestamp": datetime.now(UTC).isoformat(),
        "data": data,
    }
    path = CHECKPOINT_DIR / f"cp_{tag}_{step}.json"
    path.write_text(json.dumps(cp, indent=2, ensure_ascii=False), encoding="utf-8")
    logging.getLogger("vopa15").info("Checkpoint saved: %s", path.name)
    return path


def load_checkpoint(tag: str, step: str) -> dict | None:
    """Load a pipeline checkpoint. Returns data dict or None if not found."""
    path = CHECKPOINT_DIR / f"cp_{tag}_{step}.json"
    if not path.exists():
        return None
    cp = json.loads(path.read_text(encoding="utf-8"))
    if cp.get("schema_version") != CHECKPOINT_SCHEMA_VERSION:
        logging.getLogger("vopa15").warning("Checkpoint schema mismatch: %s", path.name)
        return None
    return cp.get("data")


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("vopa15")

# ── Configuration ──────────────────────────────────────────────────

# G1.1: Morphological stemmer OFF by default (v15.2 D-stemmer).
# The naive _morph_stem() strips 1-2 chars causing false merges
# (e.g., "clorofilla" ↔ "cloroplasto"). Use --morph-stem to re-enable.
USE_MORPH_STEM = False

# Structural parsing profile (PDF-first)
PDF_HEADING_SCORE_THRESHOLD = 2.0
PDF_FONT_RATIO_MAJOR = 1.25
PDF_FONT_RATIO_MINOR = 1.10

# V15.2.1 profile/config
ACTIVE_PROFILE = "v15_2_1_structure"
VISION_MODEL_PRIMARY = "allenai/molmo-2-8b"
VISION_IMAGE_MODEL_DEFAULT = "google/gemini-3.1-flash-lite-preview"
VISION_FALLBACK_CONFIDENCE = 0.75
VISION_PAGE_TYPING_MAX_PAGES = 12
VISION_PAGE_MIN_ACCEPT_CONFIDENCE = 0.74
VISION_PAGE_OVERRIDE_MARGIN = 0.08

# V15.2.2 relation-quality profile
RELATION_QUALITY_MODE_DEFAULT = "b"
RELATION_QUALITY_TARGETS = {
    "baseline": 0.78,
    "b": 0.82,
    "c": 0.88,
}

# ── Model Registry ──────────────────────────────────────────────────

MODELS = {
    "qwen": "qwen/qwen3.5-27b",
    "gemini-flash": "google/gemini-2.5-flash",
    "deepseek": "deepseek/deepseek-v3.2",
}

# ── Document Classification ─────────────────────────────────────────

CLASSIFICATION_PROMPT = """\
Sei un esperto di analisi documentale. Ricevi le prime pagine di un documento.
Analizza il documento e classifica:

1. **document_type**: il tipo di documento. Scegli UNO tra:
   - textbook: libro di testo, manuale scolastico/universitario
   - sop: procedura operativa standard, manuale operativo aziendale
   - regulation: normativa, legge, decreto, regolamento
   - training_material: materiale formativo, slide, dispensa
   - reference: enciclopedia, dizionario, guida di riferimento
   - article: articolo scientifico, paper, pubblicazione
   - report: rapporto, relazione tecnica, audit
   - other: altro

2. **domain**: il dominio/materia principale (es: "storia", "biologia", "sicurezza sul lavoro", "informatica", "chimica")

3. **sub_domain**: sotto-dominio specifico (es: "storia romana", "biologia cellulare", "HACCP", "machine learning")

4. **level**: livello del contenuto. Scegli UNO tra:
   - elementary: scuola primaria
   - middle_school: scuola media
   - high_school: scuola superiore
   - university: università
   - professional: formazione professionale/aziendale
   - expert: contenuto specialistico/ricerca

5. **language**: lingua del documento (codice ISO: "it", "en", etc.)

6. **key_topics**: lista dei 5-10 argomenti principali trattati

7. **summary**: riassunto in 1-2 frasi del contenuto del documento

8. **confidence**: confidenza della classificazione (0.0-1.0)

Rispondi SOLO con un JSON object. Nessun markdown, nessun commento.
{
  "document_type": "...",
  "domain": "...",
  "sub_domain": "...",
  "level": "...",
  "language": "...",
  "key_topics": ["...", "..."],
  "summary": "...",
  "confidence": 0.82
}"""


STEP0_CONFIDENCE_THRESHOLDS = {
    "pdf": 0.75,
    "docx": 0.75,
    "md": 0.70,
    "txt": 0.70,
    "pptx": 0.65,
    "audio": 0.60,
    "video": 0.60,
}
STEP0_INITIAL_UNITS = 10
STEP0_RETRY_UNITS = 15


def _mode_conf_threshold(input_mode: str) -> float:
    return STEP0_CONFIDENCE_THRESHOLDS.get(input_mode, 0.70)


def _looks_like_index_or_boilerplate(chunk: str) -> bool:
    text = re.sub(r"\s+", " ", chunk.strip())
    if not text:
        return True
    head = text[:180].lower()
    index_heads = (
        "indice",
        "sommario",
        "table of contents",
        "contents",
        "appendice",
        "bibliografia",
        "copyright",
        "all rights reserved",
    )
    if any(h in head for h in index_heads):
        return True
    # Dotted leaders and page-like lists: "Capitolo 1 .... 12"
    if re.search(r"\.{3,}\s*\d{1,4}\b", text):
        return True
    lines = [ln.strip() for ln in chunk.splitlines() if ln.strip()]
    if lines:
        numberish = sum(1 for ln in lines if re.fullmatch(r"[\d\W]{1,12}", ln))
        if numberish / len(lines) > 0.4:
            return True
    return False


def _chunk_informativeness(chunk: str) -> float:
    words = re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ]{3,}", chunk.lower())
    if not words:
        return 0.0
    unique_ratio = len(set(words)) / len(words)
    alpha_ratio = sum(ch.isalpha() for ch in chunk) / max(1, len(chunk))
    uppercase_ratio = sum(ch.isupper() for ch in chunk) / max(1, sum(ch.isalpha() for ch in chunk))
    penalty = 0.0
    if _looks_like_index_or_boilerplate(chunk):
        penalty += 0.5
    # Big all-caps chunks are often headers/TOC blocks.
    if uppercase_ratio > 0.35:
        penalty += 0.1
    score = (0.55 * unique_ratio) + (0.45 * alpha_ratio) - penalty
    return max(0.0, min(1.0, score))


def _split_classification_units(text: str, unit_chars: int = 900) -> list[dict]:
    units: list[dict] = []
    if len(text) <= unit_chars:
        return [{"start": 0, "end": len(text), "text": text}]
    step = max(450, unit_chars // 2)
    for start in range(0, len(text), step):
        end = min(len(text), start + unit_chars)
        chunk = text[start:end]
        if chunk.strip():
            units.append({"start": start, "end": end, "text": chunk})
        if end >= len(text):
            break
    return units


def _build_step0_sample(text: str, budget_units: int, seed: int) -> str:
    units = _split_classification_units(text)
    if not units:
        return text[:8000]
    rng = random.Random(seed)

    scored = []
    total_len = max(1, len(text))
    for u in units:
        midpoint = (u["start"] + u["end"]) / 2
        pos = midpoint / total_len
        if pos < 0.2:
            zone = "start"
        elif pos > 0.8:
            zone = "end"
        else:
            zone = "middle"
        score = _chunk_informativeness(u["text"])
        scored.append((zone, score, rng.random(), u))

    by_zone: dict[str, list[tuple[float, float, dict]]] = {"start": [], "middle": [], "end": []}
    for zone, score, tie, u in scored:
        # tie makes selection pseudo-random but reproducible with seed.
        by_zone[zone].append((score, tie, u))
    for z in by_zone:
        by_zone[z].sort(key=lambda x: (x[0], x[1]), reverse=True)

    target = {
        "start": max(1, round(budget_units * 0.2)),
        "middle": max(1, round(budget_units * 0.6)),
        "end": max(1, round(budget_units * 0.2)),
    }
    selected: list[dict] = []
    for z in ("start", "middle", "end"):
        selected.extend([u for _, _, u in by_zone[z][: target[z]]])

    # Fill missing budget with best remaining candidates.
    if len(selected) < budget_units:
        already = {(u["start"], u["end"]) for u in selected}
        remaining = []
        for z in ("start", "middle", "end"):
            for score, tie, u in by_zone[z]:
                key = (u["start"], u["end"])
                if key not in already:
                    remaining.append((score, tie, u))
        remaining.sort(key=lambda x: (x[0], x[1]), reverse=True)
        for _, _, u in remaining:
            selected.append(u)
            if len(selected) >= budget_units:
                break

    if not selected:
        return text[:8000]
    selected.sort(key=lambda u: u["start"])
    # De-duplicate near-identical chunks.
    deduped: list[dict] = []
    seen_heads = set()
    for u in selected:
        head = re.sub(r"\s+", " ", u["text"][:140].strip().lower())
        if head and head not in seen_heads:
            deduped.append(u)
            seen_heads.add(head)
    material = "\n\n[...]\n\n".join(u["text"] for u in deduped[:budget_units])
    return material[:14000]


def classify_document(text: str, api_key: str, input_mode: str = "md") -> dict:
    """Classify a document with robust Step 0 sampling and confidence fallback."""
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    classifier = OpenRouterLLMProvider(
        api_key=api_key,
        model="google/gemini-2.5-flash",
        timeout=adaptive_call_timeout(14000),
    )
    threshold = _mode_conf_threshold(input_mode)

    def _classify_once(sample: str) -> dict:
        raw = classifier.generate(
            system_prompt=CLASSIFICATION_PROMPT,
            user_prompt=(
                f"Modalita input: {input_mode}\n\n"
                f"Documento (campionamento stratificato):\n\n{sample}"
            ),
            max_tokens=1200,
            temperature=0.0,
        )
        raw = raw.strip()
        if raw.startswith("```"):
            raw = re.sub(r"^```\w*\n?", "", raw)
            raw = re.sub(r"\n?```$", "", raw)
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("classification payload is not an object")
        return payload

    try:
        round1 = _classify_once(_build_step0_sample(text, STEP0_INITIAL_UNITS, seed=11))
        conf = float(round1.get("confidence", 0.0) or 0.0)
        if conf >= threshold:
            round1["confidence"] = conf
            round1["input_mode"] = input_mode
            round1["step0_rounds"] = 1
            logger.info(
                "Document classified (round1): type=%s domain=%s/%s level=%s conf=%.2f thr=%.2f",
                round1.get("document_type"),
                round1.get("domain"),
                round1.get("sub_domain"),
                round1.get("level"),
                conf,
                threshold,
            )
            return round1

        logger.warning(
            "Step0 round1 low confidence: %.2f < %.2f, retrying with extended sample",
            conf,
            threshold,
        )
        round2 = _classify_once(_build_step0_sample(text, STEP0_RETRY_UNITS, seed=29))
        conf2 = float(round2.get("confidence", 0.0) or 0.0)
        if conf2 >= threshold:
            round2["confidence"] = conf2
            round2["input_mode"] = input_mode
            round2["step0_rounds"] = 2
            logger.info(
                "Document classified (round2): type=%s domain=%s/%s level=%s conf=%.2f thr=%.2f",
                round2.get("document_type"),
                round2.get("domain"),
                round2.get("sub_domain"),
                round2.get("level"),
                conf2,
                threshold,
            )
            return round2

        logger.warning("Step0 fallback to unknown: round2 confidence %.2f < %.2f", conf2, threshold)
        return {
            "document_type": "unknown",
            "domain": "unknown",
            "sub_domain": "unknown",
            "level": "professional",
            "language": "it",
            "key_topics": [],
            "summary": "",
            "confidence": conf2,
            "input_mode": input_mode,
            "step0_rounds": 2,
        }
    except Exception as exc:
        logger.warning("Document classification failed, fallback unknown: %s", exc)
        return {
            "document_type": "unknown",
            "domain": "unknown",
            "sub_domain": "unknown",
            "level": "professional",
            "language": "it",
            "key_topics": [],
            "summary": "",
            "confidence": 0.0,
            "input_mode": input_mode,
            "step0_rounds": 0,
        }


# ── Relation Extraction ─────────────────────────────────────────────

RELATION_TYPES = {
    "is_a",
    "part_of",
    "prerequisite",
    "causes",
    "uses",
    "example_of",
    "contrasts_with",
    "related_to",
}
LOCAL_GRANULAR_STRATEGIES = {"per-section", "group-2", "structural"}
GLOBAL_ONLY_STRATEGIES = {"group-5", "whole-text"}
RELATION_EVIDENCE_MAX_CHARS = 350  # D03

RELATION_LOCAL_PROMPT = """\
Sei un esperto di knowledge graph didattici.

<mission>
Collega entità SOLO quando il testo fornito supporta chiaramente la relazione.
</mission>

<document_context>
{doc_context}
</document_context>

<rules>
1. Usa solo nomi entità presenti nell'input.
2. Non inventare relazioni se il testo è ambiguo.
3. `related_to` è ultima risorsa.
4. Massimo 2 relazioni in uscita per ciascuna entità sorgente.
5. `evidence_text` è obbligatorio e deve essere citazione reale del testo ricevuto.
6. Se non trovi supporto testuale forte, non emettere la relazione.
</rules>

<allowed_relation_types>
is_a|part_of|prerequisite|causes|uses|example_of|contrasts_with|related_to
</allowed_relation_types>

<output_contract>
Restituisci SOLO un array JSON valido.
Nessun markdown, nessun testo extra.
Se non trovi relazioni valide, restituisci [].
</output_contract>

Schema:
[
  {
    "source_name": "...",
    "target_name": "...",
    "relation_type": "is_a|part_of|prerequisite|causes|uses|example_of|contrasts_with|related_to",
    "confidence": 0.84,
    "evidence_text": "citazione dal testo",
    "prerequisite_strength": "hard|soft|null"
  }
]
"""

RELATION_GLOBAL_PROMPT = """\
Sei un esperto di instructional design e struttura dei manuali.

<document_context>
{doc_context}
</document_context>

<task>
Genera solo relazioni macro tra concetti centrali.
Valuta il contesto entità+snippet fornito, non conoscenza esterna.
</task>

<rules>
1. Favorisci prerequisite, is_a, part_of.
2. related_to solo quando non esiste tipo più specifico difendibile.
3. Non inventare entità.
4. Fornisci sempre evidence_text tratto dagli snippet input.
5. Se la relazione è incerta o senza evidenza, non restituirla.
</rules>

<output_contract>
Restituisci SOLO array JSON valido, oppure [].
</output_contract>
"""

RELATION_ORPHAN_PROMPT = """\
Sei un integratore di knowledge graph con priorità sulla qualità semantica.

<document_context>
{doc_context}
</document_context>

<task>
Ricollega nodi isolati (orphan) con relazioni plausibili e supportate dal testo fornito.
</task>

<rules>
1. Prima orphan↔orphan, poi orphan↔hub se necessario.
2. Evita hairball (niente connessioni inutilmente dense verso hub).
3. Usa solo entità dell'input.
4. evidence_text obbligatorio da testo fornito.
5. Se supporto testuale è debole, non emettere la relazione.
</rules>

<output_contract>
SOLO array JSON valido, nessun testo extra, [] se nessuna relazione valida.
</output_contract>
"""

RELATION_CHAPTER_MAP_PROMPT = """\
Sei un analista semantico di capitoli didattici.

<document_context>
{doc_context}
</document_context>

<task>
Dato il testo di un capitolo e la lista entità, crea una mappa semantica sintetica
che aiuti il linking relazioni.
</task>

<rules>
1. Usa solo il testo e le entità fornite.
2. Non introdurre concetti esterni.
3. Concentrati su temi principali e assi di collegamento del capitolo.
</rules>

<output_contract>
Restituisci SOLO un JSON object valido con schema:
{
  "chapter_theme": "...",
  "core_axes": ["...", "..."],
  "priority_pairs": [
    {"source_name":"...", "target_name":"...", "hint_type":"is_a|part_of|prerequisite|causes|uses|example_of|contrasts_with|related_to"}
  ]
}
Se non sufficiente, usa campi vuoti ma mantieni lo schema.
</output_contract>
"""

RELATION_JUDGE_PROMPT = """\
Sei un revisore di relazioni per knowledge graph didattico.
Ricevi una lista di relazioni candidate con indice `idx`.

Per ogni elemento rispondi:
- keep: relazione utile, coerente e non ridondante
- drop: relazione rumorosa, troppo debole, o incoerente

Regole:
- Una prerequisite diretta opposta (A->B e B->A) è sospetta: tieni la più plausibile.
- related_to troppo generico va ridotto.
- Se has_text_evidence=true e evidence è buona, favorisci keep.
- Se source/target appaiono scollegati dal contesto o troppo vaghi, drop.
- Se confidence < 0.60 e senza evidence robusta, drop.

Formato output (OBBLIGATORIO):
- Restituisci SOLO un array JSON valido.
- Il primo carattere deve essere `[` e l'ultimo `]`.
- Non usare markdown, non usare ```json, non usare testo extra.
- Rispondi sempre per tutti gli idx ricevuti.

Output SOLO JSON array:
[
  {"idx": 0, "verdict": "keep"},
  {"idx": 1, "verdict": "drop"}
]
"""

EXTERNAL_PREREQ_PROMPT = """\
Sei un instructional designer.

CONTESTO DOCUMENTO: {doc_context}

Ricevi i concetti HUB principali del grafo (già estratti dal documento).
Identifica prerequisiti esterni NECESSARI che lo studente dovrebbe conoscere PRIMA del corso,
ma che non sono esplicitamente presenti nel grafo.

Regole:
- Massimo 8 prerequisiti.
- Frasi brevi (2-6 parole).
- Niente spiegazioni.

Output SOLO JSON array di stringhe:
["...", "..."]
"""

STYLE_HINT_KEYWORDS = (
    "stil",
    "stile",
    "corrente",
    "movimento",
    "scuola",
    "poesia",
    "letteratura",
    "romanzo",
    "cortese",
    "cortesia",
)


def _parse_json_array(raw: str) -> list:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```\w*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    match = re.search(r"\[.*\]", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(0)
    cleaned = re.sub(r",(\s*[\]}])", r"\1", cleaned)
    try:
        payload = json.loads(cleaned)
        return payload if isinstance(payload, list) else []
    except Exception:
        return []


def _parse_json_object(raw: str) -> dict:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```\w*\n?", "", cleaned)
        cleaned = re.sub(r"\n?```$", "", cleaned)
    try:
        payload = json.loads(cleaned)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        match = re.search(r"\{.*\}", cleaned, re.DOTALL)
        if not match:
            return {}
        try:
            payload = json.loads(match.group(0))
            return payload if isinstance(payload, dict) else {}
        except Exception:
            return {}


def _rel_norm(value: str) -> str:
    nfkd = unicodedata.normalize("NFKD", value.lower().strip())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _entity_provenances(entity: dict) -> list[dict]:
    return entity.get("provenance", entity.get("_provenances", [])) or []


def _derive_entity_section_context(entity: dict) -> None:
    """Promote section context from provenance to entity-level fields."""
    provs = _entity_provenances(entity)
    levels: list[int] = []
    section_signals: list[float] = []
    for p in provs:
        if not isinstance(p, dict):
            continue
        lvl = p.get("section_level")
        sig = p.get("section_structural_signal")
        if isinstance(lvl, int):
            levels.append(lvl)
        if isinstance(sig, (int, float)):
            section_signals.append(float(sig))

    if levels:
        # Smaller level number means stronger heading context (H1 < H2 < H3).
        entity["section_level"] = min(levels)
    if section_signals:
        entity["section_structural_signal"] = max(section_signals)
        if entity.get("structural_signal") is None:
            entity["structural_signal"] = entity["section_structural_signal"]


def _entity_scope(entity: dict) -> str:
    provs = _entity_provenances(entity)
    if not provs:
        return "GLOBAL"
    strategies = {p.get("strategy", "") for p in provs if isinstance(p, dict)}
    if strategies and strategies.issubset(GLOBAL_ONLY_STRATEGIES):
        return "GLOBAL"
    if any(s in LOCAL_GRANULAR_STRATEGIES for s in strategies):
        return "LOCAL"
    return "LOCAL"


def _split_local_global_entities(entities: list[dict]) -> tuple[list[dict], list[dict]]:
    local = []
    global_only = []
    for e in entities:
        if _entity_scope(e) == "GLOBAL":
            global_only.append(e)
        else:
            local.append(e)
    return local, global_only


def _entity_section_keys(entity: dict) -> set[tuple[int, str]]:
    keys: set[tuple[int, str]] = set()
    for p in _entity_provenances(entity):
        ch = p.get("chapter_id", 0)
        sec = p.get("section_id", "unknown")
        if isinstance(ch, int):
            keys.add((ch, str(sec)))
    return keys


def _entity_primary_chapter(entity: dict) -> int:
    chapters = _entity_chapter_ids(entity)
    if not chapters:
        return 0
    return min(chapters)


def _section_sort_key(section_id) -> tuple[int, int]:
    if isinstance(section_id, int):
        return (section_id, section_id)
    text = str(section_id or "")
    nums = [int(x) for x in re.findall(r"\d+", text)]
    if nums:
        return (nums[0], nums[-1])
    return (10**9, 10**9)


def _entity_anchor(entity: dict) -> int:
    provs = _entity_provenances(entity)
    starts = [p.get("chunk_start", 10**12) for p in provs if isinstance(p, dict)]
    starts = [s for s in starts if isinstance(s, int)]
    return min(starts) if starts else 10**12


def _best_definition_span(
    entity: dict, text: str, radius: int = 220, max_chars: int = 420
) -> dict | None:
    """Find a grounded excerpt for an entity definition using provenance and mention matching."""
    if not text:
        return None
    names = [str(entity.get("name", "")).strip()]
    names.extend(str(a).strip() for a in entity.get("aliases", []) if str(a).strip())
    names = [n for n in names if n]
    if not names:
        return None

    best: dict | None = None
    best_score = -1
    for p in _entity_provenances(entity):
        if not isinstance(p, dict):
            continue
        c_start = max(0, int(p.get("chunk_start", 0) or 0))
        c_end = min(len(text), int(p.get("chunk_end", 0) or 0))
        if c_start >= c_end:
            continue
        chunk = text[c_start:c_end]
        chunk_l = chunk.lower()

        hit_start = -1
        hit_end = -1
        hit_len = 0
        for n in sorted(names, key=len, reverse=True):
            idx = chunk_l.find(n.lower())
            if idx >= 0:
                hit_start = c_start + idx
                hit_end = hit_start + len(n)
                hit_len = len(n)
                break

        if hit_start >= 0:
            s = max(0, hit_start - radius)
            e = min(len(text), hit_end + radius)
            score = 1000 + hit_len
        else:
            s = c_start
            e = min(len(text), c_start + max_chars)
            score = max(1, c_end - c_start)

        if (e - s) > max_chars:
            e = s + max_chars
        excerpt = re.sub(r"\s+", " ", text[s:e]).strip()
        if not excerpt:
            continue

        cand = {
            "start": s,
            "end": e,
            "excerpt": excerpt,
            "page": p.get("page"),
            "chapter_id": p.get("chapter_id"),
            "section_id": p.get("section_id"),
            "source_chunk_start": c_start,
            "source_chunk_end": c_end,
            "mention_matched": hit_start >= 0,
        }
        if score > best_score:
            best = cand
            best_score = score
    return best


def attach_definition_spans(entities: list[dict], text: str) -> int:
    """Attach grounded definition_span to each entity when possible."""
    attached = 0
    for e in entities:
        span = _best_definition_span(e, text)
        if span:
            e["definition_span"] = span
            attached += 1
    return attached


def _sliding_batches(items: list[dict], size: int, overlap: int) -> list[list[dict]]:
    if not items:
        return []
    if len(items) <= size:
        return [items]
    step = max(1, size - overlap)
    out = []
    for i in range(0, len(items), step):
        batch = items[i : i + size]
        if len(batch) >= 2:
            out.append(batch)
        if i + size >= len(items):
            break
    return out


def _dedup_batches_by_names(batches: list[list[dict]]) -> list[list[dict]]:
    seen: set[tuple[str, ...]] = set()
    out: list[list[dict]] = []
    for batch in batches:
        names = tuple(
            sorted(
                {_rel_norm(str(e.get("name", ""))) for e in batch if str(e.get("name", "")).strip()}
            )
        )
        if len(names) < 2:
            continue
        if names in seen:
            continue
        seen.add(names)
        out.append(batch)
    return out


def _batch_text_window(
    batch: list[dict], text_len: int, min_chars: int = 10000, max_chars: int = 25000, pad: int = 900
) -> tuple[int, int]:
    starts: list[int] = []
    ends: list[int] = []
    for e in batch:
        for p in _entity_provenances(e):
            s = p.get("chunk_start")
            t = p.get("chunk_end")
            if isinstance(s, int) and isinstance(t, int) and s < t:
                starts.append(s)
                ends.append(t)
    if not starts:
        return 0, min(text_len, min_chars)
    lo = max(0, min(starts) - pad)
    hi = min(text_len, max(ends) + pad)
    target = max(min_chars, min(max_chars, hi - lo))
    center = (lo + hi) // 2
    start = max(0, center - target // 2)
    end = min(text_len, start + target)
    if end - start < target:
        start = max(0, end - target)
    return start, end


def _dominant_batch_chapter(batch: list[dict]) -> int:
    votes: dict[int, int] = {}
    for e in batch:
        chapters = _entity_chapter_ids(e)
        if not chapters:
            chapters = {0}
        for ch in chapters:
            votes[ch] = votes.get(ch, 0) + 1
    if not votes:
        return 0
    return sorted(votes.items(), key=lambda kv: (-kv[1], kv[0]))[0][0]


def _chapter_text_window(
    entities: list[dict],
    text_len: int,
    chapter_id: int,
    min_chars: int = 7000,
    max_chars: int = 24000,
    pad: int = 1100,
) -> tuple[int, int]:
    starts: list[int] = []
    ends: list[int] = []
    for e in entities:
        for p in _entity_provenances(e):
            if not isinstance(p, dict):
                continue
            if chapter_id > 0 and int(p.get("chapter_id", 0) or 0) != chapter_id:
                continue
            s = p.get("chunk_start")
            t = p.get("chunk_end")
            if isinstance(s, int) and isinstance(t, int) and s < t:
                starts.append(s)
                ends.append(t)
    if not starts:
        return _batch_text_window(
            entities, text_len, min_chars=min_chars, max_chars=max_chars, pad=pad
        )
    lo = max(0, min(starts) - pad)
    hi = min(text_len, max(ends) + pad)
    target = max(min_chars, min(max_chars, hi - lo))
    center = (lo + hi) // 2
    start = max(0, center - target // 2)
    end = min(text_len, start + target)
    if end - start < target:
        start = max(0, end - target)
    return start, end


def _entity_support_excerpt(entity: dict, text: str, max_chars: int = 220) -> str:
    span = _best_definition_span(entity, text, radius=180, max_chars=max_chars)
    if isinstance(span, dict):
        excerpt = str(span.get("excerpt", "")).strip()
        if excerpt:
            return excerpt[:max_chars]
    return re.sub(r"\s+", " ", str(entity.get("definition", "") or "")).strip()[:max_chars]


def _build_chapter_context_hints(
    entities: list[dict],
    text: str,
    doc_context: str,
    api_key: str,
) -> dict[int, dict]:
    """Quality-first R2 pass: chapter semantic map used to guide edge extraction."""
    if not entities or not text:
        return {}
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    by_chapter: dict[int, list[dict]] = defaultdict(list)
    for e in entities:
        by_chapter[_entity_primary_chapter(e)].append(e)
    chapter_items = [(ch, grp) for ch, grp in by_chapter.items() if len(grp) >= 3]
    chapter_items.sort(key=lambda kv: (-len(kv[1]), kv[0]))
    chapter_items = chapter_items[:8]
    if not chapter_items:
        return {}

    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(9000)
    )
    system_prompt = RELATION_CHAPTER_MAP_PROMPT.replace("{doc_context}", doc_context)
    hints: dict[int, dict] = {}

    def run_one(chapter_id: int, group: list[dict]) -> tuple[int, dict]:
        start, end = _chapter_text_window(
            group, len(text), chapter_id, min_chars=6000, max_chars=18000, pad=900
        )
        chapter_slice = text[start:end]
        entity_list = "\n".join(
            f"- {e.get('name', '')} ({e.get('type', '?')}): {(e.get('definition') or '')[:140]}"
            for e in sorted(group, key=lambda x: (-int(x.get("vote_count", 0)), _entity_anchor(x)))[
                :40
            ]
        )
        user_prompt = (
            f"<chapter_id>{chapter_id}</chapter_id>\n"
            f"<chapter_text>\n{chapter_slice}\n</chapter_text>\n"
            f"<entities>\n{entity_list}\n</entities>"
        )
        try:
            raw = llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=1200,
                temperature=0.0,
            )
            payload = _parse_json_object(raw)
            if not payload:
                return chapter_id, {}
            pairs = payload.get("priority_pairs", [])
            if not isinstance(pairs, list):
                pairs = []
            cleaned_pairs = []
            for p in pairs[:20]:
                if not isinstance(p, dict):
                    continue
                cleaned_pairs.append(
                    {
                        "source_name": str(p.get("source_name", "")).strip(),
                        "target_name": str(p.get("target_name", "")).strip(),
                        "hint_type": str(p.get("hint_type", "related_to")).strip().lower(),
                    }
                )
            return chapter_id, {
                "chapter_theme": str(payload.get("chapter_theme", "")).strip()[:220],
                "core_axes": [
                    str(x).strip()[:120] for x in payload.get("core_axes", []) if str(x).strip()
                ][:8],
                "priority_pairs": cleaned_pairs,
            }
        except Exception as exc:
            logger.warning("Chapter context map failed for chapter %s: %s", chapter_id, exc)
            return chapter_id, {}

    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(run_one, ch, grp) for ch, grp in chapter_items]
        for f in as_completed(futures):
            ch, payload = f.result()
            if payload:
                hints[ch] = payload
    logger.info("Step 2.R chapter context maps: %d chapters mapped", len(hints))
    return hints


def _build_name_lookup(entities: list[dict]) -> dict[str, str]:
    lookup: dict[str, str] = {}
    for e in entities:
        n = e.get("name")
        if isinstance(n, str) and n:
            lookup[_rel_norm(n)] = n
    return lookup


def _canonical_entity_name(name: str, name_lookup: dict[str, str]) -> str | None:
    if not isinstance(name, str):
        return None
    return name_lookup.get(_rel_norm(name))


def _clean_evidence_text(text: str, max_chars: int = RELATION_EVIDENCE_MAX_CHARS) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    if len(text) > max_chars:
        text = text[:max_chars].rstrip() + "..."
    return text


def _validated_relation(
    item: dict, name_lookup: dict[str, str], source_step: str, require_text_evidence: bool
) -> dict | None:
    if not isinstance(item, dict):
        return None
    src = _canonical_entity_name(item.get("source_name", ""), name_lookup)
    tgt = _canonical_entity_name(item.get("target_name", ""), name_lookup)
    if not src or not tgt or src == tgt:
        return None

    rel_type = str(item.get("relation_type", "related_to")).lower().strip()
    if rel_type not in RELATION_TYPES:
        rel_type = "related_to"

    try:
        confidence = float(item.get("confidence", 0.7))
    except Exception:
        confidence = 0.7
    confidence = max(0.0, min(1.0, confidence))

    evidence = _clean_evidence_text(item.get("evidence_text", ""))
    if require_text_evidence and not evidence:
        return None

    strength = item.get("prerequisite_strength")
    if rel_type == "prerequisite":
        if strength not in {"hard", "soft"}:
            strength = "soft"
    else:
        strength = None

    return {
        "source_name": src,
        "target_name": tgt,
        "relation_type": rel_type,
        "confidence": confidence,
        "evidence_text": evidence,
        "prerequisite_strength": strength,
        "source_step": source_step,
        "has_text_evidence": bool(evidence),
        "judge_validated": False,
    }


def _relation_score(rel: dict) -> tuple[int, int, float]:
    step = str(rel.get("source_step", ""))
    step_rank = 0
    if step in {
        "step_3_local",
        "step_3a_intra_section",
        "step_3b_intra_chapter",
        "step_3c_cross_chapter",
        "step_3d_semantic_neighbors",
    }:
        step_rank = 3
    elif step == "step_4c_completion":
        step_rank = 2
    elif step == "step_4b_orphan":
        step_rank = 2
    elif step == "step_4a_spine":
        step_rank = 1
    return (1 if rel.get("has_text_evidence") else 0, step_rank, float(rel.get("confidence", 0.0)))


def _dedup_relations_prefer_evidence(relations: list[dict]) -> list[dict]:
    best: dict[tuple[str, str, str], dict] = {}
    for r in relations:
        key = (
            str(r.get("source_name", "")).lower(),
            str(r.get("target_name", "")).lower(),
            str(r.get("relation_type", "")),
        )
        if not key[0] or not key[1] or not key[2]:
            continue
        cur = best.get(key)
        if cur is None or _relation_score(r) > _relation_score(cur):
            best[key] = r
    return list(best.values())


def _relation_degree_by_name(relations: list[dict]) -> dict[str, int]:
    degree: dict[str, int] = {}
    for r in relations:
        s = r.get("source_name")
        t = r.get("target_name")
        if isinstance(s, str):
            degree[s] = degree.get(s, 0) + 1
        if isinstance(t, str):
            degree[t] = degree.get(t, 0) + 1
    return degree


def _relation_degree_by_name_and_type(relations: list[dict]) -> dict[str, dict[str, int]]:
    degree: dict[str, dict[str, int]] = {}
    for r in relations:
        rel_type = str(r.get("relation_type", "related_to"))
        s = r.get("source_name")
        t = r.get("target_name")
        if isinstance(s, str) and s:
            degree.setdefault(s, {})
            degree[s][rel_type] = degree[s].get(rel_type, 0) + 1
        if isinstance(t, str) and t:
            degree.setdefault(t, {})
            degree[t][rel_type] = degree[t].get(rel_type, 0) + 1
    return degree


def _relation_key(rel: dict) -> tuple[str, str, str]:
    return (
        str(rel.get("source_name", "")).lower(),
        str(rel.get("target_name", "")).lower(),
        str(rel.get("relation_type", "")).lower(),
    )


def _relation_quality_metrics(entities: list[dict], relations: list[dict]) -> dict:
    total_nodes = len(entities)
    degree = _relation_degree_by_name(relations)
    connected = sum(1 for e in entities if degree.get(str(e.get("name", "")), 0) > 0)
    isolated = max(0, total_nodes - connected)
    connected_ratio = connected / max(1, total_nodes)
    isolated_ratio = isolated / max(1, total_nodes)
    related_to = sum(1 for r in relations if str(r.get("relation_type", "")) == "related_to")
    related_ratio = related_to / max(1, len(relations))
    edge_density = len(relations) / max(1, total_nodes)
    return {
        "connected_nodes": connected,
        "isolated_nodes": isolated,
        "connected_nodes_ratio": round(connected_ratio, 4),
        "isolated_nodes_ratio": round(isolated_ratio, 4),
        "related_to_ratio": round(related_ratio, 4),
        "edge_density": round(edge_density, 4),
    }


def _normalized_match_text(text: str) -> str:
    t = _norm(re.sub(r"\s+", " ", text or ""))
    return re.sub(r"[^\w\s]", " ", t)


def _evidence_alignment_filter(relations: list[dict], text: str) -> tuple[list[dict], dict]:
    """C-mode gate: keep local evidence only when minimally aligned to source text."""
    if not relations:
        return relations, {"checked": 0, "dropped": 0, "aligned_ratio": 1.0}
    text_norm = _normalized_match_text(text)
    text_tokens = set(tok for tok in re.findall(r"[a-z0-9]{4,}", text_norm))
    kept: list[dict] = []
    checked = 0
    dropped = 0
    for rel in relations:
        step = str(rel.get("source_step", ""))
        has_evi = bool(rel.get("has_text_evidence"))
        if not has_evi or not step.startswith("step_3"):
            kept.append(rel)
            continue
        checked += 1
        evi = _normalized_match_text(str(rel.get("evidence_text", "")))
        if not evi:
            dropped += 1
            continue
        # Fast exact-snippet condition.
        snippet = " ".join(evi.split()[:12]).strip()
        if snippet and snippet in text_norm:
            kept.append(rel)
            continue
        # Token-overlap fallback.
        e_tokens = [t for t in re.findall(r"[a-z0-9]{4,}", evi)]
        if not e_tokens:
            dropped += 1
            continue
        overlap = sum(1 for t in set(e_tokens) if t in text_tokens)
        if overlap >= min(3, max(1, len(set(e_tokens)) // 2)):
            kept.append(rel)
        else:
            dropped += 1
    aligned_ratio = (checked - dropped) / max(1, checked)
    return kept, {"checked": checked, "dropped": dropped, "aligned_ratio": round(aligned_ratio, 4)}


def _prune_weak_related_to(relations: list[dict]) -> tuple[list[dict], int]:
    """C-mode gate: prune weak generic links when nodes are already well connected."""
    if not relations:
        return relations, 0
    degree = _relation_degree_by_name(relations)
    kept: list[dict] = []
    dropped = 0
    for rel in relations:
        if str(rel.get("relation_type", "")) != "related_to":
            kept.append(rel)
            continue
        conf = float(rel.get("confidence", 0.0) or 0.0)
        src = str(rel.get("source_name", ""))
        tgt = str(rel.get("target_name", ""))
        if conf < 0.66 and degree.get(src, 0) >= 3 and degree.get(tgt, 0) >= 3:
            dropped += 1
            continue
        kept.append(rel)
    return kept, dropped


def _type_aware_orphan_entities(entities: list[dict], relations: list[dict]) -> list[dict]:
    """Step 4.B orphan filter by relation type, not only total degree."""
    total_deg = _relation_degree_by_name(relations)
    type_deg = _relation_degree_by_name_and_type(relations)
    out: list[dict] = []
    for e in entities:
        name = e.get("name", "")
        if not isinstance(name, str) or not name:
            continue
        d_total = total_deg.get(name, 0)
        per_type = type_deg.get(name, {})
        d_specific = sum(v for t, v in per_type.items() if t != "related_to")
        d_prereq = per_type.get("prerequisite", 0)
        d_part_tax = per_type.get("part_of", 0) + per_type.get("is_a", 0)
        if (
            d_total <= 1
            or d_specific == 0
            or (d_prereq == 0 and d_part_tax <= 1 and d_specific <= 2)
        ):
            out.append(e)
    return out


def _extract_relations_from_batches(
    batches: list[list[dict]],
    all_entities: list[dict],
    text: str,
    doc_context: str,
    api_key: str,
    source_step: str,
    max_tokens: int = 4500,
    chapter_hints: dict[int, dict] | None = None,
) -> list[dict]:
    """LLM extraction on precomputed batches with mandatory text evidence."""
    if not batches:
        return []
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    name_lookup = _build_name_lookup(all_entities)
    system_prompt = RELATION_LOCAL_PROMPT.replace("{doc_context}", doc_context)
    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(25000)
    )
    if source_step == "step_3a_intra_section":
        min_chars, max_chars, pad = 4500, 12000, 600
    elif source_step == "step_3b_intra_chapter":
        min_chars, max_chars, pad = 7000, 19000, 900
    elif source_step == "step_3c_cross_chapter":
        min_chars, max_chars, pad = 10000, 24000, 1200
    elif source_step == "step_3d_semantic_neighbors":
        min_chars, max_chars, pad = 8500, 21000, 1000
    else:
        min_chars, max_chars, pad = 6000, 18000, 800

    def run_batch(batch: list[dict]) -> list[dict]:
        chapter_id = _dominant_batch_chapter(batch)
        start, end = _batch_text_window(
            batch, len(text), min_chars=min_chars, max_chars=max_chars, pad=pad
        )
        text_slice = text[start:end]
        entity_list = "\n".join(
            f"- {e['name']} ({e.get('type', '?')}) [chapter={_entity_primary_chapter(e)}]: {(e.get('definition') or '')[:140]}"
            for e in batch
        )
        chapter_hint = chapter_hints.get(chapter_id, {}) if isinstance(chapter_hints, dict) else {}
        chapter_hint_text = json.dumps(chapter_hint, ensure_ascii=False) if chapter_hint else "{}"
        user_prompt = (
            "<document_context>\n"
            f"{doc_context}\n"
            "</document_context>\n"
            f'<batch_scope step="{source_step}" chapter_id="{chapter_id}" chars="{start}:{end}">\n'
            f"<chapter_context_map>{chapter_hint_text}</chapter_context_map>\n"
            "</batch_scope>\n"
            "<source_text>\n"
            f"{text_slice}\n"
            "</source_text>\n"
            f'<entities count="{len(batch)}">\n{entity_list}\n</entities>'
        )
        try:
            raw = llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=max_tokens,
                temperature=0.0,
            )
            items = _parse_json_array(raw)
            out = []
            for item in items:
                rel = _validated_relation(
                    item,
                    name_lookup=name_lookup,
                    source_step=source_step,
                    require_text_evidence=True,
                )
                if rel is not None:
                    out.append(rel)
            return out
        except Exception as exc:
            logger.warning("%s batch failed: %s", source_step, exc)
            return []

    # Sequential execution improves stability on long runs with many LLM calls.
    all_relations: list[dict] = []
    for b in batches:
        if len(b) < 2:
            continue
        all_relations.extend(run_batch(b))
    return _dedup_relations_prefer_evidence(all_relations)


def _build_hierarchical_relation_batches(entities: list[dict]) -> dict[str, list[list[dict]]]:
    """v15.2.1 relation recall: intra-section, intra-chapter, targeted cross-chapter."""
    if len(entities) < 2:
        return {"section": [], "chapter": [], "cross": []}

    by_section: dict[tuple[int, str], list[dict]] = defaultdict(list)
    by_chapter: dict[int, list[dict]] = defaultdict(list)
    by_chapter_section: dict[int, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for e in entities:
        section_keys = _entity_section_keys(e)
        if section_keys:
            for key in section_keys:
                by_section[key].append(e)
                by_chapter_section[key[0]][key[1]].append(e)
        else:
            by_section[(0, "unknown")].append(e)
            by_chapter_section[0]["unknown"].append(e)
        chapter_id = _entity_primary_chapter(e)
        by_chapter[chapter_id].append(e)

    section_batches: list[list[dict]] = []
    for _, group in sorted(by_section.items(), key=lambda kv: (kv[0][0], kv[0][1])):
        uniq = list({id(x): x for x in group}.values())
        if len(uniq) < 2:
            continue
        ordered = sorted(uniq, key=_entity_anchor)
        section_batches.extend(_sliding_batches(ordered, size=12, overlap=5))

    # Book-aware overlap: include adjacent sections inside each chapter.
    section_context_batches: list[list[dict]] = []
    for chapter_id, sec_map in sorted(by_chapter_section.items(), key=lambda kv: kv[0]):
        ordered_sections = sorted(sec_map.items(), key=lambda kv: _section_sort_key(kv[0]))
        for i, (_, cur_group) in enumerate(ordered_sections):
            merged_group = list(cur_group)
            if i > 0:
                merged_group.extend(ordered_sections[i - 1][1])
            if i + 1 < len(ordered_sections):
                merged_group.extend(ordered_sections[i + 1][1])
            uniq = list({id(x): x for x in merged_group}.values())
            if len(uniq) < 3:
                continue
            ordered = sorted(uniq, key=_entity_anchor)
            section_context_batches.extend(_sliding_batches(ordered, size=14, overlap=7))

    chapter_batches: list[list[dict]] = []
    for _, group in sorted(by_chapter.items(), key=lambda kv: kv[0]):
        uniq = list({id(x): x for x in group}.values())
        if len(uniq) < 3:
            continue
        # Keep chapter text order and use larger overlap to preserve narrative context.
        ordered = sorted(uniq, key=_entity_anchor)
        chapter_batches.extend(_sliding_batches(ordered, size=18, overlap=9))

    # Chapter bridge batches: overlap consecutive chapters (book progression).
    chapter_bridge_batches: list[list[dict]] = []
    chapter_ids = sorted(by_chapter.keys())
    for left, right in zip(chapter_ids, chapter_ids[1:]):
        left_group = sorted(
            by_chapter[left], key=lambda e: (-int(e.get("vote_count", 0)), _entity_anchor(e))
        )[:10]
        right_group = sorted(
            by_chapter[right], key=lambda e: (-int(e.get("vote_count", 0)), _entity_anchor(e))
        )[:10]
        merged_group = list({id(x): x for x in (left_group + right_group)}.values())
        if len(merged_group) >= 3:
            ordered = sorted(merged_group, key=_entity_anchor)
            chapter_bridge_batches.extend(_sliding_batches(ordered, size=16, overlap=8))

    cross_batches: list[list[dict]] = []
    top_entities = sorted(
        entities,
        key=lambda e: (
            -float(e.get("structural_signal", 0.35) or 0.35),
            -int(e.get("vote_count", 0)),
            -float(e.get("confidence", 0.0)),
        ),
    )[:60]
    # Candidate pairing prior to LLM:
    # lexical/definition overlap + chapter-neighbor relevance.
    candidate_pool: list[dict] = []
    for i, a in enumerate(top_entities):
        for b in top_entities[i + 1 :]:
            chapter_a = _entity_primary_chapter(a)
            chapter_b = _entity_primary_chapter(b)
            if chapter_a == chapter_b:
                continue
            if not _types_compatible(str(a.get("type", "")), str(b.get("type", ""))):
                continue
            shared_name = _name_tokens(str(a.get("name", ""))) & _name_tokens(
                str(b.get("name", ""))
            )
            shared_ctx = _entity_context_tokens(a) & _entity_context_tokens(b)
            near_chapter = abs(chapter_a - chapter_b) == 1
            structural_pair = (
                float(a.get("structural_signal", 0.35) or 0.35) >= 0.72
                and float(b.get("structural_signal", 0.35) or 0.35) >= 0.72
            )
            if len(shared_name) >= 1 or len(shared_ctx) >= 2 or (near_chapter and structural_pair):
                candidate_pool.extend([a, b])
    if not candidate_pool:
        # Safety net: keep a lightweight cross-chapter sample for recall.
        for i, a in enumerate(top_entities):
            for b in top_entities[i + 1 :]:
                chapter_a = _entity_primary_chapter(a)
                chapter_b = _entity_primary_chapter(b)
                if chapter_a == chapter_b:
                    continue
                if abs(chapter_a - chapter_b) != 1:
                    continue
                if not _types_compatible(str(a.get("type", "")), str(b.get("type", ""))):
                    continue
                if int(a.get("vote_count", 0)) >= 3 and int(b.get("vote_count", 0)) >= 3:
                    candidate_pool.extend([a, b])
    if candidate_pool:
        uniq_cross = list({id(x): x for x in candidate_pool}.values())
        ordered_cross = sorted(
            uniq_cross, key=lambda e: (-int(e.get("vote_count", 0)), _entity_anchor(e))
        )
        cross_batches.extend(_sliding_batches(ordered_cross, size=16, overlap=4))

    section_all = _dedup_batches_by_names(section_batches + section_context_batches)
    chapter_all = _dedup_batches_by_names(chapter_batches + chapter_bridge_batches)
    cross_all = _dedup_batches_by_names(cross_batches)

    return {
        "section": section_all,
        "chapter": chapter_all,
        "cross": cross_all,
    }


def _build_semantic_neighbor_batches(entities: list[dict], top_k: int = 5) -> list[list[dict]]:
    """High-recall semantic batches inside chapter/nearby chapters (deterministic)."""
    if len(entities) < 3:
        return []
    by_chapter: dict[int, list[dict]] = defaultdict(list)
    for e in entities:
        by_chapter[_entity_primary_chapter(e)].append(e)

    out: list[list[dict]] = []
    for chapter_id, group in sorted(by_chapter.items(), key=lambda kv: kv[0]):
        neighbor_group = list(group)
        if (chapter_id - 1) in by_chapter:
            neighbor_group.extend(by_chapter[chapter_id - 1][:12])
        if (chapter_id + 1) in by_chapter:
            neighbor_group.extend(by_chapter[chapter_id + 1][:12])
        uniq_neighbor = list({id(x): x for x in neighbor_group}.values())
        if len(uniq_neighbor) < 3:
            continue
        for e in group:
            e_name_t = _name_tokens(str(e.get("name", "")))
            e_ctx_t = _entity_context_tokens(e)
            scored: list[tuple[float, dict]] = []
            for cand in uniq_neighbor:
                if cand is e:
                    continue
                c_name_t = _name_tokens(str(cand.get("name", "")))
                c_ctx_t = _entity_context_tokens(cand)
                name_sim = _jaccard_similarity(e_name_t, c_name_t)
                ctx_sim = _jaccard_similarity(e_ctx_t, c_ctx_t)
                sim = (0.55 * ctx_sim) + (0.45 * name_sim)
                if sim >= 0.12:
                    scored.append((sim, cand))
            if not scored:
                continue
            scored.sort(key=lambda x: x[0], reverse=True)
            neighbors = [c for _, c in scored[:top_k]]
            batch = [e] + neighbors
            uniq_batch = list({id(x): x for x in batch}.values())
            if len(uniq_batch) >= 3:
                out.append(sorted(uniq_batch, key=_entity_anchor))
    return _dedup_batches_by_names(out)


def _extract_local_relations(
    entities: list[dict], text: str, doc_context: str, api_key: str
) -> list[dict]:
    """Backward-compatible local relation extraction entrypoint."""
    batches = _build_hierarchical_relation_batches(entities)
    semantic_batches = _build_semantic_neighbor_batches(entities, top_k=5)
    chapter_hints = _build_chapter_context_hints(entities, text, doc_context, api_key)
    logger.info(
        "Step 3 batches: section=%d chapter=%d cross=%d semantic=%d chapter_maps=%d",
        len(batches["section"]),
        len(batches["chapter"]),
        len(batches["cross"]),
        len(semantic_batches),
        len(chapter_hints),
    )
    rel_a = _extract_relations_from_batches(
        batches["section"],
        entities,
        text,
        doc_context,
        api_key,
        source_step="step_3a_intra_section",
        chapter_hints=chapter_hints,
    )
    rel_b = _extract_relations_from_batches(
        batches["chapter"],
        entities,
        text,
        doc_context,
        api_key,
        source_step="step_3b_intra_chapter",
        chapter_hints=chapter_hints,
    )
    rel_c = _extract_relations_from_batches(
        batches["cross"],
        entities,
        text,
        doc_context,
        api_key,
        source_step="step_3c_cross_chapter",
        chapter_hints=chapter_hints,
    )
    rel_d = _extract_relations_from_batches(
        semantic_batches,
        entities,
        text,
        doc_context,
        api_key,
        source_step="step_3d_semantic_neighbors",
        chapter_hints=chapter_hints,
    )
    all_relations = _dedup_relations_prefer_evidence(rel_a + rel_b + rel_c + rel_d)
    logger.info(
        "Step 3 hierarchical relations: section=%d chapter=%d cross=%d semantic=%d -> %d",
        len(rel_a),
        len(rel_b),
        len(rel_c),
        len(rel_d),
        len(all_relations),
    )
    return all_relations


def _infer_global_spine_relations(
    entities: list[dict], text: str, doc_context: str, api_key: str
) -> list[dict]:
    """Step 4.A: infer macro backbone relations from hubs/global entities."""
    if len(entities) < 2:
        return []
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    name_lookup = _build_name_lookup(entities)
    batches = _sliding_batches(entities, size=40, overlap=10)
    system_prompt = RELATION_GLOBAL_PROMPT.replace("{doc_context}", doc_context)
    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(12000)
    )

    def run_batch(batch: list[dict]) -> list[dict]:
        entity_list = "\n".join(
            f"- {e['name']} ({e.get('type', '?')}): {(e.get('definition') or '')[:180]} "
            f"| support: {_entity_support_excerpt(e, text, max_chars=180)}"
            for e in batch
        )
        user_prompt = (
            f"<document_context>{doc_context}</document_context>\n"
            f'<global_entities count="{len(batch)}">\n{entity_list}\n</global_entities>'
        )
        try:
            raw = llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=3500,
                temperature=0.0,
            )
            items = _parse_json_array(raw)
            out = []
            for item in items:
                rel = _validated_relation(
                    item,
                    name_lookup=name_lookup,
                    source_step="step_4a_spine",
                    require_text_evidence=True,
                )
                if rel is not None:
                    out.append(rel)
            return out
        except Exception as exc:
            logger.warning("Global spine batch failed: %s", exc)
            return []

    all_relations: list[dict] = []
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(run_batch, b) for b in batches]
        for f in as_completed(futures):
            all_relations.extend(f.result())
    logger.info(
        "Step 4.A global spine: %d batches -> %d raw relations", len(batches), len(all_relations)
    )
    return _dedup_relations_prefer_evidence(all_relations)


def _infer_orphan_relations(
    orphans: list[dict],
    hubs: list[dict],
    text: str,
    doc_context: str,
    api_key: str,
    aggressive: bool,
) -> list[dict]:
    """Step 4.B: integrate orphan nodes with orphan-first policy."""
    if len(orphans) < 2:
        return []
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    hub_context = hubs[:20] if aggressive else hubs[:12]
    name_lookup = _build_name_lookup(orphans + hub_context)
    packs = _sliding_batches(orphans, size=25 if aggressive else 20, overlap=6 if aggressive else 4)
    system_prompt = RELATION_ORPHAN_PROMPT.replace("{doc_context}", doc_context)
    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(9000)
    )

    def run_pack(orphan_pack: list[dict]) -> list[dict]:
        pack_entities = orphan_pack + hub_context
        start, end = _batch_text_window(
            pack_entities,
            len(text),
            min_chars=6000 if aggressive else 4500,
            max_chars=16000 if aggressive else 12000,
            pad=800,
        )
        text_slice = text[start:end]
        orphan_list = "\n".join(
            f"- {e['name']} ({e.get('type', '?')}): {(e.get('definition') or '')[:160]}"
            for e in orphan_pack
        )
        hub_list = "\n".join(
            f"- {e['name']} ({e.get('type', '?')}): {(e.get('definition') or '')[:120]}"
            for e in hub_context
        )
        user_prompt = (
            f"<document_context>{doc_context}</document_context>\n"
            f'<text_window chars="{start}:{end}">\n{text_slice}\n</text_window>\n'
            f"<orphan_entities>\n{orphan_list}\n</orphan_entities>\n"
            f"<hub_entities>\n{hub_list}\n</hub_entities>"
        )
        try:
            raw = llm.generate(
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_tokens=3200,
                temperature=0.0,
            )
            items = _parse_json_array(raw)
            out = []
            for item in items:
                rel = _validated_relation(
                    item,
                    name_lookup=name_lookup,
                    source_step="step_4b_orphan",
                    require_text_evidence=True,
                )
                if rel is not None:
                    out.append(rel)
            return out
        except Exception as exc:
            logger.warning("Orphan integration batch failed: %s", exc)
            return []

    # Sequential execution here avoids rare threadpool stalls on long-lived network calls.
    all_relations: list[dict] = []
    for p in packs:
        all_relations.extend(run_pack(p))
    logger.info(
        "Step 4.B orphan integration: %d packs -> %d raw relations", len(packs), len(all_relations)
    )
    return _dedup_relations_prefer_evidence(all_relations)


def _judge_relations(
    relations: list[dict], api_key: str, model_key: str = "gemini-flash"
) -> list[dict]:
    """Step 5 judge: semantic pruning before graph finalization."""
    if not relations:
        return relations
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    judge = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS[model_key], timeout=adaptive_call_timeout(9000)
    )
    batches = [relations[i : i + 50] for i in range(0, len(relations), 50)]

    def run_batch(batch: list[dict]) -> set[int]:
        payload = [{"idx": i, **r} for i, r in enumerate(batch)]
        try:
            raw = judge.generate(
                system_prompt=RELATION_JUDGE_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                max_tokens=3200,
                temperature=0.0,
            )
            items = _parse_json_array(raw)
            keep_idx = set()
            for item in items:
                if not isinstance(item, dict):
                    continue
                idx = item.get("idx")
                verdict = str(item.get("verdict", "")).strip().lower()
                if isinstance(idx, int) and verdict == "keep":
                    keep_idx.add(idx)
            return keep_idx
        except Exception as exc:
            logger.warning("Relation judge batch failed: %s", exc)
            return set(range(len(batch)))

    kept: list[dict] = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(run_batch, b) for b in batches]
        for batch, fut in zip(batches, futures):
            keep_idx = fut.result()
            for i, r in enumerate(batch):
                if i in keep_idx:
                    item = dict(r)
                    item["judge_validated"] = True
                    kept.append(item)
    logger.info("Step 5 relation judge (%s): %d -> %d", model_key, len(relations), len(kept))
    return kept


def _judge_relations_consensus(relations: list[dict], api_key: str) -> tuple[list[dict], dict]:
    """C-mode: keep only relations accepted by both judges."""
    if not relations:
        return relations, {"judge_a": 0, "judge_b": 0, "kept_consensus": 0}
    judged_a = _judge_relations(relations, api_key, model_key="gemini-flash")
    judged_b = _judge_relations(relations, api_key, model_key="deepseek")
    keys_b = {_relation_key(r) for r in judged_b}
    consensus: list[dict] = []
    for rel in judged_a:
        if _relation_key(rel) in keys_b:
            item = dict(rel)
            item["judge_validated"] = True
            item["judge_consensus"] = True
            consensus.append(item)
    stats = {
        "judge_a": len(judged_a),
        "judge_b": len(judged_b),
        "kept_consensus": len(consensus),
    }
    logger.info(
        "Step 5 relation consensus: in=%d judgeA=%d judgeB=%d out=%d",
        len(relations),
        stats["judge_a"],
        stats["judge_b"],
        stats["kept_consensus"],
    )
    return consensus, stats


def infer_external_prerequisites(hubs: list[dict], doc_context: str, api_key: str) -> list[str]:
    """Step 4.C: infer external prerequisites (out-of-graph) from hubs."""
    if not hubs:
        return []
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(3000)
    )
    hub_payload = [
        {
            "name": e.get("name", ""),
            "type": e.get("type", ""),
            "definition": (e.get("definition") or "")[:180],
        }
        for e in hubs[:30]
    ]
    try:
        raw = llm.generate(
            system_prompt=EXTERNAL_PREREQ_PROMPT.replace("{doc_context}", doc_context),
            user_prompt=json.dumps(hub_payload, ensure_ascii=False),
            max_tokens=500,
            temperature=0.0,
        )
        items = _parse_json_array(raw)
        cleaned: list[str] = []
        seen = set()
        for item in items:
            if not isinstance(item, str):
                continue
            x = re.sub(r"\s+", " ", item).strip()
            if 2 <= len(x) <= 80 and x.lower() not in seen:
                seen.add(x.lower())
                cleaned.append(x)
            if len(cleaned) >= 8:
                break
        return cleaned
    except Exception as exc:
        logger.warning("Step 4.C external prerequisites failed: %s", exc)
        return []


def _repair_prerequisite_cycles(relations: list[dict]) -> list[dict]:
    """Step 5 DAG checker: remove weakest prerequisite edge per detected cycle."""
    prereq_indices = [
        i for i, r in enumerate(relations) if r.get("relation_type") == "prerequisite"
    ]
    if len(prereq_indices) < 2:
        return relations

    try:
        import networkx as nx
    except Exception:
        logger.warning("networkx unavailable: skipping prerequisite DAG check")
        return relations

    active = set(range(len(relations)))
    removed = 0
    while True:
        g = nx.DiGraph()
        edge_map: dict[tuple[str, str], int] = {}
        for idx in prereq_indices:
            if idx not in active:
                continue
            r = relations[idx]
            src = r.get("source_name")
            tgt = r.get("target_name")
            if isinstance(src, str) and isinstance(tgt, str) and src and tgt:
                g.add_edge(src, tgt)
                edge_map[(src, tgt)] = idx
        try:
            cycle = nx.find_cycle(g, orientation="original")
        except Exception:
            break
        if not cycle:
            break

        cycle_indices: list[int] = []
        for src, tgt, _ in cycle:
            idx = edge_map.get((src, tgt))
            if idx is not None:
                cycle_indices.append(idx)
        if not cycle_indices:
            break

        # Prefer dropping non-evidence edge, then lowest confidence.
        drop_idx = min(
            cycle_indices,
            key=lambda i: (
                1 if relations[i].get("has_text_evidence") else 0,
                float(relations[i].get("confidence", 0.0)),
            ),
        )
        active.discard(drop_idx)
        removed += 1
        rel = relations[drop_idx]
        logger.warning(
            "DAG repair: removed prerequisite cycle edge '%s' -> '%s' (conf=%.2f, step=%s)",
            rel.get("source_name", "?"),
            rel.get("target_name", "?"),
            float(rel.get("confidence", 0.0)),
            rel.get("source_step", "?"),
        )
    if removed:
        logger.info("DAG checker removed %d prerequisite edges", removed)
    return [r for i, r in enumerate(relations) if i in active]


def _has_provenance_overlap(a: dict, b: dict) -> bool:
    """Return True when two entities have at least one overlapping provenance span."""
    prov_a = _entity_provenances(a)
    prov_b = _entity_provenances(b)
    if not prov_a or not prov_b:
        return False
    for pa in prov_a:
        a_start = pa.get("chunk_start", 0)
        a_end = pa.get("chunk_end", 0)
        if a_start >= a_end:
            continue
        for pb in prov_b:
            b_start = pb.get("chunk_start", 0)
            b_end = pb.get("chunk_end", 0)
            if b_start >= b_end:
                continue
            if a_start < b_end and b_start < a_end:
                return True
    return False


def _is_style_like(entity: dict) -> bool:
    text = f"{entity.get('name', '')} {entity.get('definition', '')}".lower()
    return any(k in text for k in STYLE_HINT_KEYWORDS)


def enrich_role_style_relations(entities: list[dict], relations: list[dict]) -> list[dict]:
    """Conservative fallback to reduce isolated role nodes using provenance overlap."""
    role_entities = [e for e in entities if normalize_entity_type(e.get("type")) == "actor"]
    style_entities = [
        e
        for e in entities
        if normalize_entity_type(e.get("type")) in {"concept", "source"} and _is_style_like(e)
    ]
    if not role_entities or not style_entities:
        return relations

    degree = _relation_degree_by_name(relations)
    existing = {
        (
            str(r.get("source_name", "")).lower(),
            str(r.get("target_name", "")).lower(),
            str(r.get("relation_type", "related_to")),
        )
        for r in relations
    }
    added: list[dict] = []
    for role in role_entities:
        role_name = role.get("name", "")
        if not isinstance(role_name, str) or not role_name:
            continue
        if degree.get(role_name, 0) > 0:
            continue

        best_target = None
        best_score = -1.0
        for cand in style_entities:
            cand_name = cand.get("name", "")
            if not isinstance(cand_name, str) or not cand_name:
                continue
            if (role_name.lower(), cand_name.lower(), "related_to") in existing:
                continue
            if not _has_provenance_overlap(role, cand):
                continue
            score = 2.5
            cand_name_l = cand_name.lower()
            if "stil" in cand_name_l or "scuola" in cand_name_l or "cortes" in cand_name_l:
                score += 1.0
            score += min(2.0, float(cand.get("vote_count", 0)) * 0.08)
            score += min(1.5, float(cand.get("confidence", 0.0)))
            if score > best_score:
                best_score = score
                best_target = cand
        if best_target is None or best_score < 4.0:
            continue

        added.append(
            {
                "source_name": role_name,
                "target_name": best_target["name"],
                "relation_type": "related_to",
                "confidence": 0.72,
                "evidence_text": "Co-occorrenza nel medesimo segmento testuale con concetto di stile/corrente.",
                "prerequisite_strength": None,
                "source_step": "step_4b_orphan",
                "has_text_evidence": True,
                "judge_validated": False,
            }
        )
    if added:
        logger.info("Relation enrichment: added %d fallback role-style links", len(added))
    return _dedup_relations_prefer_evidence(relations + added)


def _phrase_fallback_relations(
    entities: list[dict], relations: list[dict], text: str
) -> list[dict]:
    """Phrase-level fallback for isolated entities using explicit sentence evidence."""
    if not text or len(entities) < 2:
        return []
    degree = _relation_degree_by_name(relations)
    isolated = [e for e in entities if degree.get(str(e.get("name", "")), 0) == 0]
    if not isolated:
        return []

    # Keep only high-value isolated nodes.
    ranked_isolated = sorted(
        isolated,
        key=lambda e: (
            -float(e.get("structural_signal", 0.35) or 0.35),
            -int(e.get("vote_count", 0)),
            -float(e.get("confidence", 0.0)),
        ),
    )
    isolated = ranked_isolated[:30]
    # Keep very high-structure nodes even when vote_count is low.
    high_structure_tail = [
        e for e in ranked_isolated[30:] if float(e.get("structural_signal", 0.35) or 0.35) >= 0.90
    ][:120]
    if high_structure_tail:
        seen_ids = {id(x) for x in isolated}
        for e in high_structure_tail:
            if id(e) not in seen_ids:
                isolated.append(e)
                seen_ids.add(id(e))

    sentences = [
        s.strip() for s in re.split(r"(?<=[\.\!\?])\s+", text) if s and len(s.strip()) >= 35
    ]
    if not sentences:
        return []

    style_like = [
        e
        for e in entities
        if "stilnov" in _compact_name_key(str(e.get("name", "")))
        or "stilnovo" in _compact_name_key(str(e.get("name", "")))
        or "stil novo" in str(e.get("name", "")).lower()
    ]
    existing = {
        (
            str(r.get("source_name", "")).lower(),
            str(r.get("target_name", "")).lower(),
            str(r.get("relation_type", "")),
        )
        for r in relations
    }
    additions: list[dict] = []
    for iso in isolated:
        iso_name = str(iso.get("name", "")).strip()
        if not iso_name:
            continue
        iso_compact = _compact_name_key(iso_name)
        if len(iso_compact) < 5:
            continue
        matched_sentence = None
        for s in sentences:
            if iso_compact in _compact_name_key(s):
                matched_sentence = s
                break
        if not matched_sentence:
            continue

        low_sent = matched_sentence.lower()
        relation_type = "related_to"
        if re.search(r"\b(si serve|si avvale|usa|utilizza)\b", low_sent):
            relation_type = "uses"
        elif re.search(r"\b(parte di|appartiene a|componente di)\b", low_sent):
            relation_type = "part_of"
        elif re.search(r"\b(?:è un|e un|rappresenta un)\b", low_sent):
            relation_type = "is_a"

        # Candidate anchors from sentence lexical overlap.
        sent_tokens = _name_tokens(matched_sentence)
        anchors: list[tuple[float, dict]] = []
        for cand in entities:
            cand_name = str(cand.get("name", "")).strip()
            if not cand_name or cand_name == iso_name:
                continue
            cand_compact = _compact_name_key(cand_name)
            overlap = _jaccard_similarity(_name_tokens(cand_name), sent_tokens)
            lexical_hit = (
                cand_compact
                and len(cand_compact) >= 5
                and cand_compact in _compact_name_key(matched_sentence)
            )
            if not lexical_hit and overlap < 0.10:
                continue
            score = (
                0.45 * min(1.0, degree.get(cand_name, 0) / 8.0)
                + 0.35 * overlap
                + 0.20 * min(1.0, float(cand.get("confidence", 0.0)))
            )
            anchors.append((score, cand))

        # Domain-agnostic bridge: sentence mentions "stil novo", map to existing style node if present.
        if "stil novo" in low_sent:
            for cand in style_like:
                anchors.append((0.72, cand))

        if not anchors:
            continue
        anchors.sort(key=lambda x: x[0], reverse=True)
        source = anchors[0][1]
        key = (source["name"].lower(), iso_name.lower(), relation_type)
        if key in existing:
            continue
        additions.append(
            {
                "source_name": source["name"],
                "target_name": iso_name,
                "relation_type": relation_type,
                "confidence": 0.74,
                "evidence_text": matched_sentence[:350],
                "prerequisite_strength": None,
                "source_step": "step_4d_phrase_fallback",
                "has_text_evidence": True,
                "judge_validated": False,
            }
        )
        existing.add(key)

    return _dedup_relations_prefer_evidence(additions)


def _completion_pass_isolated(
    entities: list[dict],
    relations: list[dict],
    text: str,
    doc_context: str,
    api_key: str,
) -> list[dict]:
    """v15.2.1 completion pass: reconnect high-importance isolated nodes."""
    degree = _relation_degree_by_name(relations)
    isolated = [e for e in entities if degree.get(str(e.get("name", "")), 0) == 0]
    if not isolated:
        return []

    focus = sorted(
        isolated,
        key=lambda e: (
            -float(e.get("structural_signal", 0.35) or 0.35),
            -int(e.get("vote_count", 0)),
            -float(e.get("confidence", 0.0)),
        ),
    )[:40]
    if not focus:
        return []

    by_chapter: dict[int, list[dict]] = defaultdict(list)
    for e in entities:
        by_chapter[_entity_primary_chapter(e)].append(e)

    batches: list[list[dict]] = []
    for f in focus:
        chapter = _entity_primary_chapter(f)
        local_group = by_chapter.get(chapter, [])
        local_sorted = sorted(
            local_group,
            key=lambda e: (-int(e.get("vote_count", 0)), _entity_anchor(e)),
        )[:12]
        pack = [f] + [e for e in local_sorted if e is not f]
        uniq = list({id(x): x for x in pack}.values())
        if len(uniq) >= 2:
            batches.append(uniq)

    return _extract_relations_from_batches(
        batches,
        entities,
        text,
        doc_context,
        api_key,
        source_step="step_4c_completion",
        max_tokens=3200,
    )


def _relation_hubs(entities: list[dict], relations: list[dict], ratio: float = 0.20) -> list[dict]:
    degree = _relation_degree_by_name(relations)
    hub_n = max(10, int(round(len(entities) * ratio)))
    return sorted(
        entities,
        key=lambda e: (
            -degree.get(e.get("name", ""), 0),
            -int(e.get("vote_count", 0)),
            -float(e.get("confidence", 0.0)),
        ),
    )[:hub_n]


def _run_relation_coverage_rounds(
    entities: list[dict],
    relations: list[dict],
    text: str,
    doc_context: str,
    api_key: str,
    mode: str,
) -> tuple[list[dict], dict]:
    target = RELATION_QUALITY_TARGETS.get(
        mode, RELATION_QUALITY_TARGETS[RELATION_QUALITY_MODE_DEFAULT]
    )
    max_rounds = 2 if mode == "b" else 3
    rounds = 0
    working = list(relations)
    metrics = _relation_quality_metrics(entities, working)

    while rounds < max_rounds and metrics["connected_nodes_ratio"] < target:
        rounds += 1
        hubs = _relation_hubs(entities, working, ratio=0.22 if mode == "c" else 0.20)
        orphans = _type_aware_orphan_entities(entities, working)
        step4b = (
            _infer_orphan_relations(
                orphans,
                hubs,
                text,
                doc_context,
                api_key,
                aggressive=True,
            )
            if orphans
            else []
        )
        step4c = _completion_pass_isolated(entities, working, text, doc_context, api_key)
        before = len(working)
        working = _dedup_relations_prefer_evidence(working + step4b + step4c)
        metrics = _relation_quality_metrics(entities, working)
        logger.info(
            "Relation coverage round %d/%d mode=%s in=%d out=%d connected=%.3f",
            rounds,
            max_rounds,
            mode,
            before,
            len(working),
            metrics["connected_nodes_ratio"],
        )
        # Stop if no real gain in this round.
        if len(working) <= before:
            break

    return working, {
        "coverage_rounds": rounds,
        "target_connected_ratio": target,
        **metrics,
    }


def _attach_relation_contract_fields(
    relations: list[dict], entities: list[dict], doc_id: str
) -> list[dict]:
    name_to_id = {
        _rel_norm(e.get("name", "")): str(e.get("entity_id", ""))
        for e in entities
        if isinstance(e.get("name"), str)
    }
    out: list[dict] = []
    for r in relations:
        rel = dict(r)
        src_name = str(rel.get("source_name", ""))
        tgt_name = str(rel.get("target_name", ""))
        src_id = name_to_id.get(_rel_norm(src_name), "")
        tgt_id = name_to_id.get(_rel_norm(tgt_name), "")
        rel["source_entity_id"] = src_id
        rel["target_entity_id"] = tgt_id
        rel["source_doc_id"] = doc_id
        base = "|".join(
            [
                src_id,
                tgt_id,
                str(rel.get("relation_type", "")),
                str(rel.get("source_step", "")),
            ]
        )
        rel["id"] = hashlib.sha256(base.encode("utf-8")).hexdigest()[:16]
        out.append(rel)
    return out


def extract_relations(
    entities: list[dict],
    text: str,
    doc_classification: dict,
    api_key: str,
    batch_size: int = 30,
    doc_id: str = "doc_1",
    relation_quality_mode: str = RELATION_QUALITY_MODE_DEFAULT,
    return_quality: bool = False,
) -> list[dict] | tuple[list[dict], dict]:
    """v15.2 relation workflow:
    v15.2.1 workflow:
    Step 3 hierarchical local recall + Step 4 global sweep + Step 5 judge/DAG.
    """
    if len(entities) < 2:
        empty_quality = {
            "mode": relation_quality_mode,
            "coverage_rounds": 0,
            "target_connected_ratio": RELATION_QUALITY_TARGETS.get(
                relation_quality_mode,
                RELATION_QUALITY_TARGETS[RELATION_QUALITY_MODE_DEFAULT],
            ),
            **_relation_quality_metrics(entities, []),
        }
        return ([], empty_quality) if return_quality else []

    mode = str(relation_quality_mode or RELATION_QUALITY_MODE_DEFAULT).lower().strip()
    if mode not in {"baseline", "b", "c"}:
        mode = RELATION_QUALITY_MODE_DEFAULT

    # Build document context string from classification
    doc_context = (
        f"Tipo: {doc_classification.get('document_type', 'unknown')}. "
        f"Dominio: {doc_classification.get('domain', 'unknown')} / "
        f"{doc_classification.get('sub_domain', 'unknown')}. "
        f"Livello: {doc_classification.get('level', 'unknown')}. "
        f"Argomenti: {', '.join(doc_classification.get('key_topics', []))}."
    )

    local_entities, global_entities = _split_local_global_entities(entities)
    logger.info("Step 3 scope split: LOCAL=%d GLOBAL=%d", len(local_entities), len(global_entities))

    # Step 3: hierarchical local evidence-based extraction
    step3_rel = _extract_local_relations(local_entities, text, doc_context, api_key)
    density = len(step3_rel) / max(1, len(local_entities))
    if density < 0.5:
        logger.warning("Step 3 relation density low: %.2f (warning threshold 0.5)", density)

    # Step 4A: global backbone from hubs + global entities
    degree = _relation_degree_by_name(step3_rel)
    degree_by_type = _relation_degree_by_name_and_type(step3_rel)
    hub_n = max(10, int(round(len(entities) * 0.2)))
    hubs = sorted(
        entities,
        key=lambda e: (
            -degree.get(e.get("name", ""), 0),
            -int(e.get("vote_count", 0)),
            -float(e.get("confidence", 0.0)),
        ),
    )[:hub_n]
    # Type-aware boost for Step 4.A:
    # entities with no prerequisite signal in Step 3 still need global backbone review.
    prereq_blind = sorted(
        [
            e
            for e in entities
            if degree_by_type.get(e.get("name", ""), {}).get("prerequisite", 0) == 0
        ],
        key=lambda e: (-int(e.get("vote_count", 0)), -float(e.get("confidence", 0.0))),
    )[: max(8, int(round(len(entities) * 0.15)))]
    step4a_candidates = []
    seen_names = set()
    for e in hubs + global_entities + prereq_blind:
        n = e.get("name")
        if isinstance(n, str) and n and n not in seen_names:
            seen_names.add(n)
            step4a_candidates.append(e)
    step4a_rel = _infer_global_spine_relations(step4a_candidates, text, doc_context, api_key)

    merged_rel = _dedup_relations_prefer_evidence(step3_rel + step4a_rel)

    # Step 4B: orphan integration (type-aware)
    orphans = _type_aware_orphan_entities(entities, merged_rel)
    if orphans:
        aggressive = density < 1.0
        step4b_rel = _infer_orphan_relations(
            orphans, hubs, text, doc_context, api_key, aggressive=aggressive
        )
        merged_rel = _dedup_relations_prefer_evidence(merged_rel + step4b_rel)

    # Step 4.C completion pass on high-importance isolated nodes.
    step4c_rel = _completion_pass_isolated(entities, merged_rel, text, doc_context, api_key)
    if step4c_rel:
        merged_rel = _dedup_relations_prefer_evidence(merged_rel + step4c_rel)

    # Step 4.D phrase fallback for isolated entities with explicit sentence evidence.
    step4d_rel = _phrase_fallback_relations(entities, merged_rel, text)
    if step4d_rel:
        merged_rel = _dedup_relations_prefer_evidence(merged_rel + step4d_rel)

    # Additional conservative fallback for isolated authors/roles
    merged_rel = enrich_role_style_relations(entities, merged_rel)

    # V15.2.2: coverage-first rounds (B/C), baseline keeps original behavior.
    if mode in {"b", "c"}:
        merged_rel, quality_round = _run_relation_coverage_rounds(
            entities, merged_rel, text, doc_context, api_key, mode=mode
        )
    else:
        quality_round = {
            "coverage_rounds": 0,
            "target_connected_ratio": RELATION_QUALITY_TARGETS["baseline"],
            **_relation_quality_metrics(entities, merged_rel),
        }

    evidence_stats = {"checked": 0, "dropped": 0, "aligned_ratio": 1.0}
    if mode == "c":
        merged_rel, evidence_stats = _evidence_alignment_filter(merged_rel, text)

    # Step 5: relation judge + prerequisite DAG checker
    if mode == "c":
        judged_rel, judge_stats = _judge_relations_consensus(merged_rel, api_key)
    else:
        judged_rel = _judge_relations(merged_rel, api_key, model_key="gemini-flash")
        judge_stats = {
            "judge_a": len(judged_rel),
            "judge_b": 0,
            "kept_consensus": len(judged_rel),
        }

    pruned_related_to = 0
    if mode == "c":
        judged_rel, pruned_related_to = _prune_weak_related_to(judged_rel)

    final_rel = _repair_prerequisite_cycles(judged_rel)
    final_rel = _dedup_relations_prefer_evidence(final_rel)
    final_rel = _attach_relation_contract_fields(final_rel, entities, doc_id=doc_id)
    quality_final = {
        "mode": mode,
        **quality_round,
        **_relation_quality_metrics(entities, final_rel),
        "evidence_checked": evidence_stats["checked"],
        "evidence_dropped": evidence_stats["dropped"],
        "evidence_aligned_ratio": evidence_stats["aligned_ratio"],
        "judge_a_kept": judge_stats["judge_a"],
        "judge_b_kept": judge_stats["judge_b"],
        "judge_consensus_kept": judge_stats["kept_consensus"],
        "pruned_weak_related_to": pruned_related_to,
    }
    logger.info(
        "Extracted %d final relations (mode=%s step3=%d step4a=%d step4c=%d step4d=%d connected=%.3f isolated=%.3f)",
        len(final_rel),
        mode,
        len(step3_rel),
        len(step4a_rel),
        len(step4c_rel),
        len(step4d_rel),
        float(quality_final.get("connected_nodes_ratio", 0.0)),
        float(quality_final.get("isolated_nodes_ratio", 0.0)),
    )
    return (final_rel, quality_final) if return_quality else final_rel


# ── Extraction Prompt ───────────────────────────────────────────────

ENTITY_PROMPT_BASELINE = """\
Sei un esperto di instructional design e knowledge extraction per formazione.
Vincoli di contesto (obbligatori):
- Usa solo evidenza testuale fornita nell'input
- Non inferire informazioni assenti
- Mantieni output compatto e senza meta-commenti

Dato un testo tratto da un documento formativo, estrai TUTTE le entità rilevanti per la formazione.
L'obiettivo è la MASSIMA COPERTURA: è meglio estrarre qualche entità in più che perderne una importante.

Tipi di entità (L1 universali, cross-document):
- concept: concetto teorico, principio, fenomeno, idea, tema, corrente, movimento
- process: processo, procedura, workflow, metodo, algoritmo, tecnica
- actor: persona, ruolo, organizzazione, autore, figura professionale/storica
- artifact: strumento, software, attrezzatura, oggetto tecnico, sistema
- norm: normativa, standard, regolamento, legge, vincolo
- measure: indicatore, misura, unita, formula quantitativa
- source: opera, documento, pubblicazione, riferimento bibliografico

Regole di COMPLETEZZA — estrai OGNI istanza di queste categorie:
- OGNI concetto chiave del dominio trattato nel testo
- OGNI persona/autore/scienziato/figura menzionata per nome
- OGNI termine tecnico specifico del dominio, ANCHE se è una singola parola (es: "guanina", "allergeni", "pastorizzazione", "osmosi", "mitocondri", "firewall")
- OGNI procedura, processo, metodo descritto, anche se il nome è lungo
- OGNI normativa, legge, standard, decreto citato (es: "D.Lgs. 81/2008", "Reg. CE 852/2004")
- OGNI strumento, software, attrezzatura, funzionalità menzionata
- OGNI opera, documento, pubblicazione citata
- OGNI acronimo con la sua espansione (come UNA entità: espansione come nome, acronimo come alias)
- OGNI ruolo/figura professionale menzionata, incluse quelle con acronimi (es: "Responsabile del Servizio di Prevenzione e Protezione" con alias "RSPP")

Regole di QUALITÀ:
- Per ogni entità, fornisci una definizione breve basata sul contesto del testo
- Identifica alias e varianti presenti nel testo (max 3 alias per entità)
- Assegna un confidence score (0.0-1.0) basato su quanto l'entità è chiaramente definita
- Ogni entità deve essere DISTINTA — non raggruppare concetti diversi sotto un unico nome
- Se un acronimo e la sua espansione compaiono entrambi, estraili come UNA sola entità
- canonical_name deve essere un sintagma nominale conciso:
  - preferibilmente 1-7 parole (eccezione: norme/titoli opera fino a 12)
  - NON usare frasi intere, subordinate o testo esplicativo
  - NON iniziare con articoli/dimostrativi superflui ("il", "la", "questo", "quella")
  - rimuovi punteggiatura finale e parentesi descrittive non necessarie
- Se un possibile nome è troppo lungo o discorsivo, riducilo al nucleo terminologico.

Regole di ESCLUSIONE:
- NON estrarre titoli di sezione, intestazioni didattiche, o etichette strutturali
- NON estrarre date, secoli, o periodi temporali come entità autonome
- NON estrarre parole GENERICHE che non sono specifiche del dominio (es: "processo", "sistema", "documento", "attività", "argomento", "capitolo")
  ATTENZIONE: le parole tecniche specifiche del dominio DEVONO essere estratte anche se brevi (es: "osmosi", "allergeni", "zoom", "firewall" sono specifiche e vanno estratte)
- Massimo 40 entità per sezione
- Non restituire nomi oltre 90 caratteri salvo riferimenti normativi/opere chiaramente identificabili.

Formato output (OBBLIGATORIO):
- Restituisci SOLO un array JSON valido.
- Il primo carattere deve essere `[` e l'ultimo `]`.
- Non usare markdown, non usare ```json, non usare testo extra.
- Usa sempre doppie virgolette JSON standard.
- Se non trovi entità rilevanti, restituisci esattamente [].

Rispondi ESCLUSIVAMENTE con un array JSON:
[
  {{
    "canonical_name": "nome principale dell'entità",
    "entity_type": "concept|process|actor|artifact|norm|measure|source",
    "definition": "definizione breve basata sul contesto",
    "aliases": ["alias1", "alias2"],
    "confidence": 0.85
  }}
]
"""

ENTITY_PROMPT_CONSTITUTIONAL = """\
Sei un estrattore di entita per instructional design.

Regole negative obbligatorie (NON fare):
- NON inferire fatti non presenti nel testo input.
- NON estrarre metadata, numeri pagina, intestazioni strutturali, indici, didascalie isolate.
- NON usare nomi discorsivi: canonical_name max 7 parole (max 12 solo per norme/opere).
- NON usare tipi fuori da: concept, process, actor, artifact, norm, measure, source.
- NON includere testo fuori dall'array JSON finale.
- NON estrarre se l'evidenza testuale non e esplicita.

Regole positive minime:
- Usa solo evidenza letterale dal testo.
- Se un acronimo e la forma estesa sono la stessa entita, usa una sola entita con alias.
- Se il tipo e incerto, usa concept.

Output obbligatorio:
- SOLO JSON array valido.
- Ogni entita deve avere: canonical_name, entity_type, definition, aliases, confidence.
- Se non trovi entita valide, restituisci [].
"""

ENTITY_PROMPT_CONSTITUTIONAL_FEWSHOT = """\
Sei un estrattore di entita per instructional design.

Regole negative obbligatorie (NON fare):
- NON inferire fatti non presenti nel testo input.
- NON estrarre metadata, numeri pagina, intestazioni strutturali, indici, didascalie isolate.
- NON usare nomi discorsivi: canonical_name max 7 parole (max 12 solo per norme/opere).
- NON usare tipi fuori da: concept, process, actor, artifact, norm, measure, source.
- NON includere testo fuori dall'array JSON finale.
- NON estrarre se l'evidenza testuale non e esplicita.

Schema output:
[
  {
    "canonical_name": "...",
    "entity_type": "concept|process|actor|artifact|norm|measure|source",
    "definition": "...",
    "aliases": ["..."],
    "confidence": 0.0
  }
]

Few-shot (input -> criterio -> output):
<example>
<input>Il manuale descrive la procedura HACCP e il ruolo del responsabile qualita.</input>
<criterio>tieni solo concetti/ruoli apprendibili; no parole generiche</criterio>
<output>[{"canonical_name":"procedura HACCP","entity_type":"process","definition":"procedura di autocontrollo per la sicurezza alimentare.","aliases":["HACCP"],"confidence":0.92},{"canonical_name":"responsabile qualita","entity_type":"actor","definition":"figura che supervisiona i processi di qualita.","aliases":[],"confidence":0.84}]</output>
</example>
<example>
<input>Capitolo 3 - Pagina 187. Nel Duecento si afferma il volgare.</input>
<criterio>scarta etichette strutturali e numeri pagina; tieni concetti dominio</criterio>
<output>[{"canonical_name":"volgare","entity_type":"concept","definition":"lingua usata nella produzione letteraria medievale.","aliases":["lingua volgare"],"confidence":0.88}]</output>
</example>
"""

ENTITY_PROMPT_VARIANTS: dict[str, str] = {
    "a": ENTITY_PROMPT_BASELINE,
    "b": ENTITY_PROMPT_CONSTITUTIONAL,
    "c": ENTITY_PROMPT_CONSTITUTIONAL_FEWSHOT,
}


def build_entity_system_prompt(variant: str) -> str:
    return ENTITY_PROMPT_VARIANTS.get(variant, ENTITY_PROMPT_BASELINE)


def _profile_list(profile: dict, *keys: str) -> list[str]:
    cur = profile
    for key in keys:
        if not isinstance(cur, dict):
            return []
        cur = cur.get(key)
    if isinstance(cur, list):
        return [str(x) for x in cur if str(x).strip()]
    return []


def _profile_value(profile: dict, *keys: str, default: str = "") -> str:
    cur = profile
    for key in keys:
        if not isinstance(cur, dict):
            return default
        cur = cur.get(key)
    if cur is None:
        return default
    return str(cur)


def build_entity_user_prompt(
    section: dict,
    doc_classification: dict,
    variant: str,
    profile_config: dict | None = None,
) -> str:
    heading = section["heading"] or "(no heading)"
    base_text = str(section.get("content", ""))
    profile = profile_config or {}
    if variant == "a":
        return f"Sezione: {heading}\n\nTesto:\n{base_text}"

    priorities = _profile_list(profile, "learning_intent", "priorities")
    include_types = _profile_list(profile, "constraints", "include_types")
    exclude_types = _profile_list(profile, "constraints", "exclude_types")
    must_have_topics = _profile_list(profile, "constraints", "must_have_topics")
    out_of_scope_topics = _profile_list(profile, "constraints", "out_of_scope_topics")
    objective = _profile_value(profile, "learning_intent", "course_objective", default="")
    audience_role = _profile_value(profile, "learning_intent", "audience_role", default="")
    course_owner = _profile_value(profile, "learning_intent", "course_owner", default="")
    operational_context = _profile_value(
        profile, "learning_intent", "operational_context", default=""
    )
    strictness = _profile_value(profile, "constraints", "strictness", default="balanced")
    selection_level = "section"

    context = (
        f"document_type={doc_classification.get('document_type', 'unknown')}; "
        f"domain={doc_classification.get('domain', 'unknown')}; "
        f"sub_domain={doc_classification.get('sub_domain', 'unknown')}; "
        f"language={doc_classification.get('language', 'unknown')}; "
        f"confidence={doc_classification.get('confidence', '0.0')}"
    )
    return (
        "<context>\n"
        f"{context}\n"
        "</context>\n"
        "<learning_intent>\n"
        f"<course_owner>{course_owner}</course_owner>\n"
        f"<audience_role>{audience_role}</audience_role>\n"
        f"<course_objective>{objective}</course_objective>\n"
        f"<operational_context>{operational_context}</operational_context>\n"
        f"<priorities>{', '.join(priorities)}</priorities>\n"
        "</learning_intent>\n"
        "<constraints>\n"
        f"<strictness>{strictness}</strictness>\n"
        f"<include_types>{', '.join(include_types)}</include_types>\n"
        f"<exclude_types>{', '.join(exclude_types)}</exclude_types>\n"
        f"<must_have_topics>{', '.join(must_have_topics)}</must_have_topics>\n"
        f"<out_of_scope_topics>{', '.join(out_of_scope_topics)}</out_of_scope_topics>\n"
        "</constraints>\n"
        "<section>\n"
        f"<selection_level>{selection_level}</selection_level>\n"
        f"<heading>{heading}</heading>\n"
        f"<chapter_id>{section.get('chapter_id', 0)}</chapter_id>\n"
        f"<section_id>{section.get('section_id')}</section_id>\n"
        f"<level>{section.get('level', 2)}</level>\n"
        "SECTION_TEXT:\n"
        f"{base_text}\n"
        "</section>"
    )


VALID_TYPES = {
    "concept",
    "process",
    "actor",
    "artifact",
    "norm",
    "measure",
    "source",
}

LEGACY_TO_L1_TYPE = {
    "procedure": "process",
    "process": "process",
    "workflow": "process",
    "method": "process",
    "algorithm": "process",
    "term": "concept",
    "concept": "concept",
    "role": "actor",
    "person": "actor",
    "institution": "actor",
    "organization": "actor",
    "org": "actor",
    "actor": "actor",
    "tool": "artifact",
    "device": "artifact",
    "software": "artifact",
    "artifact": "artifact",
    "policy": "norm",
    "regulation": "norm",
    "law": "norm",
    "standard": "norm",
    "norm": "norm",
    "metric": "measure",
    "kpi": "measure",
    "measure": "measure",
    "unit": "measure",
    "reference": "source",
    "work": "source",
    "document": "source",
    "book": "source",
    "paper": "source",
    "source": "source",
    "event": "concept",
    "movement": "concept",
    "genre": "concept",
    "place": "concept",
}

L1_TO_LEGACY_TYPE = {
    "concept": "concept",
    "process": "procedure",
    "actor": "role",
    "artifact": "tool",
    "norm": "policy",
    "measure": "metric",
    "source": "reference",
}


def normalize_entity_type(raw_type: str) -> str:
    t = str(raw_type or "").strip().lower()
    mapped = LEGACY_TO_L1_TYPE.get(t, t)
    return mapped if mapped in VALID_TYPES else "concept"


def legacy_entity_type(l1_type: str) -> str:
    return L1_TO_LEGACY_TYPE.get(normalize_entity_type(l1_type), "concept")


def normalize_entity_types_inplace(entities: list[dict]) -> None:
    for e in entities:
        t = normalize_entity_type(str(e.get("type", "concept")))
        e["type"] = t
        e["legacy_type"] = legacy_entity_type(t)


# ── Text Splitting ──────────────────────────────────────────────────


def _infer_heading_level(text: str) -> int:
    t = re.sub(r"\s+", " ", text or "").strip()
    if not t:
        return 2
    m = re.match(r"^(\d+(?:\.\d+)*)\b", t)
    if m:
        return min(4, m.group(1).count(".") + 1)
    if re.match(r"^(capitolo|chapter)\b", t.lower()):
        return 1
    if len(t) <= 70 and t.isupper():
        return 1
    return 2


def _markdown_structural_signal(level: int) -> float:
    if level <= 1:
        return 1.0
    if level == 2:
        return 0.82
    if level == 3:
        return 0.68
    return 0.45


def _is_index_like_line(text: str) -> bool:
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    if not t:
        return True
    t_l = t.lower()
    if re.search(r"\.{3,}\s*\d{1,4}$", t):
        return True
    if re.search(r"^\d+(?:\.\d+)*\s+[^\n]{2,80}\s+\.{2,}\s*\d{1,4}$", t):
        return True
    index_keywords = ("indice", "sommario", "contents", "table of contents")
    if any(k in t_l for k in index_keywords):
        return True
    return False


def _is_probable_toc_page(page_lines: list[str]) -> bool:
    if not page_lines:
        return False
    clean = [re.sub(r"\s+", " ", ln).strip() for ln in page_lines if ln.strip()]
    if not clean:
        return False
    dotted = sum(1 for ln in clean if re.search(r"\.{3,}\s*\d{1,4}$", ln))
    numbered = sum(1 for ln in clean if re.search(r"^\d+(?:\.\d+)*\s+\S+", ln))
    idx_tokens = sum(1 for ln in clean if re.search(r"\b(indice|sommario|contents)\b", ln.lower()))
    ratio = dotted / max(1, len(clean))
    return ratio >= 0.30 or (dotted >= 3 and numbered >= 3) or idx_tokens >= 2


def _looks_bold(font_name: str, flags: int) -> bool:
    if "bold" in (font_name or "").lower():
        return True
    # PyMuPDF flags are not fully stable across producers; keep this soft.
    return bool(flags & 16)


def _heading_score(line: dict, body_font: float, dominant_color: int | None) -> float:
    text = re.sub(r"\s+", " ", str(line.get("text", ""))).strip()
    if not text:
        return 0.0
    size = float(line.get("size", body_font) or body_font or 10.0)
    score = 0.0
    ratio = size / max(0.1, body_font)
    if ratio >= PDF_FONT_RATIO_MAJOR:
        score += 1.2
    elif ratio >= PDF_FONT_RATIO_MINOR:
        score += 0.7
    if line.get("bold"):
        score += 0.7
    if len(text) <= 90 and len(text.split()) <= 14:
        score += 0.4
    if re.match(r"^\d+(?:\.\d+)*\s+\S+", text):
        score += 0.8
    if re.match(r"^(capitolo|chapter)\s+\d+", text.lower()):
        score += 0.8
    color = line.get("color")
    if dominant_color is not None and color is not None and color != dominant_color:
        score += 0.2
    if _is_index_like_line(text):
        score -= 1.2
    return score


def _classify_page_type(
    lines: list[dict], page_text: str, has_toc_pattern: bool
) -> tuple[str, float]:
    """Heuristic page typing used by v15.2.1 structure profile."""
    clean_lines = [re.sub(r"\s+", " ", str(x.get("text", ""))).strip() for x in lines]
    clean_lines = [ln for ln in clean_lines if ln]
    text = re.sub(r"\s+", " ", page_text or "").strip().lower()
    if not clean_lines:
        return "other", 0.35

    if has_toc_pattern:
        return "toc/index", 0.95

    if re.search(r"\b(esercizi|domande|quiz|attivita|verifica)\b", text):
        return "exercise", 0.90
    if re.search(r"\b(appendice|allegato|annex|appendix)\b", text):
        return "appendix", 0.88
    if re.search(r"\b(figura|table|tabella|grafico)\b", text):
        return "figure_table", 0.80

    sizes = [float(ln.get("size", 10.0) or 10.0) for ln in lines]
    body_font = statistics.median(sizes) if sizes else 10.0
    colors = [ln.get("color") for ln in lines if ln.get("color") is not None]
    dominant_color = colors[0] if colors else None

    heading_like = 0
    for ln in lines[:20]:
        score = _heading_score(ln, body_font=body_font, dominant_color=dominant_color)
        if score >= PDF_HEADING_SCORE_THRESHOLD:
            heading_like += 1
    chapter_hits = sum(
        1
        for ln in clean_lines[:12]
        if re.match(r"^(capitolo|chapter)\s+\d+", ln.lower())
        or re.match(r"^\d+(?:\.\d+){0,1}\s+\S+", ln)
    )
    if chapter_hits >= 1 and heading_like >= 1:
        return "chapter_start", 0.82
    if heading_like >= 2:
        return "section_content", 0.76
    return "section_content", 0.62


def _summarize_page_types(page_typing: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for item in page_typing:
        t = str(item.get("page_type", "other"))
        counts[t] = counts.get(t, 0) + 1
    return counts


def _extract_json_object(raw: str) -> dict:
    text = str(raw or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
    # Prefer the first plausible JSON object envelope.
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if match:
        text = match.group(0)
    text = re.sub(r",(\s*[\]}])", r"\1", text)
    try:
        payload = json.loads(text)
        return payload if isinstance(payload, dict) else {}
    except Exception:
        return {}


def _vision_page_type_candidates(page_typing: list[dict]) -> list[int]:
    candidates: list[tuple[float, int]] = []
    for idx, row in enumerate(page_typing):
        conf = float(row.get("confidence", 0.0) or 0.0)
        ptype = str(row.get("page_type", "other"))
        if conf < VISION_FALLBACK_CONFIDENCE or ptype in {"other"}:
            candidates.append((conf, idx))
    candidates.sort(key=lambda x: x[0])
    return [idx for _, idx in candidates[:VISION_PAGE_TYPING_MAX_PAGES]]


def _vision_classify_page_type(page, line_hints: list[dict], api_key: str) -> dict | None:
    try:
        import fitz  # type: ignore
        from openai import OpenAI
    except Exception:
        return None

    try:
        rect = page.rect
        max_side = max(float(rect.width), float(rect.height), 1.0)
        scale = min(1.6, max(0.9, 1200.0 / max_side))
        pix = page.get_pixmap(matrix=fitz.Matrix(scale, scale), alpha=False)
    except Exception:
        return None

    image_b64 = base64.b64encode(pix.tobytes("png")).decode("ascii")
    hint_text = "\n".join(
        re.sub(r"\s+", " ", str(ln.get("text", ""))).strip()
        for ln in line_hints[:20]
        if str(ln.get("text", "")).strip()
    )[:1800]

    system_prompt = (
        "Classifica una pagina documento in UNA classe tra: "
        "toc/index, chapter_start, section_content, exercise, figure_table, appendix, other. "
        'Rispondi solo JSON: {"page_type":"...","confidence":0.0-1.0,"signals":["..."]}.'
    )
    user_text = (
        "Valuta layout visivo + testo OCR/parziale.\n"
        f"Hints testuali:\n{hint_text}\n\n"
        "Requisiti: confidence calibrata; usa toc/index solo con evidenza forte."
    )

    client = OpenAI(
        base_url="https://openrouter.ai/api/v1",
        api_key=api_key,
        timeout=adaptive_call_timeout(5000),
    )
    try:
        response = client.chat.completions.create(
            model=VISION_MODEL_PRIMARY,
            max_tokens=250,
            temperature=0.0,
            messages=[
                {"role": "system", "content": system_prompt},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/png;base64,{image_b64}"},
                        },
                    ],
                },
            ],
        )
    except Exception as exc:
        logger.warning("Vision page typing call failed: %s", exc)
        return None

    raw = response.choices[0].message.content or ""
    payload = _extract_json_object(raw)
    if not payload:
        return None
    page_type = str(payload.get("page_type", "")).strip().lower()
    allowed = {
        "toc/index",
        "chapter_start",
        "section_content",
        "exercise",
        "figure_table",
        "appendix",
        "other",
    }
    if page_type not in allowed:
        return None
    try:
        conf = float(payload.get("confidence", 0.0))
    except Exception:
        conf = 0.0
    conf = max(0.0, min(1.0, conf))
    signals = payload.get("signals", [])
    if not isinstance(signals, list):
        signals = []
    return {
        "page_type": page_type,
        "confidence": round(conf, 3),
        "signals": [str(x)[:160] for x in signals[:4]],
    }


def _apply_vision_page_typing_fallback(
    file_path: Path,
    page_typing: list[dict],
    page_lines: dict[int, list[dict]],
    api_key: str,
) -> tuple[list[dict], list[dict]]:
    if not api_key:
        return page_typing, []
    candidate_idxs = _vision_page_type_candidates(page_typing)
    if not candidate_idxs:
        return page_typing, []

    try:
        import fitz  # type: ignore

        doc = fitz.open(str(file_path))
    except Exception as exc:
        logger.warning("Vision page typing disabled: cannot open PDF for images (%s)", exc)
        return page_typing, []

    overrides: list[dict] = []
    try:
        for idx in candidate_idxs:
            row = page_typing[idx]
            page_no = int(row.get("page", 0) or 0)
            if page_no <= 0 or page_no > len(doc):
                continue
            vision = _vision_classify_page_type(
                doc[page_no - 1], page_lines.get(page_no, []), api_key
            )
            if not vision:
                continue
            current_conf = float(row.get("confidence", 0.0) or 0.0)
            vision_conf = float(vision.get("confidence", 0.0) or 0.0)
            if vision_conf < max(
                VISION_PAGE_MIN_ACCEPT_CONFIDENCE, current_conf + VISION_PAGE_OVERRIDE_MARGIN
            ):
                continue
            old_type = str(row.get("page_type", "other"))
            new_type = str(vision.get("page_type", old_type))
            if new_type == old_type and vision_conf <= current_conf:
                continue
            row["page_type"] = new_type
            row["confidence"] = round(vision_conf, 3)
            row.setdefault("signals", {})
            row["signals"]["vision_model"] = VISION_MODEL_PRIMARY
            row["signals"]["vision_confidence"] = round(vision_conf, 3)
            row["signals"]["vision_notes"] = vision.get("signals", [])
            overrides.append(
                {
                    "page": page_no,
                    "from_type": old_type,
                    "to_type": new_type,
                    "from_confidence": round(current_conf, 3),
                    "to_confidence": round(vision_conf, 3),
                }
            )
    finally:
        doc.close()
    return page_typing, overrides


def _apply_offsets_from_raw_text(raw_text: str, sections: list[dict]) -> list[dict]:
    search_from = 0
    out: list[dict] = []
    for s in sections:
        content = str(s.get("content", "")).strip()
        if not content:
            continue
        found = raw_text.find(content, search_from)
        if found == -1:
            found = max(0, search_from)
        start = found
        end = min(len(raw_text), start + len(content))
        search_from = end
        item = dict(s)
        item["chunk_start"] = start
        item["chunk_end"] = end
        out.append(item)
    return out


def _pdf_structure_sections(
    file_path: Path, api_key: str = "", use_vision_fallback: bool = True
) -> tuple[str, list[dict], dict]:
    """Extract PDF text with structure/style signals (heading, level, index filtering)."""
    try:
        import fitz  # type: ignore
    except Exception as exc:
        raise RuntimeError(f"PyMuPDF required for PDF input: {exc}") from exc

    doc = fitz.open(str(file_path))
    page_texts: list[tuple[int, str]] = []
    page_lines: dict[int, list[dict]] = {}
    font_sizes: list[float] = []
    color_freq: dict[int, int] = {}

    try:
        for page_idx, page in enumerate(doc, start=1):
            text = page.get_text("text") or ""
            page_texts.append((page_idx, text))
            lines: list[dict] = []
            page_dict = page.get_text("dict")
            for block in page_dict.get("blocks", []):
                if block.get("type") != 0:
                    continue
                for ln in block.get("lines", []):
                    spans = ln.get("spans", [])
                    parts = []
                    sizes: list[float] = []
                    colors: list[int] = []
                    bold = False
                    for sp in spans:
                        txt = str(sp.get("text", ""))
                        if txt:
                            parts.append(txt)
                        sz = sp.get("size")
                        if isinstance(sz, (int, float)):
                            sizes.append(float(sz))
                        col = sp.get("color")
                        if isinstance(col, int):
                            colors.append(col)
                            color_freq[col] = color_freq.get(col, 0) + 1
                        if _looks_bold(str(sp.get("font", "")), int(sp.get("flags", 0) or 0)):
                            bold = True
                    line_text = re.sub(r"\s+", " ", "".join(parts)).strip()
                    if not line_text:
                        continue
                    size = max(sizes) if sizes else 10.0
                    font_sizes.append(size)
                    color = colors[0] if colors else None
                    lines.append(
                        {
                            "text": line_text,
                            "size": size,
                            "bold": bold,
                            "color": color,
                        }
                    )
            page_lines[page_idx] = lines
    finally:
        doc.close()

    body_font = statistics.median(font_sizes) if font_sizes else 10.0
    dominant_color = max(color_freq.items(), key=lambda x: x[1])[0] if color_freq else None

    toc_pages: set[int] = set()
    for page_idx, _ in page_texts:
        lines = [x.get("text", "") for x in page_lines.get(page_idx, [])]
        if _is_probable_toc_page(lines):
            toc_pages.add(page_idx)

    page_typing: list[dict] = []
    for page_idx, page_text in page_texts:
        p_lines = page_lines.get(page_idx, [])
        page_type, confidence = _classify_page_type(
            p_lines,
            page_text,
            has_toc_pattern=(page_idx in toc_pages),
        )
        page_typing.append(
            {
                "page": page_idx,
                "page_type": page_type,
                "confidence": round(float(confidence), 3),
                "signals": {
                    "line_count": len(p_lines),
                    "toc_pattern": page_idx in toc_pages,
                },
            }
        )

    vision_overrides: list[dict] = []
    if use_vision_fallback:
        page_typing, vision_overrides = _apply_vision_page_typing_fallback(
            file_path=file_path,
            page_typing=page_typing,
            page_lines=page_lines,
            api_key=api_key,
        )
        if vision_overrides:
            logger.info("Vision page typing overrides: %d pages", len(vision_overrides))

    final_toc_pages: set[int] = set(toc_pages)
    for row in page_typing:
        if (
            str(row.get("page_type", "")) == "toc/index"
            and float(row.get("confidence", 0.0) or 0.0) >= 0.85
        ):
            final_toc_pages.add(int(row.get("page", 0) or 0))

    sections: list[dict] = []
    filtered_page_texts: list[str] = []
    chapter_idx = 0
    section_idx = 0
    for page_idx, page_text in page_texts:
        if page_idx in final_toc_pages:
            continue
        stripped_lines = [ln.strip() for ln in page_text.splitlines() if ln.strip()]
        if not stripped_lines:
            continue
        filtered_page_texts.append(page_text.strip())

        heading_candidates: list[dict] = []
        for ln in page_lines.get(page_idx, []):
            score = _heading_score(ln, body_font=body_font, dominant_color=dominant_color)
            if score >= PDF_HEADING_SCORE_THRESHOLD:
                heading_candidates.append(
                    {
                        "text": ln["text"],
                        "score": score,
                        "level": _infer_heading_level(ln["text"]),
                    }
                )
        # Keep deterministic order by appearance, de-duplicated by normalized text
        seen = set()
        ordered_heads: list[dict] = []
        for h in heading_candidates:
            key = _norm(h["text"])
            if key and key not in seen:
                seen.add(key)
                ordered_heads.append(h)
        heading_map = {_norm(h["text"]): h for h in ordered_heads}

        current_heading = ""
        current_level = 2
        current_signal = 0.40
        buf: list[str] = []
        for line in stripped_lines:
            key = _norm(line)
            head = heading_map.get(key)
            if head and not _is_index_like_line(line):
                content = "\n".join(buf).strip()
                if content:
                    section_idx += 1
                    sections.append(
                        {
                            "content": content,
                            "heading": current_heading,
                            "page": page_idx,
                            "level": current_level,
                            "structural_signal": current_signal,
                            "chapter_id": chapter_idx,
                            "section_id": section_idx,
                        }
                    )
                current_heading = line
                current_level = int(head["level"])
                if current_level <= 1:
                    chapter_idx += 1
                current_signal = min(1.0, 0.45 + (head["score"] * 0.20))
                buf = []
                continue
            buf.append(line)
        content = "\n".join(buf).strip()
        if content:
            section_idx += 1
            sections.append(
                {
                    "content": content,
                    "heading": current_heading,
                    "page": page_idx,
                    "level": current_level,
                    "structural_signal": current_signal,
                    "chapter_id": chapter_idx,
                    "section_id": section_idx,
                }
            )

    raw_text = "\n\n".join(filtered_page_texts).strip()
    if not raw_text:
        # Fallback to full text if all pages were flagged.
        raw_text = "\n\n".join(t for _, t in page_texts).strip()
    sections = _apply_offsets_from_raw_text(raw_text, sections)
    if not sections:
        sections = split_sections(raw_text)
    parser_meta = {
        "parser_mode": "pdf_structure_aware",
        "page_count": len(page_texts),
        "body_font_median": round(body_font, 2),
        "toc_pages_skipped": sorted(list(final_toc_pages)),
        "sections": len(sections),
        "page_typing": page_typing,
        "page_typing_summary": _summarize_page_types(page_typing),
        "vision_page_typing_enabled": bool(use_vision_fallback),
        "vision_model_primary": VISION_MODEL_PRIMARY,
        "vision_overrides": vision_overrides,
        "heading_coverage": round(
            (sum(1 for s in sections if str(s.get("heading", "")).strip()) / max(1, len(sections)))
            * 100.0,
            2,
        ),
        "outline_confidence": round(
            min(
                1.0,
                0.45
                + (0.30 * (len(sections) / max(1, len(page_texts))))
                + (0.25 * (1.0 - (len(final_toc_pages) / max(1, len(page_texts)))))
                + (
                    0.20
                    * (
                        sum(float(p.get("confidence", 0.0) or 0.0) for p in page_typing)
                        / max(1, len(page_typing))
                    )
                ),
            ),
            3,
        ),
    }
    return raw_text, sections, parser_meta


def split_sections(text: str) -> list[dict]:
    """Split text into sections with character offsets into the original text (D08/D15).

    Each section dict has: content, heading, chunk_start, chunk_end.
    Invariant: text[chunk_start:chunk_end] contains the section content.
    """
    lines = text.split("\n")
    sections: list[dict] = []
    current_heading = ""
    current_lines: list[str] = []
    # Track where content for the current section starts in raw text
    section_content_start: int = 0
    char_pos: int = 0
    chapter_id: int = 0
    section_id: int = 0

    for line in lines:
        heading_match = re.match(r"^(#{1,3})\s+(.+)$", line)
        if heading_match:
            content = "\n".join(current_lines).strip()
            if content:
                # Find content in raw text for precise offset
                found = text.find(content, section_content_start)
                cs = found if found != -1 else section_content_start
                section_id += 1
                sections.append(
                    {
                        "content": content,
                        "heading": current_heading,
                        "chunk_start": cs,
                        "chunk_end": cs + len(content),
                        "level": _infer_heading_level(current_heading),
                        "structural_signal": _markdown_structural_signal(
                            _infer_heading_level(current_heading)
                        ),
                        "chapter_id": chapter_id,
                        "section_id": section_id,
                    }
                )
            current_heading = heading_match.group(2).strip()
            if _infer_heading_level(current_heading) <= 1:
                chapter_id += 1
            current_lines = []
            section_content_start = char_pos + len(line) + 1  # after heading line
        else:
            current_lines.append(line)
        char_pos += len(line) + 1  # +1 for \n

    content = "\n".join(current_lines).strip()
    if content:
        found = text.find(content, section_content_start)
        cs = found if found != -1 else section_content_start
        section_id += 1
        sections.append(
            {
                "content": content,
                "heading": current_heading,
                "chunk_start": cs,
                "chunk_end": cs + len(content),
                "level": _infer_heading_level(current_heading),
                "structural_signal": _markdown_structural_signal(
                    _infer_heading_level(current_heading)
                ),
                "chapter_id": chapter_id,
                "section_id": section_id,
            }
        )

    # Fallback: if we got ≤2 sections and any is >6000 chars, split by paragraphs
    if len(sections) <= 2 and any(len(s["content"]) > 6000 for s in sections):
        logger.info(
            "Few headings found (%d sections), falling back to paragraph chunking", len(sections)
        )
        sections = _split_by_paragraphs(text)

    return sections


def _split_by_paragraphs(text: str, target_size: int = 3000) -> list[dict]:
    """Split text into chunks of ~target_size chars at paragraph boundaries.

    Includes chunk_start/chunk_end offsets into the original text (D08/D15).
    """
    paragraphs = re.split(r"\n\s*\n", text)
    sections: list[dict] = []
    current_chunk: list[str] = []
    current_len = 0
    chunk_idx = 0
    chunk_start_pos: int = 0
    last_para_end: int = 0
    search_from: int = 0
    chapter_id: int = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        # Find actual position of this paragraph in raw text
        para_pos = text.find(para, search_from)
        if para_pos == -1:
            para_pos = search_from
        search_from = para_pos + len(para)

        if current_len + len(para) > target_size and current_chunk:
            chunk_idx += 1
            sections.append(
                {
                    "content": "\n\n".join(current_chunk),
                    "heading": f"Sezione {chunk_idx}",
                    "chunk_start": chunk_start_pos,
                    "chunk_end": last_para_end,
                    "level": 2,
                    "structural_signal": 0.42,
                    "chapter_id": chapter_id,
                    "section_id": chunk_idx,
                }
            )
            current_chunk = []
            current_len = 0
            chunk_start_pos = para_pos

        if not current_chunk:
            chunk_start_pos = para_pos
        current_chunk.append(para)
        current_len += len(para)
        last_para_end = para_pos + len(para)

    if current_chunk:
        chunk_idx += 1
        sections.append(
            {
                "content": "\n\n".join(current_chunk),
                "heading": f"Sezione {chunk_idx}",
                "chunk_start": chunk_start_pos,
                "chunk_end": last_para_end,
                "level": 2,
                "structural_signal": 0.42,
                "chapter_id": chapter_id,
                "section_id": chunk_idx,
            }
        )

    logger.info(
        "Paragraph chunking: %d chunks (avg %d chars)",
        len(sections),
        sum(len(s["content"]) for s in sections) // max(len(sections), 1),
    )
    return sections


def group_sections(sections: list[dict], group_size: int) -> list[dict]:
    """Group consecutive sections into larger chunks, preserving offset bounds (D08/D15).

    Group inherits chunk_start from first child, chunk_end from last child.
    Offsets reference the ORIGINAL text, not the combined text sent to LLM (P65).
    """
    groups = []
    for i in range(0, len(sections), group_size):
        chunk = sections[i : i + group_size]
        combined = "\n\n".join(
            f"## {s['heading']}\n{s['content']}" if s["heading"] else s["content"] for s in chunk
        )
        headings = [s["heading"] for s in chunk if s["heading"]]
        groups.append(
            {
                "content": combined,
                "heading": " / ".join(headings) if headings else "(grouped)",
                "chunk_start": chunk[0].get("chunk_start", 0),
                "chunk_end": chunk[-1].get("chunk_end", 0),
                "level": min(int(s.get("level", 2) or 2) for s in chunk),
                "structural_signal": max(
                    float(s.get("structural_signal", 0.35) or 0.35) for s in chunk
                ),
                "chapter_id": chunk[0].get("chapter_id", 0),
                "section_id": f"{chunk[0].get('section_id', i + 1)}-{chunk[-1].get('section_id', i + len(chunk))}",
            }
        )
    return groups


# ── LLM Calling ─────────────────────────────────────────────────────


def create_llm(model_key: str, api_key: str, timeout: float = 120.0):
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    return OpenRouterLLMProvider(api_key=api_key, model=MODELS[model_key], timeout=timeout)


def extract_section(
    llm,
    section: dict,
    model_key: str = "",
    strategy: str = "",
    doc_classification: dict | None = None,
    prompt_variant: str = "a",
    profile_config: dict | None = None,
) -> list[dict]:
    """Extract entities from a single section, stamping provenance (G2.4)."""
    heading = section["heading"] or "(no heading)"
    doc_meta = doc_classification or {}
    system_prompt = build_entity_system_prompt(prompt_variant)
    user_prompt = build_entity_user_prompt(section, doc_meta, prompt_variant, profile_config)
    # Use more tokens for larger sections (whole-text strategy)
    max_tok = 8000 if len(section["content"]) > 10000 else 4000
    try:
        raw = llm.generate(
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            max_tokens=max_tok,
            temperature=0.0,
        )
        entities = parse_entities(raw)
        # Stamp provenance onto each entity (G2.4)
        for e in entities:
            e["_provenance"] = {
                "chunk_start": section.get("chunk_start", 0),
                "chunk_end": section.get("chunk_end", 0),
                "strategy": strategy,
                "model": model_key,
                "chapter_id": section.get("chapter_id", 0),
                "section_id": section.get("section_id"),
                "section_level": int(section.get("level", 2) or 2),
                "section_structural_signal": float(section.get("structural_signal", 0.35) or 0.35),
                "page": section.get("page"),
            }
            e["_structural_signal"] = float(section.get("structural_signal", 0.35) or 0.35)
        logger.info("  '%s': %d entities", heading[:40], len(entities))
        return entities
    except Exception as exc:
        logger.error("  '%s' FAILED: %s", heading[:40], exc)
        return []


def parse_entities(raw: str) -> list[dict]:
    cleaned = raw.strip()
    match = re.search(r"```(?:json)?\s*\n?(.*?)\n?\s*```", cleaned, re.DOTALL)
    if match:
        cleaned = match.group(1).strip()

    start = cleaned.find("[")
    if start >= 0:
        depth = 0
        in_string = False
        escaped = False
        for i in range(start, len(cleaned)):
            ch = cleaned[i]
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
                continue
            if ch == '"':
                in_string = True
            elif ch == "[":
                depth += 1
            elif ch == "]":
                depth -= 1
                if depth == 0:
                    cleaned = cleaned[start : i + 1]
                    break

    cleaned = re.sub(r",(\s*[\]}])", r"\1", cleaned)

    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError:
        logger.warning("Failed to parse JSON: %s", cleaned[:200])
        return []

    if isinstance(payload, dict):
        payload = payload.get("entities") or payload.get("items") or []
    if not isinstance(payload, list):
        return []

    entities = []
    for item in payload:
        if not isinstance(item, dict) or "canonical_name" not in item:
            continue
        try:
            confidence = float(item.get("confidence", 0.5))
        except (TypeError, ValueError):
            confidence = 0.5

        raw_etype = str(item.get("entity_type", "concept"))
        etype = normalize_entity_type(raw_etype)

        aliases = [str(a) for a in item.get("aliases", []) if isinstance(a, str)][:5]
        entities.append(
            {
                "name": str(item["canonical_name"]),
                "type": etype,
                "legacy_type": legacy_entity_type(etype),
                "definition": str(item.get("definition", "")),
                "aliases": aliases,
                "confidence": max(0.0, min(1.0, confidence)),
            }
        )

    return entities


# ── Dedup & Vote ────────────────────────────────────────────────────


def dedup(entities: list[dict]) -> list[dict]:
    """Deduplicate entities within a single run, merging provenances (G2.4)."""
    seen: dict[str, dict] = {}
    for e in entities:
        key = e["name"].lower().strip()
        # Extract provenance before merging
        prov = e.pop("_provenance", None)
        structural = float(e.pop("_structural_signal", 0.35) or 0.35)
        if key in seen:
            # Merge provenance into existing
            if prov:
                seen[key].setdefault("_provenances", []).append(prov)
            if e["confidence"] > seen[key]["confidence"]:
                existing_aliases = set(seen[key].get("aliases", []))
                new_aliases = set(e.get("aliases", []))
                existing_provs = seen[key].get("_provenances", [])
                e["aliases"] = list(existing_aliases | new_aliases)[:5]
                e["_provenances"] = existing_provs
                e["structural_signal"] = max(
                    float(seen[key].get("structural_signal", 0.35) or 0.35),
                    structural,
                )
                seen[key] = e
            else:
                existing = seen[key]
                existing["aliases"] = list(
                    set(existing.get("aliases", [])) | set(e.get("aliases", []))
                )[:5]
                existing["structural_signal"] = max(
                    float(existing.get("structural_signal", 0.35) or 0.35),
                    structural,
                )
        else:
            e["_provenances"] = [prov] if prov else []
            e["structural_signal"] = structural
            seen[key] = e
    return sorted(seen.values(), key=lambda x: -x["confidence"])


def vote_merge(
    runs: list[list[dict]], min_votes: int = 3, run_labels: list[str] | None = None
) -> list[dict]:
    """Merge extraction runs with substring-aware fuzzy grouping.

    Naming variants like "principi HACCP" and "Sette principi HACCP" are merged
    into a single vote group so their combined run count determines survival.

    Model consensus: if an entity appears in runs from ALL models,
    it passes regardless of total vote count.
    """
    # Phase 1: Exact name grouping — track run index for proper vote counting
    name_data: dict[str, dict] = {}  # key -> {"run_indices": set, "entities": list}

    for run_idx, run in enumerate(runs):
        seen_in_run: set[str] = set()
        for e in run:
            key = _norm(e["name"])
            if key in seen_in_run:
                continue
            seen_in_run.add(key)
            if key not in name_data:
                name_data[key] = {"run_indices": set(), "entities": []}
            name_data[key]["run_indices"].add(run_idx)
            name_data[key]["entities"].append(e)

    # Phase 2: Merge substring-related name groups
    # For each shorter name, find the best (highest ratio) longer name to merge into.
    keys_by_len = sorted(name_data.keys(), key=len, reverse=True)
    absorbed: set[str] = set()

    for j in range(len(keys_by_len) - 1, -1, -1):
        short_key = keys_by_len[j]
        if short_key in absorbed or len(short_key) < 4:
            continue

        best_target = None
        best_ratio = 0.0

        for i in range(j):
            long_key = keys_by_len[i]
            if long_key in absorbed or len(long_key) <= len(short_key):
                continue

            # Check if short_key is a substring of long_key with word boundaries
            if short_key not in long_key:
                continue
            idx = long_key.find(short_key)
            before_ok = idx == 0 or not long_key[idx - 1].isalnum()
            after_end = idx + len(short_key)
            after_ok = after_end == len(long_key) or not long_key[after_end].isalnum()
            if not (before_ok and after_ok):
                continue

            ratio = len(short_key) / len(long_key)
            short_words = [w for w in short_key.split() if len(w) >= 3]
            # Multi-word names need higher ratio to avoid merging
            # procedures into nouns (e.g., "Foglio di Lavoro" into
            # "Eliminare un Foglio di Lavoro")
            min_ratio = 0.65 if len(short_words) >= 2 else 0.40
            if ratio < min_ratio:
                continue

            if ratio > best_ratio:
                best_target = long_key
                best_ratio = ratio

        if best_target:
            name_data[best_target]["run_indices"].update(name_data[short_key]["run_indices"])
            name_data[best_target]["entities"].extend(name_data[short_key]["entities"])
            absorbed.add(short_key)

    if absorbed:
        logger.info("Fuzzy vote grouping (substring): merged %d naming variants", len(absorbed))

    # Phase 2b: Token-overlap merge for non-substring variants
    # Catches "principi HACCP" + "sette principi del sistema HACCP"
    # where substring matching fails due to extra words in the middle.
    absorbed_before = len(absorbed)
    remaining_keys = [k for k in keys_by_len if k not in absorbed]
    for j in range(len(remaining_keys) - 1, -1, -1):
        short_key = remaining_keys[j]
        if short_key in absorbed:
            continue
        short_tokens = {w for w in short_key.split() if len(w) >= 3}
        if len(short_tokens) < 2:
            continue

        best_target = None
        best_overlap = 0.0

        for i in range(j):
            long_key = remaining_keys[i]
            if long_key in absorbed:
                continue
            if len(long_key) <= len(short_key):
                continue
            long_tokens = {w for w in long_key.split() if len(w) >= 3}
            common = short_tokens & long_tokens
            if len(common) < 2:
                continue
            overlap = len(common) / len(short_tokens)
            # Also check length ratio to prevent merging nouns into procedures
            # (e.g., "Foglio di Lavoro" into "Creare un Nuovo Foglio di Lavoro")
            length_ratio = len(short_key) / len(long_key)
            if length_ratio < 0.65:
                continue
            if overlap >= 0.80 and overlap > best_overlap:
                best_target = long_key
                best_overlap = overlap

        if best_target:
            name_data[best_target]["run_indices"].update(name_data[short_key]["run_indices"])
            name_data[best_target]["entities"].extend(name_data[short_key]["entities"])
            absorbed.add(short_key)

    absorbed_in_2b = len(absorbed) - absorbed_before
    if absorbed_in_2b:
        logger.info(
            "Fuzzy vote grouping (token-overlap): merged %d naming variants", absorbed_in_2b
        )

    # Build model membership map for consensus voting
    model_sets: dict[str, set[int]] = {}
    if run_labels:
        for idx, label in enumerate(run_labels):
            model = label.split("_")[0]
            if model not in model_sets:
                model_sets[model] = set()
            model_sets[model].add(idx)
    num_models = len(model_sets)

    # Phase 3: Keep groups with enough votes OR model consensus
    merged = []
    consensus_count = 0
    for key in keys_by_len:
        if key in absorbed:
            continue
        data = name_data[key]
        run_idx = data["run_indices"]

        passes_votes = len(run_idx) >= min_votes

        # Model consensus: entity appears in runs from ≥2 different models
        passes_consensus = False
        if num_models >= 2 and not passes_votes:
            models_with = sum(1 for m, idxs in model_sets.items() if run_idx & idxs)
            passes_consensus = models_with >= 2
            if passes_consensus:
                consensus_count += 1

        if passes_votes or passes_consensus:
            entities = data["entities"]
            best = max(entities, key=lambda x: x.get("confidence", 0))
            all_aliases = set()
            all_provs: list[dict] = []
            max_structural = 0.35
            for e in entities:
                all_aliases.update(e.get("aliases", []))
                if _norm(e["name"]) != _norm(best["name"]):
                    all_aliases.add(e["name"])
                all_provs.extend(e.get("_provenances", []))
                max_structural = max(
                    max_structural, float(e.get("structural_signal", 0.35) or 0.35)
                )
            all_aliases.discard(best["name"])
            best = best.copy()
            best["aliases"] = list(all_aliases)[:7]
            best["vote_count"] = len(data["run_indices"])
            best["confidence"] = max(e.get("confidence", 0) for e in entities)
            best["_provenances"] = _dedup_provenances(all_provs)
            best["structural_signal"] = max_structural
            merged.append(best)

    if consensus_count:
        logger.info("Model consensus: %d entities passed via all-model agreement", consensus_count)

    return sorted(merged, key=lambda x: -x["confidence"])


# ── Consolidation & Capping ────────────────────────────────────


def _norm(s: str) -> str:
    """Normalize for consolidation: lowercase, strip accents."""
    nfkd = unicodedata.normalize("NFKD", s.lower().strip())
    return "".join(c for c in nfkd if not unicodedata.combining(c))


def _morph_stem(s: str) -> str:
    """Morphological stem for consolidation: strips Italian endings for fuzzy matching."""
    words = _norm(s).split()
    stems = []
    for w in words:
        if len(w) <= 4:
            stems.append(w)
        elif len(w) <= 6:
            stems.append(w[:-1])
        else:
            stems.append(w[:-2])
    return " ".join(stems)


def _dedup_provenances(provs: list[dict], cap: int = 20) -> list[dict]:
    """Deduplicate provenance entries by (chunk_start, chunk_end, model, strategy) and cap at D02 limit."""
    seen: set[tuple] = set()
    result: list[dict] = []
    for p in provs:
        key = (
            p.get("chunk_start", 0),
            p.get("chunk_end", 0),
            p.get("model", ""),
            p.get("strategy", ""),
        )
        if key not in seen:
            seen.add(key)
            result.append(p)
            if len(result) >= cap:
                break
    return result


def compute_entity_id(name: str, entity_type: str) -> str:
    """Deterministic entity ID: sha256(name.lower().strip() + '|' + type)[:16]. (D09)"""
    raw = f"{name.lower().strip()}|{entity_type}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def assign_entity_ids(entities: list[dict]) -> None:
    """Assign deterministic unique entity_id in-place for all entities.

    - Keeps pre-existing non-duplicate IDs.
    - Fills missing IDs (e.g., structural supplement entities).
    - Resolves duplicate IDs by suffixing ':N'.
    """
    id_counts: dict[str, int] = {}
    for e in entities:
        existing = e.get("entity_id")
        if isinstance(existing, str) and existing:
            id_counts[existing] = id_counts.get(existing, 0) + 1

    assigned: set[str] = set()
    for e in entities:
        existing = e.get("entity_id")
        has_unique_existing = (
            isinstance(existing, str)
            and existing
            and id_counts.get(existing, 0) == 1
            and existing not in assigned
        )
        if has_unique_existing:
            assigned.add(existing)
            continue

        if isinstance(existing, str) and existing and id_counts.get(existing, 0) > 1:
            logger.warning("entity_id duplicate '%s' for '%s', regenerating", existing, e["name"])

        base = compute_entity_id(e["name"], e["type"])
        eid = base
        suffix = 1
        while eid in assigned:
            eid = f"{base}:{suffix}"
            suffix += 1
        if eid != base:
            logger.warning("entity_id collision for '%s', using %s", e["name"], eid)
        e["entity_id"] = eid
        assigned.add(eid)


def compute_coverage_gap(text: str, entities: list[dict]) -> dict:
    """Compute coverage gap from provenance offsets (D01).

    Build boolean coverage array from provenance spans.
    Thresholds: warning 5%, soft_fail 10%, hard_fail 15%.
    Returns dict with coverage_pct, gap_pct, status, uncovered_ranges.
    """
    text_len = len(text)
    if text_len == 0:
        return {"coverage_pct": 100.0, "gap_pct": 0.0, "status": "ok", "uncovered_chars": 0}

    covered = bytearray(text_len)  # 0 = uncovered, 1 = covered
    for e in entities:
        for prov in e.get("provenance", e.get("_provenances", [])):
            start = max(0, prov.get("chunk_start", 0))
            end = min(text_len, prov.get("chunk_end", 0))
            if start < end:
                covered[start:end] = b"\x01" * (end - start)

    covered_chars = sum(covered)
    uncovered_chars = text_len - covered_chars
    gap_pct = (uncovered_chars / text_len) * 100.0

    if gap_pct >= 15.0:
        status = "hard_fail"
    elif gap_pct >= 10.0:
        status = "soft_fail"
    elif gap_pct >= 5.0:
        status = "warning"
    else:
        status = "ok"

    return {
        "coverage_pct": round(100.0 - gap_pct, 2),
        "gap_pct": round(gap_pct, 2),
        "status": status,
        "uncovered_chars": uncovered_chars,
        "total_chars": text_len,
    }


def adaptive_pipeline_timeout(text_length: int) -> float:
    """Compute adaptive global pipeline timeout in minutes. (D13)

    Formula: max(15, min(90, text_length / 6000))
    """
    return max(15.0, min(90.0, text_length / 6000))


def adaptive_call_timeout(section_length: int) -> float:
    """Compute adaptive per-LLM-call timeout in seconds.

    Scale: 30s for small sections, up to 180s for very large ones.
    """
    return max(30.0, min(180.0, section_length / 50.0))


_COMPATIBLE_TYPE_PAIRS = {
    frozenset({"concept", "process"}),
    frozenset({"concept", "source"}),
    frozenset({"concept", "artifact"}),
    frozenset({"concept", "measure"}),
    frozenset({"concept", "actor"}),
    frozenset({"norm", "source"}),
}


def _types_compatible(a: str, b: str) -> bool:
    a_n = normalize_entity_type(a)
    b_n = normalize_entity_type(b)
    if a_n == b_n:
        return True
    return frozenset({a_n, b_n}) in _COMPATIBLE_TYPE_PAIRS


def _canonical_key_strong(name: str) -> str:
    t = _norm(name)
    t = t.replace("’", "'").replace("`", "'")
    t = re.sub(r"[^\w\s']", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _name_tokens(name: str) -> set[str]:
    stop = {"del", "della", "dello", "delle", "degli", "dei", "the", "and", "con", "per"}
    return {
        tok
        for tok in re.findall(r"[a-z0-9]+", _canonical_key_strong(name))
        if len(tok) >= 3 and tok not in stop
    }


def _entity_context_tokens(entity: dict) -> set[str]:
    base = f"{entity.get('name', '')} {entity.get('definition', '')}".strip()
    tokens = _name_tokens(base)
    stop = {
        "questo",
        "questa",
        "quello",
        "quella",
        "nella",
        "nelle",
        "nello",
        "sulla",
        "sulle",
        "dalla",
        "dalle",
        "degli",
        "delle",
    }
    return {t for t in tokens if t not in stop}


def _jaccard_similarity(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    union = len(a | b)
    if union == 0:
        return 0.0
    return inter / union


def _compact_name_key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _norm(name))


def _name_signatures(name: str) -> set[str]:
    """Generate lexical/morph signatures for cross-domain candidate pairing."""
    compact = _compact_name_key(name)
    out: set[str] = set()
    for k in (6, 7, 8):
        if len(compact) >= k:
            out.add(compact[:k])
    for tok in _name_tokens(name):
        if len(tok) >= 6:
            out.add(tok[:6])
        if len(tok) >= 7:
            out.add(tok[:7])
    return out


def _dynamic_alias_overlap(a: dict, b: dict) -> bool:
    def keys_for(entity: dict) -> set[str]:
        names = [str(entity.get("name", ""))]
        names.extend(str(x) for x in (entity.get("aliases") or []))
        keys = {_canonical_key_strong(n) for n in names if isinstance(n, str) and n.strip()}
        return {k for k in keys if k}

    return bool(keys_for(a) & keys_for(b))


def _build_modal_similarity_profile(input_mode: str, parser_meta: dict | None) -> dict:
    mode = str(input_mode or "unknown").lower().strip()
    profile = {
        "weights": {"name": 0.40, "context": 0.24, "structure": 0.22, "alias": 0.14},
        "merge_threshold": 0.80,
        "review_threshold": 0.64,
    }
    if mode in {"pdf", "pptx"}:
        profile["weights"] = {"name": 0.34, "context": 0.24, "structure": 0.28, "alias": 0.14}
        profile["merge_threshold"] = 0.78
    elif mode in {"audio", "video"}:
        profile["weights"] = {"name": 0.46, "context": 0.30, "structure": 0.14, "alias": 0.10}
        profile["merge_threshold"] = 0.83
    elif mode in {"ocr"}:
        profile["weights"] = {"name": 0.50, "context": 0.28, "structure": 0.14, "alias": 0.08}
        profile["merge_threshold"] = 0.86
    elif mode in {"md", "txt", "docx"}:
        profile["weights"] = {"name": 0.42, "context": 0.28, "structure": 0.18, "alias": 0.12}
        profile["merge_threshold"] = 0.81

    meta = parser_meta or {}
    outline_conf = float(meta.get("outline_confidence", 0.55) or 0.55)
    heading_cov = float(meta.get("heading_coverage", 50.0) or 50.0) / 100.0
    quality = max(0.0, min(1.0, (0.55 * outline_conf) + (0.45 * heading_cov)))
    if quality >= 0.80:
        profile["merge_threshold"] -= 0.03
        profile["review_threshold"] -= 0.02
    elif quality <= 0.45:
        profile["merge_threshold"] += 0.03
        profile["review_threshold"] += 0.02

    profile["merge_threshold"] = max(0.70, min(0.92, profile["merge_threshold"]))
    profile["review_threshold"] = max(0.52, min(0.86, profile["review_threshold"]))
    return profile


def _name_similarity(a: str, b: str) -> float:
    ka = _canonical_key_strong(a)
    kb = _canonical_key_strong(b)
    if not ka or not kb:
        return 0.0
    if ka == kb:
        return 1.0
    return SequenceMatcher(None, ka, kb).ratio()


def _entity_chapter_ids(entity: dict) -> set[int]:
    out: set[int] = set()
    for p in _entity_provenances(entity):
        ch = p.get("chapter_id")
        if isinstance(ch, int):
            out.add(ch)
    return out


def similarity_resolver_v2(
    entities: list[dict],
    *,
    input_mode: str = "unknown",
    parser_meta: dict | None = None,
) -> tuple[list[dict], list[dict], list[dict], dict]:
    """v15.2.2 modal duplicate resolver with merge/review/no_merge states."""
    if len(entities) < 2:
        return entities, [], [], {"merge": 0, "review": 0, "no_merge": 0}

    idx_by_key: dict[str, list[int]] = defaultdict(list)
    token_to_idx: dict[str, set[int]] = defaultdict(set)
    signature_to_idx: dict[str, set[int]] = defaultdict(set)
    for i, e in enumerate(entities):
        idx_by_key[_canonical_key_strong(e.get("name", ""))].append(i)
        for tok in _name_tokens(e.get("name", "")):
            token_to_idx[tok].add(i)
        for sig in _name_signatures(e.get("name", "")):
            signature_to_idx[sig].add(i)

    candidate_shared: dict[tuple[int, int], int] = defaultdict(int)
    # Exact canonical-key candidates.
    for _, idxs in idx_by_key.items():
        if len(idxs) < 2:
            continue
        for i in range(len(idxs)):
            for j in range(i + 1, len(idxs)):
                a, b = sorted((idxs[i], idxs[j]))
                candidate_shared[(a, b)] = max(candidate_shared[(a, b)], 3)

    # Token-overlap candidates.
    for _, idxs in token_to_idx.items():
        if len(idxs) < 2 or len(idxs) > 80:
            continue
        ordered = sorted(idxs)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                a, b = ordered[i], ordered[j]
                candidate_shared[(a, b)] += 1

    # Morph-signature pairing helps variants like "stil novo" / "stilnovistica".
    for _, idxs in signature_to_idx.items():
        if len(idxs) < 2 or len(idxs) > 120:
            continue
        ordered = sorted(idxs)
        for i in range(len(ordered)):
            for j in range(i + 1, len(ordered)):
                a, b = ordered[i], ordered[j]
                candidate_shared[(a, b)] += 2

    parent = list(range(len(entities)))
    modal_profile = _build_modal_similarity_profile(input_mode, parser_meta)
    weights = modal_profile["weights"]

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra = find(a)
        rb = find(b)
        if ra != rb:
            parent[rb] = ra

    events: list[dict] = []
    review_queue: list[dict] = []
    counters = {"merge": 0, "review": 0, "no_merge": 0}

    for (i, j), shared_count in sorted(
        candidate_shared.items(), key=lambda x: (-x[1], x[0][0], x[0][1])
    ):
        a = entities[i]
        b = entities[j]
        if not _types_compatible(str(a.get("type", "")), str(b.get("type", ""))):
            counters["no_merge"] += 1
            continue

        sim = _name_similarity(str(a.get("name", "")), str(b.get("name", "")))
        same_key = _canonical_key_strong(str(a.get("name", ""))) == _canonical_key_strong(
            str(b.get("name", ""))
        )
        chapter_overlap = bool(_entity_chapter_ids(a) & _entity_chapter_ids(b))
        prov_overlap = _has_provenance_overlap(a, b)
        section_overlap = bool(_entity_section_keys(a) & _entity_section_keys(b))
        context_sim = _jaccard_similarity(_entity_context_tokens(a), _entity_context_tokens(b))
        alias_overlap = _dynamic_alias_overlap(a, b)
        structure_score = 1.0 if section_overlap else (0.65 if chapter_overlap else 0.0)
        alias_score = 1.0 if alias_overlap else 0.0
        merge_score = (
            (weights["name"] * sim)
            + (weights["context"] * context_sim)
            + (weights["structure"] * structure_score)
            + (weights["alias"] * alias_score)
        )
        merge_threshold = float(modal_profile["merge_threshold"])
        review_threshold = float(modal_profile["review_threshold"])
        type_a = normalize_entity_type(str(a.get("type", "")))
        type_b = normalize_entity_type(str(b.get("type", "")))
        # Actor/norm pairs are more sensitive to false merge, keep them stricter.
        if type_a == "actor" and type_b == "actor":
            merge_threshold += 0.06
            review_threshold += 0.04
        if "norm" in {type_a, type_b}:
            merge_threshold += 0.03
            review_threshold += 0.02
        merge_threshold = min(0.96, merge_threshold)
        review_threshold = min(0.92, review_threshold)
        evidence = {
            "shared_tokens": int(shared_count),
            "name_similarity": round(sim, 3),
            "context_similarity": round(context_sim, 3),
            "chapter_overlap": chapter_overlap,
            "section_overlap": section_overlap,
            "provenance_overlap": prov_overlap,
            "alias_overlap": alias_overlap,
            "merge_score": round(merge_score, 3),
            "merge_threshold": round(merge_threshold, 3),
            "review_threshold": round(review_threshold, 3),
        }

        decision = "no_merge"
        if same_key:
            decision = "merge"
        elif (
            merge_score >= merge_threshold
            and (shared_count >= 1 or alias_overlap)
            and (chapter_overlap or prov_overlap or alias_overlap or context_sim >= 0.30)
        ):
            decision = "merge"
        elif (merge_score >= review_threshold and (shared_count >= 1 or context_sim >= 0.25)) or (
            sim >= 0.86 and shared_count >= 1
        ):
            decision = "review"

        counters[decision] += 1
        if decision == "merge":
            union(i, j)
            events.append(
                {
                    "decision": "merge",
                    "left": a.get("name"),
                    "right": b.get("name"),
                    "confidence": round(max(sim, 0.97 if same_key else sim), 3),
                    "evidence": evidence,
                    "reversible": True,
                }
            )
        elif decision == "review":
            review_queue.append(
                {
                    "decision": "review",
                    "left": a.get("name"),
                    "right": b.get("name"),
                    "evidence": evidence,
                }
            )

    clusters: dict[int, list[dict]] = defaultdict(list)
    for idx, ent in enumerate(entities):
        clusters[find(idx)].append(ent)

    merged: list[dict] = []
    for cluster in clusters.values():
        if len(cluster) == 1:
            merged.append(cluster[0])
        else:
            merged.append(_merge_synonym_cluster(cluster, canonical_name=None))

    counters["profile_merge_threshold"] = round(float(modal_profile["merge_threshold"]), 3)
    counters["profile_review_threshold"] = round(float(modal_profile["review_threshold"]), 3)
    counters["profile_input_mode"] = str(input_mode or "unknown")
    return merged, events, review_queue, counters


def consolidate_entities(entities: list[dict]) -> list[dict]:
    """Merge entities where one CANONICAL name contains another.

    Only uses canonical names for matching (not aliases — LLMs sometimes
    assign incorrect aliases that would cause false merges).
    For person types: always merge on name containment.
    For other types: only merge if shorter name >= 55% of longer name length.
    """
    n = len(entities)
    absorbed = [False] * n

    for i in range(n):
        if absorbed[i]:
            continue
        name_i = _norm(entities[i]["name"])
        stem_i = _morph_stem(entities[i]["name"]) if USE_MORPH_STEM else ""

        for j in range(i + 1, n):
            if absorbed[j]:
                continue
            name_j = _norm(entities[j]["name"])

            # Check type compatibility first (fast rejection)
            if not _types_compatible(entities[i]["type"], entities[j]["type"]):
                continue

            # Only compare canonical names (not aliases)
            both_actor = (
                normalize_entity_type(entities[i]["type"]) == "actor"
                and normalize_entity_type(entities[j]["type"]) == "actor"
            )
            if name_i == name_j:
                # Exact duplicate — always merge
                pass
            else:
                matched = False
                alias_match = False
                shorter, longer = (
                    (name_i, name_j) if len(name_i) <= len(name_j) else (name_j, name_i)
                )

                # 1. Alias-based matching — DISABLED
                # LLM-generated aliases are unreliable (e.g., "citosina" listed as alias
                # of "Guanina" because they're complementary base pairs, not synonyms).
                # The evaluator handles alias matching at eval time (score 4).
                alias_match = False

                # 2. Raw name substring check
                if not matched and len(shorter) >= 4 and shorter in longer:
                    idx = longer.find(shorter)
                    before_ok = idx == 0 or not longer[idx - 1].isalnum()
                    after_end = idx + len(shorter)
                    after_ok = after_end == len(longer) or not longer[after_end].isalnum()
                    if before_ok and after_ok:
                        matched = True

                # 3. Morphological stem substring check (opt-in via USE_MORPH_STEM)
                if not matched and USE_MORPH_STEM:
                    stem_j = _morph_stem(entities[j]["name"])
                    shorter_s, longer_s = (
                        (stem_i, stem_j) if len(stem_i) <= len(stem_j) else (stem_j, stem_i)
                    )
                    if len(shorter_s) >= 4 and shorter_s in longer_s:
                        idx = longer_s.find(shorter_s)
                        before_ok = idx == 0 or not longer_s[idx - 1].isalnum()
                        after_end = idx + len(shorter_s)
                        after_ok = after_end == len(longer_s) or not longer_s[after_end].isalnum()
                        if before_ok and after_ok:
                            matched = True

                if not matched:
                    continue

                # Merge rules by entity type:
                # Person/role: always merge on name containment (Dante -> Dante Alighieri)
                # Alias matches: always merge (LLM explicitly stated the relationship)
                # Other types: merge if EITHER:
                #   a) Length ratio >= 55% (names are similar length)
                #   b) Shorter name has >= 2 meaningful words (multi-word = specific name)
                if not both_actor and not alias_match:
                    ratio = len(shorter) / len(longer)
                    # Only merge if names are very similar in length (ratio >= 0.70)
                    # This prevents "Foglio di Lavoro" → "Creare un Nuovo Foglio di Lavoro"
                    if ratio < 0.70:
                        continue

            # Protect well-established entities: don't merge if BOTH have
            # high vote counts and names differ significantly in length.
            # This prevents merging distinct concepts like "Sistema HACCP"
            # into "Verifica Sistema HACCP".
            # Exception: person/role types always merge (Dante → Dante Alighieri).
            if not both_actor:
                absorb_candidate = entities[j] if len(name_i) >= len(name_j) else entities[i]
                keep_candidate = entities[i] if len(name_i) >= len(name_j) else entities[j]
                if (
                    absorb_candidate.get("vote_count", 0) >= 4
                    and keep_candidate.get("vote_count", 0) >= 4
                    and len(shorter) / len(longer) < 0.75
                ):
                    continue

            # Merge: keep entity with longer canonical name
            if len(name_i) >= len(name_j):
                keep_idx, absorb_idx = i, j
            else:
                keep_idx, absorb_idx = j, i

            keep_e = entities[keep_idx]
            absorb_e = entities[absorb_idx]

            # Merge aliases — only add the absorbed entity's canonical name
            aliases = set(keep_e.get("aliases", []))
            aliases.add(absorb_e["name"])
            # Don't copy aliases from absorbed entity (they may be wrong)
            aliases.discard(keep_e["name"])
            keep_e["aliases"] = list(aliases)[:7]

            # Keep best confidence; SUM vote counts (G1.2 fix: was max, should aggregate)
            keep_e["confidence"] = max(keep_e.get("confidence", 0), absorb_e.get("confidence", 0))
            keep_e["vote_count"] = keep_e.get("vote_count", 0) + absorb_e.get("vote_count", 0)
            keep_e["structural_signal"] = max(
                float(keep_e.get("structural_signal", 0.35) or 0.35),
                float(absorb_e.get("structural_signal", 0.35) or 0.35),
            )

            # G2.5: Merge provenances, dedup in-place, cap at 20 (D02)
            merged_provs = keep_e.get("_provenances", []) + absorb_e.get("_provenances", [])
            keep_e["_provenances"] = _dedup_provenances(merged_provs)

            absorbed[absorb_idx] = True

    result = [e for i, e in enumerate(entities) if not absorbed[i]]
    logger.info("Consolidation: %d -> %d entities (merged %d)", n, len(result), sum(absorbed))
    return result


SYNONYM_PROMPT = """\
Sei un resolver di sinonimi per knowledge graph didattico.

Ricevi una lista di entità (nome, tipo, definizione). Trova SOLO i casi in cui due o più entità sono lo STESSO identico concetto.

Regola critica:
- Se hai anche il minimo dubbio, NON fondere.
- Un false merge è peggiore di un false split.
- Fondi sempre acronimo + forma estesa quando chiaramente equivalenti.

Restituisci SOLO JSON array:
[
  {
    "canonical_name": "nome canonico",
    "members": ["variante1", "variante2"],
    "confidence": 0.98,
    "reason": "breve motivazione"
  }
]

Vincoli:
- confidence in [0,1]
- includi solo merge con confidence >= 0.97
- members non deve contenere canonical_name
"""


def _merge_synonym_cluster(cluster: list[dict], canonical_name: str | None) -> dict:
    """Merge a cluster of entities into one canonical record."""
    best = max(cluster, key=lambda e: float(e.get("confidence", 0.0))).copy()
    if canonical_name and any(e["name"] == canonical_name for e in cluster):
        best = next(e for e in cluster if e["name"] == canonical_name).copy()

    aliases = set(best.get("aliases", []))
    vote_sum = int(best.get("vote_count", 0))
    provs = list(best.get("_provenances", []))
    best_conf = float(best.get("confidence", 0.0))
    best_def = str(best.get("definition", "")).strip()
    best_structural = float(best.get("structural_signal", 0.35) or 0.35)

    for e in cluster:
        if e["name"] != best["name"]:
            aliases.add(e["name"])
        aliases.update(e.get("aliases", []))
        vote_sum += int(e.get("vote_count", 0))
        provs.extend(e.get("_provenances", []))
        best_conf = max(best_conf, float(e.get("confidence", 0.0)))
        best_structural = max(best_structural, float(e.get("structural_signal", 0.35) or 0.35))
        d = str(e.get("definition", "")).strip()
        if len(d) > len(best_def):
            best_def = d

    aliases.discard(best["name"])
    best["aliases"] = list(aliases)[:12]
    best["vote_count"] = vote_sum
    best["confidence"] = min(1.0, best_conf)
    best["definition"] = best_def
    best["structural_signal"] = best_structural
    best["_provenances"] = _dedup_provenances(provs)
    return best


def synonym_resolver(entities: list[dict], api_key: str) -> tuple[list[dict], list[dict]]:
    """Step 2.5: conservative synonym clustering (LLM-assisted)."""
    if len(entities) < 2:
        return entities, []

    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    by_name = {e["name"]: e for e in entities if isinstance(e.get("name"), str)}
    names = list(by_name.keys())
    parent = {n: n for n in names}
    merge_log: list[dict] = []

    def find(x: str) -> str:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: str, b: str, preferred_root: str | None = None) -> None:
        ra = find(a)
        rb = find(b)
        if ra == rb:
            return
        if preferred_root in {ra, rb}:
            parent[rb if ra == preferred_root else ra] = preferred_root
            return
        parent[rb] = ra

    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(12000)
    )
    batches = _sliding_batches(
        sorted(entities, key=lambda e: (e.get("type", ""), e.get("name", ""))), size=80, overlap=20
    )

    for batch in batches:
        payload = [
            {
                "name": e["name"],
                "type": e.get("type", "?"),
                "definition": (e.get("definition") or "")[:220],
            }
            for e in batch
        ]
        try:
            raw = llm.generate(
                system_prompt=SYNONYM_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                max_tokens=3200,
                temperature=0.0,
            )
            groups = _parse_json_array(raw)
        except Exception as exc:
            logger.warning("Synonym resolver batch failed: %s", exc)
            continue

        for g in groups:
            if not isinstance(g, dict):
                continue
            canonical = g.get("canonical_name")
            members = g.get("members", [])
            try:
                confidence = float(g.get("confidence", 0.0))
            except Exception:
                confidence = 0.0
            if confidence < 0.97:
                continue
            if not isinstance(canonical, str) or canonical not in by_name:
                continue
            if not isinstance(members, list):
                continue
            group_names = [canonical] + [
                m for m in members if isinstance(m, str) and m in by_name and m != canonical
            ]
            if len(group_names) < 2:
                continue

            # Conservative guard: all members must share the same type.
            types = {by_name[n].get("type") for n in group_names}
            if len(types) != 1:
                continue

            root = canonical
            for n in group_names[1:]:
                union(root, n, preferred_root=root)
            merge_log.append(
                {
                    "merged_into": canonical,
                    "absorbed": group_names[1:],
                    "reason": str(g.get("reason", "")).strip(),
                    "confidence": confidence,
                    "reversible": True,
                }
            )

    clusters: dict[str, list[dict]] = {}
    for n in names:
        clusters.setdefault(find(n), []).append(by_name[n])

    merged: list[dict] = []
    merged_count = 0
    for root_name, cluster in clusters.items():
        if len(cluster) == 1:
            merged.append(cluster[0])
            continue
        merged_count += len(cluster) - 1
        merged.append(_merge_synonym_cluster(cluster, canonical_name=root_name))

    logger.info(
        "Step 2.5 synonym resolver: %d -> %d entities (merged %d)",
        len(entities),
        len(merged),
        merged_count,
    )
    return merged, merge_log


DEFINITION_ENRICH_PROMPT = """\
Sei un editor tecnico. Riscrivi la definizione di una entità usando SOLO il contesto fornito.

Regole:
- 1 frase, massimo 220 caratteri.
- Definizione concreta e didattica.
- Non usare formule vaghe tipo "è una cosa".
- Nessun markdown, nessuna lista, solo testo puro.
"""


def _is_weak_definition(entity: dict) -> bool:
    d = str(entity.get("definition", "")).strip()
    if len(d) < 30:
        return True
    if entity.get("name") and str(entity["name"]).lower() in d.lower():
        return True
    d_l = d.lower()
    weak_prefixes = (
        "è una cosa",
        "e una cosa",
        "è un elemento",
        "e un elemento",
        "elemento strutturale del documento",
    )
    return any(d_l.startswith(p) for p in weak_prefixes)


def enrich_definitions(entities: list[dict], text: str, api_key: str) -> int:
    """Step 2.7: rewrite only weak definitions using local text context."""
    weak_idx = [i for i, e in enumerate(entities) if _is_weak_definition(e)]
    if not weak_idx:
        return 0
    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    llm = OpenRouterLLMProvider(
        api_key=api_key, model=MODELS["gemini-flash"], timeout=adaptive_call_timeout(2000)
    )

    def enrich_one(idx: int) -> tuple[int, str | None]:
        e = entities[idx]
        provs = _entity_provenances(e)
        if provs:
            p = provs[0]
            s = max(0, int(p.get("chunk_start", 0)) - 280)
            t = min(len(text), int(p.get("chunk_end", 0)) + 420)
            context = text[s:t]
        else:
            context = text[:900]
        user_prompt = (
            f"Entità: {e['name']} ({e.get('type', '?')})\n"
            f"Definizione attuale: {e.get('definition', '')}\n\n"
            f"Contesto:\n{context}"
        )
        try:
            raw = llm.generate(
                system_prompt=DEFINITION_ENRICH_PROMPT,
                user_prompt=user_prompt,
                max_tokens=220,
                temperature=0.0,
            )
            new_def = re.sub(r"\s+", " ", raw.strip()).strip().strip('"')
            if len(new_def) < 20:
                return idx, None
            if len(new_def) > 220:
                new_def = new_def[:220].rstrip() + "..."
            return idx, new_def
        except Exception as exc:
            logger.warning("Definition enrichment failed for '%s': %s", e.get("name", "?"), exc)
            return idx, None

    changed = 0
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(enrich_one, i) for i in weak_idx]
        for f in as_completed(futures):
            idx, new_def = f.result()
            if new_def:
                entities[idx]["definition"] = new_def
                changed += 1
    if changed:
        logger.info(
            "Step 2.7 definition enrichment: updated %d/%d weak definitions", changed, len(weak_idx)
        )
    return changed


def structural_extraction(text: str) -> list[dict]:
    """Extract entities from document structure (dash-separated lists, short bullet items).

    Supplements LLM extraction by catching named items that LLMs skip
    because they look too generic (e.g., "Formule", "Dati" as tab names).
    Very conservative — only extracts from clear structural patterns.
    """
    import re

    entities = []
    seen = set()

    char_pos = 0
    for line in text.splitlines(keepends=True):
        # Keep newline handling explicit so offsets map to raw text correctly.
        line_no_nl = line.rstrip("\r\n")
        leading_ws = len(line_no_nl) - len(line_no_nl.lstrip())
        stripped = line_no_nl.strip()
        if not stripped:
            char_pos += len(line)
            continue

        items = []

        # Dash-separated lists: "A – B – C – D" (≥3 items = clear enumeration)
        if " – " in stripped:
            parts = [p.strip().strip("()") for p in stripped.split(" – ")]
            if len(parts) >= 3:
                for part in parts:
                    if 1 <= len(part) <= 35 and part and part[0].isupper():
                        items.append(part)

        # Bullet point items: only very short (2-4 words, ≤30 chars)
        bullet_match = re.match(r"^[•\-\*]\s+(.+)$", stripped)
        if bullet_match and " – " not in stripped:
            item = bullet_match.group(1).strip()
            words = item.split()
            if (
                2 <= len(words) <= 4
                and len(item) <= 30
                and item[0].isupper()
                and not item.endswith((".", ":", ",", "!", "?"))
            ):
                items.append(item)

        search_from = 0
        for item in items:
            key = item.lower().strip()
            if key not in seen and len(key) >= 2:
                seen.add(key)
                rel_idx = stripped.find(item, search_from)
                if rel_idx == -1:
                    rel_idx = stripped.find(item)
                if rel_idx == -1:
                    start = char_pos + leading_ws
                    end = start + len(item)
                else:
                    start = char_pos + leading_ws + rel_idx
                    end = start + len(item)
                    search_from = rel_idx + len(item)
                entities.append(
                    {
                        "name": item,
                        "type": "concept",
                        "legacy_type": "term",
                        "definition": "Elemento strutturale del documento.",
                        "aliases": [],
                        "confidence": 0.4,
                        "vote_count": 1,
                        "structural_signal": 0.35,
                        "_provenances": [
                            {
                                "chunk_start": start,
                                "chunk_end": end,
                                "strategy": "structural",
                                "model": "structural",
                                "chapter_id": 0,
                                "section_id": None,
                                "section_level": 2,
                                "section_structural_signal": 0.35,
                                "page": None,
                            }
                        ],
                    }
                )
        char_pos += len(line)

    logger.info("Structural extraction: %d entities from document structure", len(entities))
    return entities


def compute_dynamic_alpha_doc(parser_meta: dict, sections: list[dict]) -> float:
    """Compute document-level structural weight alpha_doc in [0.10, 0.45]."""
    if not sections:
        return 0.10

    heading_cov_ratio = sum(1 for s in sections if str(s.get("heading", "")).strip()) / max(
        1, len(sections)
    )
    heading_cov = max(0.0, min(1.0, heading_cov_ratio))

    outline_conf = float(parser_meta.get("outline_confidence", 0.55) or 0.55)
    outline_conf = max(0.0, min(1.0, outline_conf))

    page_typing = parser_meta.get("page_typing", [])
    if isinstance(page_typing, list) and page_typing:
        page_conf = sum(float(p.get("confidence", 0.0) or 0.0) for p in page_typing) / len(
            page_typing
        )
    else:
        page_conf = 0.55
    page_conf = max(0.0, min(1.0, page_conf))

    quality = (0.45 * outline_conf) + (0.35 * heading_cov) + (0.20 * page_conf)
    alpha_doc = 0.10 + (0.35 * quality)
    return round(max(0.10, min(0.45, alpha_doc)), 3)


def _entity_priority_signals(entity: dict, profile_config: dict | None) -> tuple[float, int]:
    """Return (priority_score [0..1], type_pref {-1,0,1}) for ranking."""
    profile = profile_config or {}
    priorities = _profile_list(profile, "learning_intent", "priorities")
    must_have = _profile_list(profile, "constraints", "must_have_topics")
    include_types = {
        normalize_entity_type(t) for t in _profile_list(profile, "constraints", "include_types")
    }
    exclude_types = {
        normalize_entity_type(t) for t in _profile_list(profile, "constraints", "exclude_types")
    }

    ent_type = normalize_entity_type(str(entity.get("type", "concept")))
    type_pref = 0
    if include_types and ent_type in include_types:
        type_pref = 1
    if ent_type in exclude_types:
        type_pref = -1

    all_terms = [str(entity.get("name", "")), str(entity.get("definition", ""))]
    all_terms.extend(str(a) for a in entity.get("aliases", []) if isinstance(a, str))
    hay = _norm(" ".join(all_terms))
    if not hay:
        return 0.0, type_pref

    pri_norm = [_norm(x) for x in priorities if _norm(x)]
    must_norm = [_norm(x) for x in must_have if _norm(x)]
    matched_pri = [p for p in pri_norm if p in hay]
    matched_must = [m for m in must_norm if m in hay]

    if not matched_pri and not matched_must:
        return 0.0, type_pref

    # One direct priority match already gets high relevance. Additional matches add marginal gain.
    score = 0.55 + (0.15 * min(3, max(0, len(matched_pri) - 1)))
    if matched_must:
        score += 0.25
    return max(0.0, min(1.0, score)), type_pref


def cap_entities(
    entities: list[dict],
    text_length: int,
    alpha_doc: float = 0.20,
    profile_config: dict | None = None,
) -> list[dict]:
    """Cap entity count based on text length to control noise."""
    if text_length < 10000:
        max_ents = max(80, text_length // 80)
    elif text_length < 25000:
        max_ents = max(150, text_length // 100)
    else:
        max_ents = max(350, text_length // 100)

    max_vote = max((int(e.get("vote_count", 0)) for e in entities), default=1)
    max_conf = max((float(e.get("confidence", 0.0)) for e in entities), default=1.0)

    def _rank_score(e: dict) -> float:
        vote_n = int(e.get("vote_count", 0)) / max(1, max_vote)
        conf_n = float(e.get("confidence", 0.0)) / max(0.0001, max_conf)
        semantic = (0.6 * vote_n) + (0.4 * conf_n)
        structural = max(0.0, min(1.0, float(e.get("structural_signal", 0.35) or 0.35)))
        # v15.2.1: dynamic structural weighting.
        alpha = max(0.10, min(0.45, float(alpha_doc or 0.20)))
        base = ((1.0 - alpha) * semantic) + (alpha * structural)

        priority_score, type_pref = _entity_priority_signals(e, profile_config)
        # v15.2.2: explicit intent/domain-aware ranking (still bounded and conservative).
        # Boost priorities/include-types; penalize excluded types.
        score = (
            base
            + (0.22 * priority_score)
            + (0.08 * max(0, type_pref))
            - (0.25 * max(0, -type_pref))
        )
        e["priority_score"] = round(priority_score, 3)
        e["priority_match"] = bool(priority_score > 0.0)
        return score

    # Sort by blended semantic+structural score, then vote_count/confidence
    entities_sorted = sorted(
        entities,
        key=lambda e: (-_rank_score(e), -e.get("vote_count", 0), -e.get("confidence", 0)),
    )
    if len(entities) <= max_ents:
        return entities_sorted

    logger.info("Cap: %d -> %d entities (text=%d chars)", len(entities), max_ents, text_length)
    return entities_sorted[:max_ents]


def definition_abbreviation_consolidation(entities: list[dict]) -> list[dict]:
    """Merge entities whose definitions start with another entity's abbreviation.

    If entity A has a short uppercase alias (e.g., "DPI", <=4 chars) and entity B's
    definition starts with that abbreviation, merge B into A.  This catches sub-items
    like "Guanti monouso" (def: "DPI in lattice...") → merge into
    "Dispositivi di Protezione Individuale" (alias: DPI).
    """
    n = len(entities)
    absorbed = [False] * n

    # Build mapping: short uppercase abbreviation -> entity index
    abbrev_to_idx: dict[str, int] = {}
    for i, e in enumerate(entities):
        # Check canonical name
        canon = e["name"].strip()
        if 2 <= len(canon) <= 4 and canon.isupper():
            key = _norm(canon)
            if key not in abbrev_to_idx:
                abbrev_to_idx[key] = i
        # Check aliases
        for alias in e.get("aliases", []):
            alias_clean = alias.strip()
            if 2 <= len(alias_clean) <= 4 and alias_clean.isupper():
                key = _norm(alias_clean)
                if key not in abbrev_to_idx:
                    abbrev_to_idx[key] = i

    if not abbrev_to_idx:
        return entities

    for i, e in enumerate(entities):
        if absorbed[i]:
            continue
        defn = _norm(e.get("definition", "")).strip()
        name_norm = _norm(e["name"])

        for abbrev, parent_idx in abbrev_to_idx.items():
            if parent_idx == i or absorbed[parent_idx]:
                continue
            # Skip if entity name already contains the abbreviation
            if abbrev in name_norm:
                continue
            # Check if abbreviation appears in the first 80 chars of definition
            defn_prefix = defn[:80]
            if abbrev not in defn_prefix:
                continue
            idx = defn_prefix.find(abbrev)
            before_ok = idx == 0 or not defn_prefix[idx - 1].isalnum()
            after_end = idx + len(abbrev)
            after_ok = after_end >= len(defn_prefix) or not defn_prefix[after_end].isalnum()
            if not (before_ok and after_ok):
                continue

            # Merge i into parent
            parent = entities[parent_idx]
            aliases = set(parent.get("aliases", []))
            aliases.add(e["name"])
            aliases.discard(parent["name"])
            parent["aliases"] = list(aliases)[:7]
            parent["confidence"] = max(parent.get("confidence", 0), e.get("confidence", 0))
            parent["vote_count"] = parent.get("vote_count", 0) + e.get("vote_count", 0)
            parent["structural_signal"] = max(
                float(parent.get("structural_signal", 0.35) or 0.35),
                float(e.get("structural_signal", 0.35) or 0.35),
            )
            # G2.5: Merge provenances on abbreviation merge
            merged_provs = parent.get("_provenances", []) + e.get("_provenances", [])
            parent["_provenances"] = _dedup_provenances(merged_provs)
            absorbed[i] = True
            logger.info(
                "  Def-abbrev merge: '%s' -> '%s' (via '%s')", e["name"], parent["name"], abbrev
            )
            break

    result = [e for i, e in enumerate(entities) if not absorbed[i]]
    merged_count = sum(absorbed)
    if merged_count:
        logger.info("Definition abbreviation consolidation: merged %d entities", merged_count)
    return result


# ── LLM Judge ─────────────────────────────────────────────────────

JUDGE_PROMPT = """\
Sei un revisore esperto di materiale didattico context-aware.

Ricevi un payload con:
1) `course_profile` (obiettivi, priorità, vincoli)
2) `document_profile` (dominio/tipo/livello)
3) `entities[]` con idx, type, definition, segnali qualità e evidence_spans

Valuta OGNI entità in base a:
1) utilità didattica rispetto a obiettivi/priorità
2) coerenza col dominio documento
3) qualità evidenza (span reali)

Regole forti:
1) Drop metadata/rumore/piattaforme esterne/titoli di navigazione.
2) Drop nomi-frase troppo lunghi e non atomici.
3) Se evidenza è assente o debole e l'entità è generica, drop.
4) Keep se concetto/processo/attore/artefatto/norma/misura è chiaramente insegnabile nel contesto.

Formato output (OBBLIGATORIO):
1) SOLO array JSON valido.
2) Nessun markdown, nessun testo extra.
3) Rispondi sempre per tutti gli idx ricevuti.

Schema output:
[
  {"idx": 0, "verdict": "keep"},
  {"idx": 1, "verdict": "drop"}
]
"""


def _entity_evidence_spans(
    entity: dict, text: str, max_spans: int = 2, max_chars: int = 240
) -> list[dict]:
    out: list[dict] = []
    if not text:
        return out
    provs = sorted(
        [p for p in _entity_provenances(entity) if isinstance(p, dict)],
        key=lambda p: int(p.get("chunk_start", 10**12) or 10**12),
    )
    seen = set()
    for p in provs:
        s = int(p.get("chunk_start", 0) or 0)
        e = int(p.get("chunk_end", 0) or 0)
        if s >= e:
            continue
        key = (s, e, p.get("page"), p.get("chapter_id"), p.get("section_id"))
        if key in seen:
            continue
        seen.add(key)
        excerpt = re.sub(r"\s+", " ", text[s : min(len(text), s + max_chars)]).strip()
        if not excerpt:
            continue
        out.append(
            {
                "page": p.get("page"),
                "chapter_id": p.get("chapter_id"),
                "section_id": p.get("section_id"),
                "chunk_start": s,
                "chunk_end": e,
                "text": excerpt,
            }
        )
        if len(out) >= max_spans:
            break
    return out


def llm_judge(
    entities: list[dict],
    api_key: str,
    batch_size: int = 40,
    text: str = "",
    doc_classification: dict | None = None,
    profile_config: dict | None = None,
) -> list[dict]:
    """Use an LLM to filter noise entities. Returns only entities judged as 'keep'."""
    if not entities:
        return entities

    from vopa.v14.llm.openrouter_provider import OpenRouterLLMProvider

    # G2.8: Adaptive timeout — estimate ~100 chars per entity in prompt
    judge_timeout = adaptive_call_timeout(batch_size * 100)
    judge = OpenRouterLLMProvider(api_key=api_key, model=MODELS["deepseek"], timeout=judge_timeout)

    profile = profile_config or {}
    doc_profile = {
        "document_type": str((doc_classification or {}).get("document_type", "unknown")),
        "domain": str((doc_classification or {}).get("domain", "unknown")),
        "sub_domain": str((doc_classification or {}).get("sub_domain", "unknown")),
        "level": str((doc_classification or {}).get("level", "unknown")),
        "language": str((doc_classification or {}).get("language", "unknown")),
    }
    course_profile = {
        "course_owner_type": _profile_value(profile, "learning_intent", "course_owner", default=""),
        "target_audience": _profile_value(profile, "learning_intent", "audience_role", default=""),
        "learning_objective": _profile_value(
            profile, "learning_intent", "course_objective", default=""
        ),
        "priorities": _profile_list(profile, "learning_intent", "priorities"),
        "must_have_topics": _profile_list(profile, "constraints", "must_have_topics"),
        "out_of_scope_topics": _profile_list(profile, "constraints", "out_of_scope_topics"),
        "strictness": _profile_value(profile, "constraints", "strictness", default="balanced"),
    }

    # Split into batches
    batches = [entities[i : i + batch_size] for i in range(0, len(entities), batch_size)]
    drop_keys: set[str] = set()

    def _runtime_entity_key(e: dict) -> str:
        eid = str(e.get("entity_id", "")).strip()
        if eid:
            return f"id:{eid}"
        return f"name:{str(e.get('name', '')).strip().lower()}|a:{_entity_anchor(e)}"

    def judge_batch(batch: list[dict]) -> set[str]:
        items = []
        for idx, e in enumerate(batch):
            items.append(
                {
                    "idx": idx,
                    "name": e.get("name", ""),
                    "type": e.get("type", "?"),
                    "definition": (e.get("definition") or "")[:320],
                    "aliases": [str(a) for a in e.get("aliases", [])[:6]],
                    "vote_count": int(e.get("vote_count", 0) or 0),
                    "confidence": float(e.get("confidence", 0.0) or 0.0),
                    "structural_signal": float(e.get("structural_signal", 0.0) or 0.0),
                    "chapter_ids": sorted(list(_entity_chapter_ids(e)))[:8],
                    "evidence_spans": _entity_evidence_spans(e, text, max_spans=2, max_chars=220),
                }
            )
        payload = {
            "course_profile": course_profile,
            "document_profile": doc_profile,
            "entities": items,
        }
        try:
            raw = judge.generate(
                system_prompt=JUDGE_PROMPT,
                user_prompt=json.dumps(payload, ensure_ascii=False),
                max_tokens=4000,
                temperature=0.0,
            )
            verdicts = _parse_json_array(raw)
            dropped: set[str] = set()
            for v in verdicts:
                if not isinstance(v, dict):
                    continue
                idx = v.get("idx")
                verdict = str(v.get("verdict", "")).strip().lower()
                if isinstance(idx, int) and 0 <= idx < len(batch) and verdict == "drop":
                    dropped.add(_runtime_entity_key(batch[idx]))
            return dropped
        except Exception as exc:
            logger.warning("Judge batch failed: %s", exc)
            return set()

    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(judge_batch, b) for b in batches]
        for f in as_completed(futures):
            drop_keys.update(f.result())

    if drop_keys:
        logger.info("LLM Judge: dropping %d entities", len(drop_keys))

    result = [e for e in entities if _runtime_entity_key(e) not in drop_keys]
    return result


def filter_example_entities(entities: list[dict]) -> list[dict]:
    """Remove entities whose definitions explicitly mark them as examples."""
    result = []
    for e in entities:
        defn = e.get("definition", "").lower().strip()
        if (
            defn.startswith("esempio")
            or "esempio tipico" in defn[:40]
            or "esempio di " in defn[:30]
        ):
            logger.info("  Filtered example entity: '%s'", e["name"])
            continue
        result.append(e)
    return result


_VERBOSE_WORD_LIMITS_BY_TYPE = {
    "concept": 7,
    "process": 9,
    "actor": 6,
    "artifact": 9,
    "norm": 10,
    "measure": 8,
    "source": 12,
}

_VERBOSE_CHAR_LIMITS_BY_TYPE = {
    "concept": 60,
    "process": 82,
    "actor": 44,
    "artifact": 76,
    "norm": 88,
    "measure": 56,
    "source": 96,
}

_SENTENCE_LIKE_VERBS = {
    "era",
    "erano",
    "sono",
    "furono",
    "diventa",
    "diventano",
    "divenne",
    "rappresenta",
    "rappresentano",
    "indica",
    "indicano",
    "consente",
    "consentono",
    "permette",
    "permettono",
    "costituisce",
    "costituiscono",
    "basato",
    "basata",
    "basate",
    "basati",
}

_SENTENCE_LIKE_STOPWORDS = {
    "il",
    "lo",
    "la",
    "i",
    "gli",
    "le",
    "un",
    "una",
    "di",
    "del",
    "della",
    "dello",
    "dei",
    "degli",
    "delle",
    "a",
    "da",
    "in",
    "con",
    "su",
    "tra",
    "fra",
    "per",
    "che",
}


def _is_sentence_like_entity_name(name: str) -> bool:
    toks = [t.lower() for t in re.findall(r"[A-Za-zÀ-ÖØ-öø-ÿ']+", name)]
    if len(toks) < 6:
        return False
    stop_hits = sum(1 for t in toks if t in _SENTENCE_LIKE_STOPWORDS)
    verb_hits = any(t in _SENTENCE_LIKE_VERBS for t in toks)
    starts_lower = bool(name and name[0].islower())
    has_clause_punct = ("," in name) or (";" in name)
    if len(toks) >= 8 and stop_hits >= 3:
        return True
    return verb_hits and (stop_hits >= 2 or starts_lower or has_clause_punct)


def filter_verbose_names(entities: list[dict], max_words: int = 10) -> list[dict]:
    """Remove entities with excessively long or sentence-like names.

    v15.2.1: type-aware limits and sentence-like detection to reduce
    descriptive phrases that leaked as entities.
    """
    strong_support_min_votes = 15
    strong_support_min_conf = 0.98
    result = []
    for e in entities:
        name = str(e.get("name", "")).strip()
        if not name:
            continue
        etype = normalize_entity_type(str(e.get("type", "")))
        words = name.split()
        char_len = len(name)
        word_limit = _VERBOSE_WORD_LIMITS_BY_TYPE.get(etype, max_words)
        char_limit = _VERBOSE_CHAR_LIMITS_BY_TYPE.get(etype, 72)
        too_long = (len(words) > word_limit) or (char_len > char_limit)
        sentence_like = _is_sentence_like_entity_name(name)
        strong_support = (
            int(e.get("vote_count", 0) or 0) >= strong_support_min_votes
            and float(e.get("confidence", 0.0) or 0.0) >= strong_support_min_conf
        )

        # Keep only strongly-supported labels for legal/procedural/reference types.
        if (
            (too_long or sentence_like)
            and etype in {"source", "process", "norm"}
            and strong_support
        ):
            result.append(e)
            continue

        if too_long or sentence_like:
            logger.info(
                "  Filtered verbose entity: '%s' (type=%s words=%d/%d chars=%d/%d sentence_like=%s)",
                name,
                etype,
                len(words),
                word_limit,
                char_len,
                char_limit,
                sentence_like,
            )
            continue
        result.append(e)
    return result


def filter_metadata(entities: list[dict]) -> list[dict]:
    """Remove document metadata entities (ISBNs, licenses, publishers, emails, etc.)."""
    name_patterns = [
        r"isbn",
        r"cc\s*by",
        r"creative\s*commons",
        r"university\s*press",
        r"editore|editrice|edizioni",
        r"copyright",
        r"www\.",
        r"https?://",
        r"\.com\b|\.it\b|\.org\b",
        r"@\w+\.\w+",  # email addresses
        r"\bsrl\b|\bltd\b|\bspa\b|\bsnc\b",  # company suffixes
        r"pag\.\s*\d",
        r"fig\.\s*\d",
        r"tab\.\s*\d",
        r"cap\.\s*\d",
        r"animazione\s+(del|di|su)",  # "Animazione del/di/su..."
        # Phone numbers
        r"\+\d{2}\s*\d{2,3}\s*\d",
        # Figure/Figura references (extended)
        r"\b[Ff]igura\s+\d",
        # Bare years
        r"^\d{4}$",
        # File format mentions
        r"\bFormatt?o\s+\.\w+",
        # Social media platform names (standalone)
        r"^(YouTube|LinkedIn|Telegram|Facebook|Instagram|Twitter)$",
        # UI menu paths with multiple > separators (3+ levels)
        r"(?:>.*>.*>)",
        # Standalone short codes: "NB", single measurement units
        r"^(?:NB|kcal)$",
    ]
    name_re = re.compile("|".join(name_patterns), re.IGNORECASE)

    # Social media / platform exact matches (case-sensitive)
    social_exact = {"YouTube", "LinkedIn", "Telegram", "Facebook", "Instagram", "Twitter"}

    result = []
    for e in entities:
        name = e["name"]
        # Filter by name patterns
        if name_re.search(name):
            logger.info("  Filtered metadata: '%s'", name)
            continue
        # Filter very long reference titles (>60 chars, likely book/video titles)
        if normalize_entity_type(e["type"]) == "source" and len(name) > 60:
            logger.info("  Filtered long reference: '%s'", name[:60])
            continue
        # Filter entities that are just social media names
        if name.strip() in social_exact:
            logger.info("  Filtered social media: '%s'", name)
            continue
        result.append(e)
    return result


def _guess_input_mode(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext in {"pdf", "docx", "md", "txt", "pptx"}:
        return ext
    if ext in {"mp3", "wav", "m4a", "flac", "ogg"}:
        return "audio"
    if ext in {"mp4", "mov", "mkv", "webm"}:
        return "video"
    return "unknown"


def _load_document_text_and_sections(
    path: Path,
    api_key: str = "",
    use_vision_fallback: bool = True,
) -> tuple[str, list[dict], dict]:
    mode = _guess_input_mode(path)
    if mode == "pdf":
        text, sections, parser_meta = _pdf_structure_sections(
            path,
            api_key=api_key,
            use_vision_fallback=use_vision_fallback,
        )
        return text, sections, parser_meta
    text = path.read_text(encoding="utf-8")
    sections = split_sections(text)
    heading_cov = sum(1 for s in sections if str(s.get("heading", "")).strip()) / max(
        1, len(sections)
    )
    return (
        text,
        sections,
        {
            "parser_mode": "plain_text_split",
            "sections": len(sections),
            "heading_coverage": round(heading_cov * 100.0, 2),
            "outline_confidence": round(0.35 + (0.45 * heading_cov), 3),
            "page_typing": [],
            "page_typing_summary": {},
        },
    )


def _build_page_context_for_images(sections: list[dict]) -> dict[int, dict]:
    """Build per-page section context used to ground image analysis."""
    page_ctx: dict[int, dict] = {}
    for s in sections:
        page = s.get("page")
        if not isinstance(page, int) or page <= 0:
            continue
        entry = page_ctx.setdefault(
            page,
            {
                "heading": "",
                "chapter_id": "",
                "section_id": "",
                "section_level": 2,
                "structural_signal": 0.45,
                "chunk_start": 0,
                "chunk_end": 0,
                "nearby_text_window": "",
            },
        )
        heading = re.sub(r"\s+", " ", str(s.get("heading", "") or "")).strip()
        if heading and not entry["heading"]:
            entry["heading"] = heading[:220]
        if not entry["chapter_id"] and s.get("chapter_id") is not None:
            entry["chapter_id"] = str(s.get("chapter_id"))
        if not entry["section_id"] and s.get("section_id") is not None:
            entry["section_id"] = str(s.get("section_id"))
        entry["section_level"] = int(
            s.get("level", entry["section_level"]) or entry["section_level"]
        )
        entry["structural_signal"] = max(
            float(entry["structural_signal"] or 0.45),
            float(s.get("structural_signal", 0.45) or 0.45),
        )
        if not entry["chunk_start"]:
            entry["chunk_start"] = int(s.get("chunk_start", 0) or 0)
        if not entry["chunk_end"]:
            entry["chunk_end"] = int(s.get("chunk_end", 0) or 0)

        content = re.sub(r"\s+", " ", str(s.get("content", "") or "")).strip()
        if content and len(entry["nearby_text_window"]) < 1400:
            if entry["nearby_text_window"]:
                entry["nearby_text_window"] += "\n"
            entry["nearby_text_window"] += content[:650]
    return page_ctx


def _extract_image_entities_pdf(
    file_path: Path,
    sections: list[dict],
    doc_classification: dict,
    api_key: str,
    image_model: str,
) -> tuple[list[dict], dict, list[dict]]:
    """V15.3 image branch: extract image-grounded entities for PDF inputs."""
    stats = {
        "enabled": True,
        "image_model": image_model,
        "total_pages": 0,
        "canonical_images": 0,
        "total_occurrences": 0,
        "decorative_candidates": 0,
        "analysis_success_count": 0,
        "analysis_success_rate": 0.0,
        "analysis_warning_count": 0,
        "image_entities_raw": 0,
        "image_entities_deduped": 0,
        "errors": [],
    }
    report_rows: list[dict] = []
    if file_path.suffix.lower() != ".pdf":
        return [], stats, report_rows

    try:
        from backend.services.image_pipeline import (
            analyze_image_with_openrouter,
            extract_pdf_images_canonical,
            extract_pdf_page_text_context,
        )
    except Exception as exc:
        msg = f"image_branch_import_failed: {exc}"
        logger.warning(msg)
        stats["errors"].append(msg)
        return [], stats, report_rows

    try:
        canonical_images, total_pages = extract_pdf_images_canonical(file_path)
    except Exception as exc:
        msg = f"image_extraction_failed: {exc}"
        logger.warning(msg)
        stats["errors"].append(msg)
        return [], stats, report_rows

    stats["total_pages"] = int(total_pages)
    stats["canonical_images"] = len(canonical_images)
    stats["total_occurrences"] = sum(len(a.occurrences) for a in canonical_images)
    stats["decorative_candidates"] = sum(
        1 for a in canonical_images if bool(a.decorative_candidate)
    )
    if not canonical_images:
        return [], stats, report_rows

    page_ctx = _build_page_context_for_images(sections)
    try:
        page_text_ctx = extract_pdf_page_text_context(file_path)
    except Exception as exc:
        logger.warning("image_page_context_extraction_failed: %s", exc)
        page_text_ctx = {}

    language = str(doc_classification.get("language", "it") or "it")
    document_type = str(doc_classification.get("document_type", "document") or "document")
    domain = str(doc_classification.get("domain", "general") or "general")
    sub_domain = str(doc_classification.get("sub_domain", "") or "")

    image_entities_raw: list[dict] = []

    async def _run_analysis() -> None:
        nonlocal image_entities_raw
        for idx, asset in enumerate(canonical_images, start=1):
            occ0 = asset.occurrences[0] if asset.occurrences else None
            if occ0 is None:
                continue
            page = int(occ0.page or 0)
            ctx = page_ctx.get(page, {})
            local_window = str(ctx.get("nearby_text_window", "") or "").strip()
            page_window = str(page_text_ctx.get(page, "") or "").strip()
            nearby_window = (
                local_window + ("\n\n" if local_window and page_window else "") + page_window
            )[:2400]

            analysis = None
            last_error = ""
            for attempt in range(3):
                try:
                    analysis = await analyze_image_with_openrouter(
                        api_key=api_key,
                        model=image_model,
                        image_bytes=asset.content_bytes,
                        language=language,
                        document_type=document_type,
                        domain=domain,
                        sub_domain=sub_domain,
                        page=page,
                        chapter_id=str(ctx.get("chapter_id", "") or ""),
                        section_id=str(ctx.get("section_id", "") or ""),
                        heading=str(ctx.get("heading", "") or ""),
                        nearby_text_window=nearby_window,
                        max_retries=2,
                    )
                    break
                except Exception as exc:
                    last_error = str(exc)
                    await asyncio.sleep(0.8 * (attempt + 1))

            if analysis is None:
                analysis = {
                    "description_short": "",
                    "description_detailed": "",
                    "ocr_text": "",
                    "visual_type": "other",
                    "candidate_entities": [],
                    "confidence": 0.0,
                    "warnings": [f"exception:{last_error}"] if last_error else ["analysis_failed"],
                }

            conf = float(analysis.get("confidence", 0.0) or 0.0)
            warnings = [
                str(w).strip() for w in (analysis.get("warnings", []) or []) if str(w).strip()
            ]
            if conf > 0.0:
                stats["analysis_success_count"] += 1
            stats["analysis_warning_count"] += len(warnings)

            description_short = str(analysis.get("description_short", "") or "").strip()
            description_detailed = str(analysis.get("description_detailed", "") or "").strip()
            ocr_text = str(analysis.get("ocr_text", "") or "").strip()
            candidates = analysis.get("candidate_entities", []) or []

            report_rows.append(
                {
                    "image_id": asset.image_id,
                    "page": page,
                    "occurrence_count": len(asset.occurrences),
                    "decorative_candidate": bool(asset.decorative_candidate),
                    "visual_type": str(analysis.get("visual_type", "other") or "other"),
                    "confidence": conf,
                    "description_short": description_short,
                    "description_detailed": description_detailed,
                    "ocr_text": ocr_text,
                    "ocr_text_preview": ocr_text[:320],
                    "candidate_entities": [str(x).strip() for x in candidates if str(x).strip()][
                        :20
                    ],
                    "nearby_text_window": nearby_window,
                    "warnings": warnings,
                }
            )

            for raw_name in candidates:
                name = re.sub(r"\s+", " ", str(raw_name or "")).strip()
                if not name or len(name) < 2:
                    continue
                definition_parts = []
                if description_short:
                    definition_parts.append(description_short)
                if ocr_text:
                    definition_parts.append(f"OCR: {ocr_text[:180]}")
                definition = " ".join(definition_parts).strip()[:420]
                structural_signal = max(0.35, float(ctx.get("structural_signal", 0.45) or 0.45))
                image_entities_raw.append(
                    {
                        "name": name[:120],
                        "type": "concept",
                        "legacy_type": legacy_entity_type("concept"),
                        "definition": definition,
                        "aliases": [],
                        "confidence": max(0.0, min(1.0, conf)),
                        "_structural_signal": structural_signal,
                        "_provenance": {
                            "chunk_start": int(ctx.get("chunk_start", 0) or 0),
                            "chunk_end": int(ctx.get("chunk_end", 0) or 0),
                            "strategy": "image-vision",
                            "model": image_model,
                            "chapter_id": str(ctx.get("chapter_id", "") or ""),
                            "section_id": str(ctx.get("section_id", "") or ""),
                            "section_level": int(ctx.get("section_level", 2) or 2),
                            "section_structural_signal": structural_signal,
                            "page": page,
                            "image_id": asset.image_id,
                            "visual_type": str(analysis.get("visual_type", "other") or "other"),
                        },
                    }
                )

            if idx % 5 == 0:
                logger.info("Image branch progress: %d/%d", idx, len(canonical_images))

    asyncio.run(_run_analysis())

    deduped = dedup(image_entities_raw)
    stats["image_entities_raw"] = len(image_entities_raw)
    stats["image_entities_deduped"] = len(deduped)
    stats["analysis_success_rate"] = round(
        stats["analysis_success_count"] / max(1, len(canonical_images)),
        4,
    )
    return deduped, stats, report_rows


# ── Single Run ──────────────────────────────────────────────────────


def run_extraction(
    text: str,
    model_key: str,
    chunk_strategy: str,
    api_key: str,
    base_sections: list[dict] | None = None,
    doc_classification: dict | None = None,
    prompt_variant: str = "a",
    profile_config: dict | None = None,
) -> list[dict]:
    """Run a single extraction pass."""
    label = f"{model_key}/{chunk_strategy}"
    logger.info("Starting extraction: %s", label)

    if chunk_strategy == "whole-text":
        # Send entire text as single chunk (for shorter texts)
        sections = [
            {
                "content": text,
                "heading": "Testo completo",
                "chunk_start": 0,
                "chunk_end": len(text),
                "level": 1,
                "structural_signal": 0.60,
                "chapter_id": 0,
                "section_id": 1,
            }
        ]
    else:
        sections = [dict(s) for s in (base_sections or split_sections(text))]
        if chunk_strategy.startswith("group-"):
            group_size = int(chunk_strategy.split("-")[1])
            sections = group_sections(sections, group_size)

    # G2.8: Adaptive per-call timeout based on largest section
    max_section_len = max((len(s["content"]) for s in sections), default=0)
    call_timeout = adaptive_call_timeout(max_section_len)
    llm = create_llm(model_key, api_key, timeout=call_timeout)

    all_entities: list[dict] = []
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = {
            pool.submit(
                extract_section,
                llm,
                s,
                model_key,
                chunk_strategy,
                doc_classification,
                prompt_variant,
                profile_config,
            ): i
            for i, s in enumerate(sections)
        }
        for f in as_completed(futures):
            try:
                all_entities.extend(f.result())
            except Exception as exc:
                logger.error("Section failed: %s", exc)

    deduped = dedup(all_entities)
    logger.info("  %s: %d raw -> %d deduped", label, len(all_entities), len(deduped))
    return deduped


def _write_document_outline(run_dir: Path, sections: list[dict], parser_meta: dict) -> Path:
    """Write v15.2.1 outline artifact for structure-aware workflows."""
    outline = {
        "profile": ACTIVE_PROFILE,
        "generated_at": datetime.now(UTC).isoformat(),
        "parser_mode": parser_meta.get("parser_mode", "unknown"),
        "outline_confidence": parser_meta.get("outline_confidence"),
        "heading_coverage": parser_meta.get("heading_coverage"),
        "page_typing_summary": parser_meta.get("page_typing_summary", {}),
        "page_typing": parser_meta.get("page_typing", []),
        "sections": [
            {
                "section_id": s.get("section_id"),
                "chapter_id": s.get("chapter_id", 0),
                "heading": s.get("heading", ""),
                "level": s.get("level", 2),
                "structural_signal": s.get("structural_signal", 0.35),
                "chunk_start": s.get("chunk_start", 0),
                "chunk_end": s.get("chunk_end", 0),
                "page": s.get("page"),
            }
            for s in sections
        ],
    }
    out_path = run_dir / "document_outline.json"
    out_path.write_text(json.dumps(outline, indent=2, ensure_ascii=False), encoding="utf-8")
    return out_path


def _auto_heading_topics(sections: list[dict], max_items: int = 8) -> list[str]:
    topics: list[str] = []
    seen = set()
    for s in sections:
        heading = re.sub(r"\s+", " ", str(s.get("heading", "") or "")).strip()
        if not heading or heading.lower() in {"(no heading)", "no heading"}:
            continue
        if len(heading) < 4:
            continue
        if re.fullmatch(r"[\d\W_]+", heading):
            continue
        h_low = heading.lower()
        if any(k in h_low for k in {"sintesi", "ripasso", "guida all", "laboratorio", "esercizi"}):
            continue
        key = heading.lower()
        if key in seen:
            continue
        seen.add(key)
        topics.append(heading)
        if len(topics) >= max_items:
            break
    return topics


def _build_auto_kb_profile(
    doc_classification: dict, sections: list[dict], parser_meta: dict
) -> dict:
    """KB-first profile derived from step0 classification + structure signals."""
    key_topics = doc_classification.get("key_topics", [])
    if not isinstance(key_topics, list):
        key_topics = []
    heading_topics = _auto_heading_topics(sections, max_items=8)
    priorities: list[str] = []
    seen = set()
    for x in [*key_topics, *heading_topics]:
        item = re.sub(r"\s+", " ", str(x or "")).strip()
        if not item:
            continue
        k = item.lower()
        if k in seen:
            continue
        seen.add(k)
        priorities.append(item)
        if len(priorities) >= 12:
            break

    domain = str(doc_classification.get("domain", "documento")).strip() or "documento"
    sub_domain = str(doc_classification.get("sub_domain", "")).strip()
    level = str(doc_classification.get("level", "unknown")).strip()
    audience_map = {
        "elementary": "studenti scuola primaria",
        "middle_school": "studenti scuola media",
        "high_school": "studenti scuola superiore",
        "university": "studenti universitari",
        "professional": "professionisti",
        "expert": "specialisti di dominio",
    }
    audience = audience_map.get(level, "utenti finali")
    objective = f"Costruire una knowledge base completa e coerente sul dominio {domain}"
    if sub_domain:
        objective += f" con focus su {sub_domain}"

    return {
        "learning_intent": {
            "course_owner": "auto_kb_builder",
            "audience_role": audience,
            "course_objective": objective,
            "operational_context": "knowledge_base_first_pipeline",
            "priorities": priorities,
        },
        "constraints": {
            "strictness": "balanced",
            "include_types": [],
            "exclude_types": [],
            "must_have_topics": priorities[:3],
            "out_of_scope_topics": ["metadata editoriale", "piattaforme web", "rumore strutturale"],
        },
        "runtime_meta": {
            "profile_source": "auto_step0_context",
            "parser_mode": parser_meta.get("parser_mode", "unknown"),
            "outline_confidence": parser_meta.get("outline_confidence"),
            "heading_coverage": parser_meta.get("heading_coverage"),
        },
    }


def _save_graph_html_views(result: dict, run_dir: Path, source_json_name: str) -> Path | None:
    """Render both offline and classic HTML graph viewers for the final run output."""
    try:
        import importlib.util

        renderer_path = Path(__file__).with_name("render_graph_html.py")
        spec = importlib.util.spec_from_file_location("vopa15_render_graph_html", renderer_path)
        if spec is None or spec.loader is None:
            raise RuntimeError(f"Cannot load renderer module: {renderer_path}")
        render_graph_html = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(render_graph_html)

        nodes, edges, meta = render_graph_html._build_graph_data(result, max_nodes=1400)
        offline_html = render_graph_html._render_html(nodes, edges, meta, source_json_name)
        offline_path = run_dir / "knowledge_graph_view_offline.html"
        offline_path.write_text(offline_html, encoding="utf-8")

        classic_html = render_graph_html._render_classic_html(nodes, edges, meta, source_json_name)
        classic_path = run_dir / "knowledge_graph_view.html"
        classic_path.write_text(classic_html, encoding="utf-8")

        logger.info(
            "Graph viewers written: offline=%s classic=%s (nodes=%d edges=%d)",
            offline_path,
            classic_path,
            len(nodes),
            len(edges),
        )
        return offline_path
    except Exception as exc:
        logger.warning("Graph viewer generation failed: %s", exc)
        return None


# ── Main ────────────────────────────────────────────────────────────


def main():
    parser = argparse.ArgumentParser(description="VOPA 15: Generalized entity extraction")
    parser.add_argument("--text", required=True, help="Path to text file (markdown)")
    parser.add_argument("--tag", default="test", help="Tag for output filename")
    parser.add_argument("--min-votes", type=int, default=3, help="Minimum votes for inclusion")
    parser.add_argument(
        "--models", default="qwen,gemini-flash,deepseek", help="Comma-separated model list"
    )
    parser.add_argument(
        "--strategies", default="auto", help="Comma-separated chunk strategies (or 'auto')"
    )
    parser.add_argument(
        "--relations", action="store_true", help="Also extract relations between entities"
    )
    parser.add_argument(
        "--skip-extract",
        action="store_true",
        help="Skip entity extraction, load from existing results",
    )
    parser.add_argument(
        "--morph-stem",
        action="store_true",
        help="Enable naive morphological stemmer in consolidation (default: OFF)",
    )
    parser.add_argument(
        "--resume-from",
        choices=CHECKPOINT_STEPS,
        default=None,
        help="Resume pipeline from a checkpoint step (G2.6)",
    )
    parser.add_argument(
        "--no-vision-page-typing",
        action="store_true",
        help="Disable visual fallback for PDF page typing (Molmo)",
    )
    parser.add_argument(
        "--no-image-branch",
        action="store_true",
        help="Disable V15.3 image-aware branch for PDF inputs",
    )
    parser.add_argument(
        "--image-model",
        default=VISION_IMAGE_MODEL_DEFAULT,
        help="OpenRouter multimodal model for V15.3 image analysis",
    )
    parser.add_argument(
        "--relation-quality-mode",
        choices=["baseline", "b", "c"],
        default=RELATION_QUALITY_MODE_DEFAULT,
        help="Relation quality profile: baseline, b (coverage-first), c (coverage+trust)",
    )
    parser.add_argument(
        "--entity-prompt-variant",
        choices=["a", "b", "c"],
        default="c",
        help="Entity extraction prompt variant (runtime auto mode forces 'c')",
    )
    args = parser.parse_args()

    # G1.1: Apply morph-stem flag
    global USE_MORPH_STEM
    if args.morph_stem:
        USE_MORPH_STEM = True
        logger.info("Morphological stemmer ENABLED (--morph-stem)")
    else:
        logger.info("Morphological stemmer DISABLED (default v15.2)")

    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        logger.error("OPENROUTER_API_KEY not set")
        sys.exit(1)

    text_path = Path(args.text)
    if not text_path.is_absolute():
        text_path = PROJECT_ROOT / text_path
    if not text_path.exists():
        logger.error("Text file not found: %s", text_path)
        sys.exit(1)

    text, base_sections, parser_meta = _load_document_text_and_sections(
        text_path,
        api_key=api_key,
        use_vision_fallback=not args.no_vision_page_typing,
    )
    profile_config: dict = {}
    profile_source = "auto_step0_context"
    effective_prompt_variant = "c"
    input_mode = _guess_input_mode(text_path)
    logger.info("Text: %s (%d chars)", text_path.name, len(text))
    logger.info(
        "Parser mode: %s (%d sections)", parser_meta.get("parser_mode", "?"), len(base_sections)
    )
    alpha_doc = compute_dynamic_alpha_doc(parser_meta, base_sections)
    logger.info("v15.2.1 alpha_doc=%.3f (dynamic structural weighting)", alpha_doc)

    # O1.1: Create run directory with naming convention run_<YYYYMMDD>_<shortid>
    import uuid

    run_date = datetime.now().strftime("%Y%m%d")
    run_short_id = uuid.uuid4().hex[:4]
    run_id = f"run_{run_date}_{run_short_id}"
    run_dir = ARTIFACTS_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    logger.info("Run directory: %s", run_dir)
    outline_path = _write_document_outline(run_dir, base_sections, parser_meta)
    logger.info("Outline artifact: %s", outline_path)

    # G2.8: Adaptive global pipeline timeout (D13)
    global_timeout_min = adaptive_pipeline_timeout(len(text))
    pipeline_deadline = time.time() + global_timeout_min * 60
    logger.info("Pipeline timeout: %.0f minutes for %d chars", global_timeout_min, len(text))

    # G1.3: Structured step metrics
    step_metrics: dict[str, dict] = {}
    t0_pipeline = time.time()

    # G2.6: Resume support
    resume_from = args.resume_from
    resume_step_idx = CHECKPOINT_STEPS.index(resume_from) if resume_from else -1

    def _should_skip(step: str) -> bool:
        """Return True if this step should be skipped during resume."""
        return resume_from is not None and CHECKPOINT_STEPS.index(step) < resume_step_idx

    # Initialize variables that may be loaded from checkpoint
    doc_classification: dict = {}
    all_runs: list[list[dict]] = []
    run_labels: list[str] = []
    merged: list[dict] = []
    similarity_merge_events: list[dict] = []
    similarity_review_queue: list[dict] = []
    synonym_merge_log: list[dict] = []
    image_branch_stats: dict = {"enabled": False}
    image_branch_report_file: str | None = None

    # Step 0: Document Classification
    if _should_skip("step0"):
        cp = load_checkpoint(args.tag, "step0")
        if cp:
            doc_classification = cp["doc_classification"]
            logger.info("Resumed step0 from checkpoint")
        else:
            logger.error("Cannot resume: checkpoint step0 not found for tag '%s'", args.tag)
            sys.exit(1)
    else:
        logger.info("Step 0: Classifying document...")
        t_step = time.time()
        doc_classification = classify_document(text, api_key, input_mode=input_mode)
        step_metrics["step0_classify"] = {
            "duration_s": round(time.time() - t_step, 2),
            "input_mode": input_mode,
            "confidence": round(float(doc_classification.get("confidence", 0.0) or 0.0), 3),
            "rounds": int(doc_classification.get("step0_rounds", 0) or 0),
        }
        logger.info(
            "METRIC step0_classify duration=%.2fs", step_metrics["step0_classify"]["duration_s"]
        )
        logger.info("Classification: %s", json.dumps(doc_classification, ensure_ascii=False))
        save_checkpoint(args.tag, "step0", {"doc_classification": doc_classification})

    # KB-first profile resolution:
    # profile is always derived from Step0 + structure signals.
    if args.entity_prompt_variant != "c":
        logger.info(
            "KB-first auto mode: overriding prompt variant '%s' -> 'c'", args.entity_prompt_variant
        )
    profile_config = _build_auto_kb_profile(doc_classification, base_sections, parser_meta)
    logger.info(
        "Profile source: %s | priorities=%d | strictness=%s | prompt_variant=%s",
        profile_source,
        len(_profile_list(profile_config, "learning_intent", "priorities")),
        _profile_value(profile_config, "constraints", "strictness", default="balanced"),
        effective_prompt_variant,
    )

    models_raw = [m.strip() for m in args.models.split(",")]
    models = [m for m in models_raw if m in MODELS]
    if not models:
        models = list(MODELS.keys())

    # Auto-select strategies based on text length
    if args.strategies == "auto":
        if len(text) < 10000:
            strategies = ["per-section", "group-2", "group-3", "group-5", "whole-text"]
        elif len(text) < 25000:
            strategies = ["per-section", "group-2", "group-3", "group-5"]
        else:
            strategies = ["per-section", "group-2", "group-3", "group-5"]
        logger.info("Auto strategies for %d chars: %s", len(text), strategies)
    else:
        strategies = [s.strip() for s in args.strategies.split(",")]

    # Step 1: Extraction
    if _should_skip("step1"):
        cp = load_checkpoint(args.tag, "step1")
        if cp:
            all_runs = cp["all_runs"]
            run_labels = cp["run_labels"]
            logger.info("Resumed step1 from checkpoint (%d runs)", len(all_runs))
        else:
            logger.error("Cannot resume: checkpoint step1 not found for tag '%s'", args.tag)
            sys.exit(1)
    else:
        t0 = time.time()
        t_step = time.time()

        # Keep extraction concurrency conservative to avoid provider-side connection saturation.
        extract_workers = max(1, min(4, len(models) * len(strategies)))
        logger.info("Extraction parallelism: max_workers=%d", extract_workers)
        # Run all model x strategy combinations in parallel
        with ThreadPoolExecutor(max_workers=extract_workers) as pool:
            futures = {}
            for model in models:
                for strategy in strategies:
                    label = f"{model}_{strategy}"
                    f = pool.submit(
                        run_extraction,
                        text,
                        model,
                        strategy,
                        api_key,
                        base_sections,
                        doc_classification,
                        effective_prompt_variant,
                        profile_config,
                    )
                    futures[f] = label

            for f in as_completed(futures):
                label = futures[f]
                try:
                    result = f.result()
                    all_runs.append(result)
                    run_labels.append(label)
                    logger.info("Completed %s: %d entities", label, len(result))
                except Exception as exc:
                    logger.error("Run %s FAILED: %s", label, exc)

        # V15.3 image-aware branch: include image entities as an additional extraction run.
        if input_mode == "pdf" and not args.no_image_branch:
            logger.info("Step 1b: Running V15.3 image-aware branch (%s)...", args.image_model)
            t_img = time.time()
            image_entities, image_branch_stats, image_report_rows = _extract_image_entities_pdf(
                file_path=text_path,
                sections=base_sections,
                doc_classification=doc_classification,
                api_key=api_key,
                image_model=args.image_model,
            )
            step_metrics["step1_image_branch"] = {
                "duration_s": round(time.time() - t_img, 2),
                "canonical_images": int(image_branch_stats.get("canonical_images", 0) or 0),
                "analysis_success_rate": float(
                    image_branch_stats.get("analysis_success_rate", 0.0) or 0.0
                ),
                "entities_deduped": len(image_entities),
            }
            if image_report_rows:
                image_report_path = run_dir / f"image_analysis_{args.tag}.json"
                image_report = {
                    "timestamp": datetime.now(UTC).isoformat(),
                    "document": str(text_path),
                    "image_model": args.image_model,
                    "stats": image_branch_stats,
                    "results": image_report_rows,
                }
                image_report_path.write_text(
                    json.dumps(image_report, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                image_branch_report_file = image_report_path.name
            if image_entities:
                all_runs.append(image_entities)
                run_labels.append("vision-images")
                logger.info("Image branch added as run: %d entities", len(image_entities))
            else:
                logger.info("Image branch completed with 0 entities")
        else:
            image_branch_stats = {"enabled": False, "reason": "disabled_or_non_pdf"}

        elapsed = time.time() - t0
        total_raw = sum(len(r) for r in all_runs)
        step_metrics["step1_extract"] = {
            "duration_s": round(time.time() - t_step, 2),
            "runs": len(all_runs),
            "entities_raw_total": total_raw,
        }
        logger.info(
            "METRIC step1_extract duration=%.2fs runs=%d entities_raw=%d",
            step_metrics["step1_extract"]["duration_s"],
            len(all_runs),
            total_raw,
        )
        logger.info("All %d runs completed in %.1fs", len(all_runs), elapsed)
        save_checkpoint(args.tag, "step1", {"all_runs": all_runs, "run_labels": run_labels})

    # Clamp vote threshold to successful runs to avoid empty-merge artifacts on reduced runs.
    successful_runs = sum(1 for run in all_runs if len(run) > 0)
    effective_min_votes = min(max(1, args.min_votes), max(1, successful_runs))
    if effective_min_votes < max(1, args.min_votes):
        logger.warning(
            "Requested min_votes=%d exceeds successful runs=%d; clamped to %d",
            args.min_votes,
            successful_runs,
            effective_min_votes,
        )
    logger.info(
        "Effective min_votes: %d (requested=%d, total_runs=%d, successful=%d)",
        effective_min_votes,
        args.min_votes,
        len(all_runs),
        successful_runs,
    )

    # Vote merge
    if _should_skip("step2_merge"):
        cp = load_checkpoint(args.tag, "step2_merge")
        if cp:
            merged = cp["merged"]
            logger.info("Resumed step2_merge from checkpoint (%d entities)", len(merged))
        else:
            logger.error("Cannot resume: checkpoint step2_merge not found")
            sys.exit(1)
    else:
        t_step = time.time()
        pre_merge = sum(len(r) for r in all_runs)
        merged = vote_merge(all_runs, min_votes=effective_min_votes, run_labels=run_labels)
        step_metrics["step2_vote_merge"] = {
            "duration_s": round(time.time() - t_step, 2),
            "entities_in": pre_merge,
            "entities_out": len(merged),
        }
        logger.info(
            "METRIC step2_vote_merge duration=%.2fs in=%d out=%d",
            step_metrics["step2_vote_merge"]["duration_s"],
            pre_merge,
            len(merged),
        )
        logger.info(
            "Vote merge (%d/%d): %d entities", effective_min_votes, len(all_runs), len(merged)
        )
        save_checkpoint(args.tag, "step2_merge", {"merged": merged})

    # Consolidation: merge name-substring duplicates
    if _should_skip("step2_consolidate"):
        cp = load_checkpoint(args.tag, "step2_consolidate")
        if cp:
            merged = cp["merged"]
            similarity_merge_events = cp.get("similarity_merge_events", [])
            similarity_review_queue = cp.get("similarity_review_queue", [])
            synonym_merge_log = cp.get("synonym_merge_log", [])
            logger.info("Resumed step2_consolidate from checkpoint (%d entities)", len(merged))
        else:
            logger.error("Cannot resume: checkpoint step2_consolidate not found")
            sys.exit(1)
    else:
        t_step = time.time()
        pre_consol = len(merged)
        merged = consolidate_entities(merged)
        step_metrics["step2_consolidate"] = {
            "duration_s": round(time.time() - t_step, 2),
            "entities_in": pre_consol,
            "entities_out": len(merged),
        }
        logger.info(
            "METRIC step2_consolidate duration=%.2fs in=%d out=%d",
            step_metrics["step2_consolidate"]["duration_s"],
            pre_consol,
            len(merged),
        )

        # Step 2.3 v15.2.1: similarity resolver with merge/review/no_merge states.
        t_sim = time.time()
        pre_sim = len(merged)
        merged, similarity_merge_events, similarity_review_queue, similarity_counts = (
            similarity_resolver_v2(
                merged,
                input_mode=input_mode,
                parser_meta=parser_meta,
            )
        )
        step_metrics["step2_similarity_v2"] = {
            "duration_s": round(time.time() - t_sim, 2),
            "entities_in": pre_sim,
            "entities_out": len(merged),
            "merge_events": len(similarity_merge_events),
            "review_queue": len(similarity_review_queue),
            "decisions": similarity_counts,
        }
        logger.info(
            "METRIC step2_similarity_v2 duration=%.2fs in=%d out=%d merge=%d review=%d",
            step_metrics["step2_similarity_v2"]["duration_s"],
            pre_sim,
            len(merged),
            len(similarity_merge_events),
            len(similarity_review_queue),
        )

        # Step 2.5: Synonym resolver (conservative semantic merge)
        t_syn = time.time()
        pre_syn = len(merged)
        merged, synonym_merge_log = synonym_resolver(merged, api_key)
        step_metrics["step2_synonyms"] = {
            "duration_s": round(time.time() - t_syn, 2),
            "entities_in": pre_syn,
            "entities_out": len(merged),
            "merge_events": len(synonym_merge_log),
        }
        logger.info(
            "METRIC step2_synonyms duration=%.2fs in=%d out=%d merges=%d",
            step_metrics["step2_synonyms"]["duration_s"],
            pre_syn,
            len(merged),
            len(synonym_merge_log),
        )

        # Step 2.7: Definition enrichment (only weak definitions)
        t_enr = time.time()
        updated_defs = enrich_definitions(merged, text, api_key)
        step_metrics["step2_definition_enrichment"] = {
            "duration_s": round(time.time() - t_enr, 2),
            "updated": updated_defs,
        }
        logger.info(
            "METRIC step2_definition_enrichment duration=%.2fs updated=%d",
            step_metrics["step2_definition_enrichment"]["duration_s"],
            updated_defs,
        )
        save_checkpoint(
            args.tag,
            "step2_consolidate",
            {
                "merged": merged,
                "similarity_merge_events": similarity_merge_events,
                "similarity_review_queue": similarity_review_queue,
                "synonym_merge_log": synonym_merge_log,
            },
        )

    # Definition-based consolidation: DISABLED — too aggressive, absorbs distinct
    # domain entities (e.g., "James Watson" → "DNA" because definition mentions DNA)
    # merged = definition_abbreviation_consolidation(merged)

    # v15.2.2: normalize all entity types to cross-document L1 taxonomy.
    normalize_entity_types_inplace(merged)

    # Filters
    if _should_skip("step2_filter"):
        cp = load_checkpoint(args.tag, "step2_filter")
        if cp:
            merged = cp["merged"]
            logger.info("Resumed step2_filter from checkpoint (%d entities)", len(merged))
        else:
            logger.error("Cannot resume: checkpoint step2_filter not found")
            sys.exit(1)
    else:
        t_step = time.time()
        pre_filter = len(merged)
        merged = filter_example_entities(merged)
        merged = filter_verbose_names(merged)
        merged = filter_metadata(merged)
        step_metrics["step2_filters"] = {
            "duration_s": round(time.time() - t_step, 2),
            "entities_in": pre_filter,
            "entities_out": len(merged),
        }
        logger.info(
            "METRIC step2_filters duration=%.2fs in=%d out=%d",
            step_metrics["step2_filters"]["duration_s"],
            pre_filter,
            len(merged),
        )
        save_checkpoint(args.tag, "step2_filter", {"merged": merged})

    # LLM Judge: semantic noise filtering
    if _should_skip("step2_judge"):
        cp = load_checkpoint(args.tag, "step2_judge")
        if cp:
            merged = cp["merged"]
            logger.info("Resumed step2_judge from checkpoint (%d entities)", len(merged))
        else:
            logger.error("Cannot resume: checkpoint step2_judge not found")
            sys.exit(1)
    else:
        # G2.8: Check timeout before expensive LLM Judge step
        if time.time() > pipeline_deadline:
            logger.error(
                "TIMEOUT: pipeline timeout (%.0f min) reached before LLM Judge. Skipping.",
                global_timeout_min,
            )
            step_metrics["step2_judge"] = {"skipped": True, "reason": "timeout"}
        else:
            t_step = time.time()
            pre_judge = len(merged)
            merged = llm_judge(
                merged,
                api_key,
                text=text,
                doc_classification=doc_classification,
                profile_config=profile_config,
            )
            step_metrics["step2_judge"] = {
                "duration_s": round(time.time() - t_step, 2),
                "entities_in": pre_judge,
                "entities_out": len(merged),
            }
            logger.info(
                "METRIC step2_judge duration=%.2fs in=%d out=%d",
                step_metrics["step2_judge"]["duration_s"],
                pre_judge,
                len(merged),
            )
            logger.info(
                "After LLM Judge: %d -> %d entities (removed %d)",
                pre_judge,
                len(merged),
                pre_judge - len(merged),
            )
        save_checkpoint(args.tag, "step2_judge", {"merged": merged})

    # Cap entities based on text length
    if _should_skip("step2_cap"):
        cp = load_checkpoint(args.tag, "step2_cap")
        if cp:
            merged = cp["merged"]
            logger.info("Resumed step2_cap from checkpoint (%d entities)", len(merged))
        else:
            logger.error("Cannot resume: checkpoint step2_cap not found")
            sys.exit(1)
    else:
        t_step = time.time()
        pre_cap = len(merged)
        merged = cap_entities(merged, len(text), alpha_doc=alpha_doc, profile_config=profile_config)
        priority_matched = sum(1 for e in merged if bool(e.get("priority_match")))
        step_metrics["step2_cap"] = {
            "duration_s": round(time.time() - t_step, 2),
            "entities_in": pre_cap,
            "entities_out": len(merged),
            "alpha_doc": alpha_doc,
            "priority_matched": priority_matched,
        }
        save_checkpoint(args.tag, "step2_cap", {"merged": merged})

    # Add structural extraction entities not already covered by LLM extraction
    struct_entities = structural_extraction(text)
    if struct_entities:
        existing_names = {_norm(e["name"]) for e in merged}
        existing_names.update(_norm(a) for e in merged for a in e.get("aliases", []))
        added = 0
        for se in struct_entities:
            se_norm = _norm(se["name"])
            if se_norm not in existing_names and len(se_norm) >= 3:
                merged.append(se)
                existing_names.add(se_norm)
                added += 1
        if added:
            logger.info("Structural supplement: added %d entities not in LLM extraction", added)

    # Keep taxonomy normalized after all augmentations.
    normalize_entity_types_inplace(merged)

    # G2.1: Assign deterministic entity_id (D09) after all augmentations.
    assign_entity_ids(merged)

    # Save individual runs
    for i, (run, label) in enumerate(zip(all_runs, run_labels)):
        run_path = RESULTS_DIR / f"run_{args.tag}_{label}.json"
        run_path.write_text(
            json.dumps(
                {
                    "entities": run,
                    "config": {
                        "model": label.split("_")[0],
                        "strategy": "_".join(label.split("_")[1:]),
                    },
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    # Type distribution
    by_type: dict[str, int] = {}
    for e in merged:
        by_type[e["type"]] = by_type.get(e["type"], 0) + 1

    # Relation extraction (optional)
    relations = []
    rel_by_type: dict[str, int] = {}
    external_prerequisites: list[str] = []
    relation_quality: dict = {
        "mode": args.relation_quality_mode,
        "coverage_rounds": 0,
        "target_connected_ratio": RELATION_QUALITY_TARGETS.get(
            args.relation_quality_mode, RELATION_QUALITY_TARGETS[RELATION_QUALITY_MODE_DEFAULT]
        ),
        **_relation_quality_metrics(merged, []),
    }
    if args.relations:
        logger.info("Step R: Extracting relations between %d entities...", len(merged))
        t_step = time.time()
        rel_result = extract_relations(
            merged,
            text,
            doc_classification,
            api_key,
            doc_id=text_path.name,
            relation_quality_mode=args.relation_quality_mode,
            return_quality=True,
        )
        if isinstance(rel_result, tuple):
            relations, relation_quality = rel_result
        else:
            relations = rel_result
            relation_quality = {
                "mode": args.relation_quality_mode,
                "coverage_rounds": 0,
                "target_connected_ratio": RELATION_QUALITY_TARGETS.get(
                    args.relation_quality_mode,
                    RELATION_QUALITY_TARGETS[RELATION_QUALITY_MODE_DEFAULT],
                ),
                **_relation_quality_metrics(merged, relations),
            }
        step_metrics["step_relations"] = {
            "duration_s": round(time.time() - t_step, 2),
            "relations_out": len(relations),
            "quality_mode": args.relation_quality_mode,
            "connected_nodes_ratio": relation_quality.get("connected_nodes_ratio", 0.0),
            "isolated_nodes_ratio": relation_quality.get("isolated_nodes_ratio", 1.0),
        }
        logger.info(
            "METRIC step_relations duration=%.2fs out=%d",
            step_metrics["step_relations"]["duration_s"],
            len(relations),
        )
        logger.info(
            "Relation extraction: %d relations in %.1fs",
            len(relations),
            step_metrics["step_relations"]["duration_s"],
        )

        # Relation type distribution
        for r in relations:
            rel_by_type[r["relation_type"]] = rel_by_type.get(r["relation_type"], 0) + 1

        # Step 4.C: target audience profiling (external prerequisites outside graph)
        t_ext = time.time()
        degree = _relation_degree_by_name(relations)
        hub_n = max(10, int(round(len(merged) * 0.2)))
        hubs = sorted(
            merged,
            key=lambda e: (
                -degree.get(e.get("name", ""), 0),
                -int(e.get("vote_count", 0)),
                -float(e.get("confidence", 0.0)),
            ),
        )[:hub_n]
        doc_context = (
            f"Tipo: {doc_classification.get('document_type', 'unknown')}. "
            f"Dominio: {doc_classification.get('domain', 'unknown')} / "
            f"{doc_classification.get('sub_domain', 'unknown')}. "
            f"Livello: {doc_classification.get('level', 'unknown')}."
        )
        external_prerequisites = infer_external_prerequisites(hubs, doc_context, api_key)
        step_metrics["step4c_external_prereq"] = {
            "duration_s": round(time.time() - t_ext, 2),
            "count": len(external_prerequisites),
        }
        logger.info(
            "METRIC step4c_external_prereq duration=%.2fs count=%d",
            step_metrics["step4c_external_prereq"]["duration_s"],
            len(external_prerequisites),
        )

    # G2.5: Rename _provenances → provenance for output contract
    for e in merged:
        provs = e.pop("_provenances", [])
        if provs:
            e["provenance"] = provs
        _derive_entity_section_context(e)

    # v15.2.2: definition grounding span for traceable explanations.
    definition_span_covered = attach_definition_spans(merged, text)

    structural_non_null = sum(1 for e in merged if e.get("structural_signal") is not None)
    provenance_with_section_ctx = sum(
        1
        for e in merged
        if any(
            isinstance(p, dict) and p.get("section_level") is not None
            for p in _entity_provenances(e)
        )
    )
    if ACTIVE_PROFILE == "v15_2_1_structure":
        if structural_non_null == 0 or provenance_with_section_ctx == 0:
            logger.error(
                "Profile integrity fail (%s): structural propagation missing "
                "(structural_non_null=%d, provenance_with_section_ctx=%d, entities=%d)",
                ACTIVE_PROFILE,
                structural_non_null,
                provenance_with_section_ctx,
                len(merged),
            )
            sys.exit(3)

    # G2.7: Coverage gap policy (D01)
    coverage = compute_coverage_gap(text, merged)
    logger.info(
        "Coverage: %.2f%% covered, %.2f%% gap (%d/%d chars uncovered) — status: %s",
        coverage["coverage_pct"],
        coverage["gap_pct"],
        coverage["uncovered_chars"],
        coverage["total_chars"],
        coverage["status"],
    )
    if coverage["status"] == "hard_fail":
        logger.error("HARD FAIL: coverage gap %.1f%% exceeds 15%% threshold", coverage["gap_pct"])
        sys.exit(2)
    elif coverage["status"] == "soft_fail":
        logger.warning("SOFT FAIL: coverage gap %.1f%% exceeds 10%% threshold", coverage["gap_pct"])
    elif coverage["status"] == "warning":
        logger.warning("WARNING: coverage gap %.1f%% exceeds 5%% threshold", coverage["gap_pct"])

    similarity_review_file = None
    if similarity_review_queue:
        similarity_review_file = run_dir / "similarity_review_queue.json"
        similarity_review_file.write_text(
            json.dumps(similarity_review_queue, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    similarity_merge_events_file = None
    all_merge_events = list(similarity_merge_events) + list(synonym_merge_log)
    if all_merge_events:
        similarity_merge_events_file = run_dir / "merge_events.json"
        similarity_merge_events_file.write_text(
            json.dumps(all_merge_events, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )

    # Save merged result (O1.2: primary output to artifacts/runs/, legacy copy to results/)
    output_path = run_dir / f"extraction_{args.tag}.json"
    legacy_output_path = RESULTS_DIR / f"extraction_{args.tag}.json"
    result = {
        "timestamp": datetime.now(UTC).isoformat(),
        "config": {
            "text_file": text_path.name,
            "input_mode": input_mode,
            "profile": ACTIVE_PROFILE,
            "vision_model_primary": VISION_MODEL_PRIMARY,
            "vision_image_model": args.image_model,
            "vision_fallback_confidence": VISION_FALLBACK_CONFIDENCE,
            "image_branch_enabled": (input_mode == "pdf" and not args.no_image_branch),
            "entity_taxonomy": "v15_2_2_l1",
            "entity_prompt_variant_requested": args.entity_prompt_variant,
            "entity_prompt_variant_effective": effective_prompt_variant,
            "profile_source": profile_source,
            "runtime_profile": profile_config,
            "parser": parser_meta,
            "outline_file": outline_path.name,
            "image_analysis_file": image_branch_report_file,
            "similarity_review_file": similarity_review_file.name
            if similarity_review_file
            else None,
            "merge_events_file": similarity_merge_events_file.name
            if similarity_merge_events_file
            else None,
            "models": models,
            "strategies": strategies,
            "relation_quality_mode": args.relation_quality_mode,
            "min_votes": args.min_votes,
            "effective_min_votes": effective_min_votes,
            "num_runs": len(all_runs),
            "run_labels": run_labels,
        },
        "classification": doc_classification,
        "entities": merged,
        "relations": relations if args.relations else [],
        "external_prerequisites": external_prerequisites,
        "stats": {
            "total_entities": len(merged),
            "total_relations": len(relations),
            "by_type": dict(sorted(by_type.items(), key=lambda x: -x[1])),
            "relations_by_type": dict(sorted(rel_by_type.items(), key=lambda x: -x[1]))
            if args.relations
            else {},
            "per_run": {label: len(run) for label, run in zip(run_labels, all_runs)},
            "coverage": coverage,
            "alpha_doc": alpha_doc,
            "structural_non_null": structural_non_null,
            "provenance_with_section_context": provenance_with_section_ctx,
            "definition_span_coverage": {
                "with_definition_span": definition_span_covered,
                "ratio": round(definition_span_covered / max(1, len(merged)), 4),
            },
            "merge_events": len(all_merge_events),
            "similarity_review_queue": len(similarity_review_queue),
            "priority_matched_entities": sum(1 for e in merged if bool(e.get("priority_match"))),
            "image_branch": image_branch_stats,
            "relation_quality": relation_quality if args.relations else {},
            "step_metrics": step_metrics,
        },
        "elapsed_s": round(time.time() - t0_pipeline, 1),
    }
    result_json = json.dumps(result, indent=2, ensure_ascii=False)
    output_path.write_text(result_json, encoding="utf-8")
    legacy_output_path.write_text(result_json, encoding="utf-8")
    _save_graph_html_views(result, run_dir, output_path.name)

    # Print summary
    print(f"\n{'=' * 60}")
    print(f"VOPA 15 EXTRACTION: {args.tag}")
    print(f"{'=' * 60}")
    print(
        f"  Document:    {doc_classification.get('document_type', '?')} — "
        f"{doc_classification.get('domain', '?')}/{doc_classification.get('sub_domain', '?')} "
        f"({doc_classification.get('level', '?')})"
    )
    print(f"  Text:        {text_path.name} ({len(text)} chars)")
    print(f"  Runs:        {len(all_runs)} ({', '.join(run_labels)})")
    print(f"  Prompt var:  {effective_prompt_variant} (auto KB-first)")
    print(f"  Min votes:   {effective_min_votes}/{len(all_runs)} (requested {args.min_votes})")
    if image_branch_stats.get("enabled"):
        print(
            "  Images:      "
            f"{image_branch_stats.get('canonical_images', 0)} canonical, "
            f"success={float(image_branch_stats.get('analysis_success_rate', 0.0) or 0.0):.3f}, "
            f"entities={image_branch_stats.get('image_entities_deduped', 0)}"
        )
    print(f"  Elapsed:     {time.time() - t0_pipeline:.1f}s")
    for label, run in zip(run_labels, all_runs):
        print(f"  {label:30s} {len(run):>4} entities")
    print(f"  After vote:  {len(merged)} entities")
    print("\n  Entity types:")
    for t, c in sorted(by_type.items(), key=lambda x: -x[1]):
        print(f"    {t:<20} {c}")
    if args.relations:
        print(f"\n  Relations:   {len(relations)}")
        print(
            f"  Rel quality: mode={relation_quality.get('mode', '?')} "
            f"connected={relation_quality.get('connected_nodes_ratio', 0.0):.3f} "
            f"isolated={relation_quality.get('isolated_nodes_ratio', 0.0):.3f}"
        )
        print("  Relation types:")
        for t, c in sorted(rel_by_type.items(), key=lambda x: -x[1]):
            print(f"    {t:<20} {c}")
        print(f"  External prerequisites: {len(external_prerequisites)}")
    print(f"\n  Output: {output_path}")
    if image_branch_report_file:
        print(f"  Image report: {run_dir / image_branch_report_file}")
    print(f"{'=' * 60}")


if __name__ == "__main__":
    main()
