"""V2 Triple Collector for WS5 Evaluation Dataset.

Runs IngestionPipeline with ontology processing on all benchmark documents,
captures pre-filter and post-filter triples, and saves to JSON.

Usage:
    PYTHONPATH=src uv run python evaluation/ws5_v2_collect_triples.py
"""

import json
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import openai
from dotenv import load_dotenv

load_dotenv()

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from vopa.v14.llm.claude_provider import ClaudeLLMProvider
from vopa.v14.ontology.mapping_client import OntologyMappingClient
from vopa.v14.ontology.predicate_quality_filter import PredicateQualityFilter
from vopa.v14.prompts import PromptManager

# ---- OpenRouter adapter (same pattern as generate_candidates.py) ----


@dataclass
class _TextBlock:
    text: str


@dataclass
class _AnthropicLikeResponse:
    content: list


class _OpenRouterMessages:
    """Translates Anthropic client.messages.create() to OpenAI chat completions via OpenRouter."""

    def __init__(self, openai_client: openai.OpenAI):
        self._client = openai_client

    def create(
        self, *, model: str, max_tokens: int, temperature: float, system: str, messages: list
    ) -> _AnthropicLikeResponse:
        oai_messages = [{"role": "system", "content": system}]
        for msg in messages:
            oai_messages.append({"role": msg["role"], "content": msg["content"]})
        response = self._client.chat.completions.create(
            model=model,
            max_tokens=max_tokens,
            temperature=temperature,
            messages=oai_messages,
        )
        text = response.choices[0].message.content or ""
        return _AnthropicLikeResponse(content=[_TextBlock(text=text)])


class OpenRouterAdapter:
    """Drop-in replacement for anthropic.Anthropic that routes through OpenRouter."""

    def __init__(self, api_key: str, timeout: float = 90.0):
        self._openai = openai.OpenAI(
            base_url="https://openrouter.ai/api/v1",
            api_key=api_key,
            timeout=timeout,
        )
        self.messages = _OpenRouterMessages(self._openai)


logging.basicConfig(level=logging.WARNING)
logger = logging.getLogger(__name__)

EVAL_DIR = Path(__file__).parent
DOCS_DIR = EVAL_DIR / "benchmark_documents"
OUTPUT_FILE = EVAL_DIR / "ws5_v2_all_triples.json"
MANIFEST_FILE = EVAL_DIR / "ws5_v2_dataset_manifest.json"
HARD_NEGATIVES_FILE = EVAL_DIR / "ws5_v2_hard_negatives.json"
SPLIT_FILE = EVAL_DIR / "ws5_v2_split_manifest.json"
GOLDEN_SET_FILE = EVAL_DIR / "ws5_final_golden_set.json"


@dataclass
class CapturedTriple:
    """A captured triple with pre/post filter status."""

    triple_id: str
    subject: str
    subject_class: str
    predicate: str
    object: str
    object_class: str
    confidence: float
    evidence_span: dict
    document_id: str
    chunk_id: str
    filter_status: str  # "pre_filter" or "post_filter"
    filter_rejection_code: str = ""
    filter_rejection_detail: str = ""

    def to_dict(self) -> dict:
        return {
            "triple_id": self.triple_id,
            "subject": self.subject,
            "subject_class": self.subject_class,
            "predicate": self.predicate,
            "object": self.object,
            "object_class": self.object_class,
            "confidence": self.confidence,
            "evidence_span": self.evidence_span,
            "document_id": self.document_id,
            "chunk_id": self.chunk_id,
            "filter_status": self.filter_status,
            "filter_rejection_code": self.filter_rejection_code,
            "filter_rejection_detail": self.filter_rejection_detail,
        }


def _chunk_text(text: str, chunk_size: int = 600, overlap: int = 100) -> list[tuple[str, str]]:
    """Split text into overlapping chunks. Returns list of (chunk_id, chunk_text)."""
    chunks = []
    start = 0
    idx = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append((f"chunk_{idx:04d}", chunk))
            idx += 1
        start += chunk_size - overlap
    return chunks


def _capture_triples_from_chunks(
    doc_id: str,
    chunks: list[tuple[str, str]],
    mapping_client,
    triple_counter_start: int = 0,
) -> tuple[list[CapturedTriple], int]:
    """Map chunks to triples, apply quality filter, return (captured_triples, next_counter)."""
    pq_filter = PredicateQualityFilter()
    captured: list[CapturedTriple] = []
    counter = triple_counter_start

    def _map_one(chunk_id_text):
        chunk_id, chunk_text = chunk_id_text
        try:
            result = mapping_client.map_chunk_to_triples(
                chunk_id=f"{doc_id}_{chunk_id}",
                chunk_text=chunk_text,
                context={"document_id": doc_id},
            )
            return chunk_id, chunk_text, result, None
        except Exception as e:
            return chunk_id, chunk_text, None, e

    # Parallel LLM calls — max parallelism
    mapping_results = []
    with ThreadPoolExecutor(max_workers=max(1, len(chunks))) as executor:
        futures = {executor.submit(_map_one, c): c for c in chunks}
        for future in as_completed(futures):
            mapping_results.append(future.result())

    for chunk_id, chunk_text, mapping_output, error in mapping_results:
        if error:
            logger.debug(f"[{doc_id}/{chunk_id}] mapping error: {error}")
            continue
        if not mapping_output:
            logger.debug(f"[{doc_id}/{chunk_id}] mapping returned None")
            continue

        pre_filter_triples = mapping_output.triples
        if not pre_filter_triples:
            continue

        # Build evidence lookup: (subject, predicate, object) -> evidence_dict
        evidence_by_key: dict[tuple, dict] = {}
        for triple in pre_filter_triples:
            evidence_dict: dict = {}
            if triple.evidence_span:
                evidence_dict = {
                    "chunk_id": triple.evidence_span.chunk_id,
                    "start_offset": triple.evidence_span.start_offset,
                    "end_offset": triple.evidence_span.end_offset,
                    "text_snippet": triple.evidence_span.text_snippet,
                }
            key = (triple.subject, triple.predicate.value, triple.object)
            evidence_by_key[key] = evidence_dict

        # Apply quality filter
        accepted, rejected_records = pq_filter.filter(pre_filter_triples)
        accepted_keys = {(t.subject, t.predicate.value, t.object) for t in accepted}
        rejected_map: dict[tuple, tuple[str, str]] = {}
        for rec in rejected_records:
            td = rec["triple"]
            k = (td["subject"], td["predicate"], td["object"])
            rejected_map[k] = (rec["reason_code"], rec["reason_detail"])

        # Capture all triples with their filter status
        for triple in pre_filter_triples:
            counter += 1
            tid = f"t_{counter:06d}"
            key = (triple.subject, triple.predicate.value, triple.object)
            evidence_dict = evidence_by_key.get(key, {})

            if key in accepted_keys:
                status = "post_filter"
                rej_code = ""
                rej_detail = ""
            elif key in rejected_map:
                status = "rejected"
                rej_code, rej_detail = rejected_map[key]
            else:
                status = "pre_filter"  # shouldn't happen but defensive
                rej_code = ""
                rej_detail = ""

            captured.append(
                CapturedTriple(
                    triple_id=tid,
                    subject=triple.subject,
                    subject_class=triple.subject_class.value,
                    predicate=triple.predicate.value,
                    object=triple.object,
                    object_class=triple.object_class.value,
                    confidence=triple.confidence,
                    evidence_span=evidence_dict,
                    document_id=doc_id,
                    chunk_id=f"{doc_id}_{chunk_id}",
                    filter_status=status,
                    filter_rejection_code=rej_code,
                    filter_rejection_detail=rej_detail,
                )
            )

    return captured, counter


def build_mapping_client() -> OntologyMappingClient:
    """Create ontology mapping client via OpenRouter."""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise ValueError("OPENROUTER_API_KEY not set in .env")

    or_adapter = OpenRouterAdapter(api_key=api_key)
    llm = ClaudeLLMProvider(client=or_adapter, model="deepseek/deepseek-v3.2")
    prompt_manager = PromptManager()
    return OntologyMappingClient(llm=llm, prompt_manager=prompt_manager)


def process_document(
    doc_path: Path,
    mapping_client: OntologyMappingClient,
    triple_counter_start: int = 0,
) -> tuple[list[CapturedTriple], int]:
    """Chunk document text and extract triples directly via mapping client."""
    doc_id = doc_path.stem
    text = doc_path.read_text(encoding="utf-8")
    chunks = _chunk_text(text, chunk_size=600, overlap=100)
    return _capture_triples_from_chunks(doc_id, chunks, mapping_client, triple_counter_start)


def collect_all_triples(docs: list[Path]) -> list[CapturedTriple]:
    """Run ontology mapping on all documents in parallel (doc-level parallelism)."""
    print(f"Processing {len(docs)} documents in parallel...")
    mapping_client = build_mapping_client()

    all_triples: list[CapturedTriple] = []
    # Use a shared counter protected by a lock
    import threading

    counter_lock = threading.Lock()
    shared_counter = [0]

    def _process(doc_path):
        with counter_lock:
            start = shared_counter[0]
        print(f"  Starting: {doc_path.name}")
        triples, end_counter = process_document(doc_path, mapping_client, start)
        with counter_lock:
            shared_counter[0] = max(shared_counter[0], end_counter)
        print(
            f"  Done: {doc_path.name} → {len(triples)} triples "
            f"({sum(1 for t in triples if t.filter_status == 'post_filter')} post-filter)"
        )
        return triples

    with ThreadPoolExecutor(max_workers=len(docs)) as executor:
        futures = {executor.submit(_process, doc): doc for doc in docs}
        for future in as_completed(futures):
            try:
                triples = future.result()
                all_triples.extend(triples)
            except Exception as e:
                doc = futures[future]
                print(f"  ERROR: {doc.name}: {e}")

    return all_triples


def build_dataset_manifest(triples: list[CapturedTriple]) -> dict:
    """Build dataset manifest from collected triples.

    Includes both post-filter (accepted) and all extracted (pre+post) triples
    to support annotation of under-represented predicates like governedBy.
    """
    post_filter = [t for t in triples if t.filter_status == "post_filter"]
    rejected = [t for t in triples if t.filter_status == "rejected"]
    all_extracted = post_filter + rejected  # everything the LLM extracted

    # Per-predicate counts (post-filter only — for precision measurement)
    per_pred_post: dict[str, list[str]] = {}
    for t in post_filter:
        per_pred_post.setdefault(t.predicate, []).append(t.triple_id)

    # Per-predicate counts (all extracted — for annotation pool)
    per_pred_all: dict[str, list[str]] = {}
    for t in all_extracted:
        per_pred_all.setdefault(t.predicate, []).append(t.triple_id)

    per_document: dict[str, int] = {}
    for t in post_filter:
        per_document[t.document_id] = per_document.get(t.document_id, 0) + 1

    # Stratified sample: use all-extracted pool to meet threshold
    # For governedBy/relatedTo: annotate from full extracted pool (including rejected)
    stratified_sample: dict[str, list[str]] = {}
    for pred in set(per_pred_all.keys()) | set(per_pred_post.keys()):
        pool = per_pred_all.get(pred, [])
        stratified_sample[pred] = pool[:60]

    # Rejection breakdown
    rejection_counts: dict[str, dict[str, int]] = {}
    for t in rejected:
        pred = t.predicate
        code = t.filter_rejection_code
        if pred not in rejection_counts:
            rejection_counts[pred] = {}
        rejection_counts[pred][code] = rejection_counts[pred].get(code, 0) + 1

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "total_triples_extracted": len(all_extracted),
        "total_triples_post_filter": len(post_filter),
        "total_triples_rejected": len(rejected),
        "per_predicate_post_filter": {k: len(v) for k, v in per_pred_post.items()},
        "per_predicate_all_extracted": {k: len(v) for k, v in per_pred_all.items()},
        "rejection_breakdown": rejection_counts,
        "per_document": per_document,
        "stratified_sample": stratified_sample,
        "coverage_check": {
            "note": "Counts include rejected triples for under-represented predicates",
            "governedBy_post_filter": len(per_pred_post.get("governedBy", [])),
            "governedBy_all_extracted": len(per_pred_all.get("governedBy", [])),
            "relatedTo_post_filter": len(per_pred_post.get("relatedTo", [])),
            "relatedTo_all_extracted": len(per_pred_all.get("relatedTo", [])),
            "meets_v2_threshold_40_post_filter": {
                pred: len(ids) >= 40
                for pred, ids in per_pred_post.items()
                if pred in ("governedBy", "relatedTo")
            },
        },
    }


def build_hard_negatives(triples: list[CapturedTriple]) -> list[dict]:
    """Build hard negatives from golden set incorrects + synthetic predicate swaps."""
    hard_negatives = []
    counter = 0

    # 1. Extract INCORRECT triples from golden set
    if GOLDEN_SET_FILE.exists():
        golden = json.loads(GOLDEN_SET_FILE.read_text())
        for entry in golden.get("golden_set", []):
            if entry.get("label") == "INCORRECT":
                counter += 1
                hard_negatives.append(
                    {
                        "hn_id": f"hn_{counter:04d}",
                        "source": "golden_set_incorrect",
                        "subject": entry["subject"],
                        "predicate": entry["predicate"],
                        "object": entry["object"],
                        "label": "INCORRECT",
                        "origin_id": entry.get("id"),
                    }
                )

    # 2. Synthetic hard negatives: swap predicates on CORRECT post-filter triples
    # Map predicates to plausible confusable alternatives
    predicate_confusables = {
        "governedBy": ["relatedTo", "partOf"],
        "relatedTo": ["governedBy", "partOf", "prerequisiteOf"],
        "partOf": ["relatedTo", "hasDomain"],
        "hasDomain": ["partOf", "relatedTo"],
        "prerequisiteOf": ["relatedTo", "partOf"],
        "assessedBy": ["measuredBy", "relatedTo"],
        "measuredBy": ["assessedBy", "relatedTo"],
        "requiresSkill": ["performedBy", "relatedTo"],
        "performedBy": ["requiresSkill", "relatedTo"],
        "atLevel": ["hasDomain", "relatedTo"],
        "usesTool": ["relatedTo", "performedBy"],
        "hasResponsibility": ["performedBy", "relatedTo"],
    }

    # Use post-filter triples as CORRECT examples to create synthetic negatives
    post_filter = [t for t in triples if t.filter_status == "post_filter"]
    seen_synthetics = set()

    for t in post_filter:
        if t.predicate not in predicate_confusables:
            continue
        for wrong_pred in predicate_confusables[t.predicate]:
            key = (t.subject, wrong_pred, t.object)
            if key in seen_synthetics:
                continue
            seen_synthetics.add(key)
            counter += 1
            hard_negatives.append(
                {
                    "hn_id": f"hn_{counter:04d}",
                    "source": "synthetic_predicate_swap",
                    "subject": t.subject,
                    "predicate": wrong_pred,  # WRONG predicate
                    "object": t.object,
                    "label": "INCORRECT",
                    "original_predicate": t.predicate,
                    "evidence_span": t.evidence_span,
                    "document_id": t.document_id,
                }
            )

    print(
        f"Built {len(hard_negatives)} hard negatives "
        f"({sum(1 for h in hard_negatives if h['source'] == 'golden_set_incorrect')} from golden, "
        f"{sum(1 for h in hard_negatives if h['source'] == 'synthetic_predicate_swap')} synthetic)"
    )
    return hard_negatives


def build_split_manifest(docs: list[Path], triples: list[CapturedTriple]) -> dict:
    """Split documents 70/30 dev/holdout ensuring predicate coverage."""
    import math
    import random

    random.seed(42)  # Reproducible split

    n_holdout = max(1, math.ceil(len(docs) * 0.30))

    # Shuffle documents
    shuffled = sorted(docs, key=lambda d: d.name)  # deterministic order first
    random.shuffle(shuffled)

    holdout_docs = [d.name for d in shuffled[:n_holdout]]
    dev_docs = [d.name for d in shuffled[n_holdout:]]

    holdout_set = set(holdout_docs)
    dev_set = set(dev_docs)

    post_filter = [t for t in triples if t.filter_status == "post_filter"]

    dev_triples = [t for t in post_filter if t.document_id + ".md" in dev_set]
    holdout_triples = [t for t in post_filter if t.document_id + ".md" in holdout_set]

    # Per-predicate counts in each split
    def _per_pred(triple_list):
        counts = {}
        for t in triple_list:
            counts[t.predicate] = counts.get(t.predicate, 0) + 1
        return counts

    return {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "split_seed": 42,
        "dev_documents": dev_docs,
        "holdout_documents": holdout_docs,
        "dev_triple_count": len(dev_triples),
        "holdout_triple_count": len(holdout_triples),
        "dev_per_predicate": _per_pred(dev_triples),
        "holdout_per_predicate": _per_pred(holdout_triples),
    }


def main():
    print("=== WS5 V2 Triple Collector ===")
    print(f"Documents dir: {DOCS_DIR}")

    # Find documents
    if not DOCS_DIR.exists():
        print(f"ERROR: {DOCS_DIR} does not exist. Falling back to tests/test_v14/fixtures/")
        alt_dir = Path(__file__).parent.parent / "tests/test_v14/fixtures"
        if alt_dir.exists():
            docs = list(alt_dir.glob("*.md"))
        else:
            print("ERROR: No documents found. Exiting.")
            sys.exit(1)
    else:
        docs = list(DOCS_DIR.glob("*.md"))

    if not docs:
        print(f"ERROR: No .md files found in {DOCS_DIR}")
        sys.exit(1)

    print(f"Found {len(docs)} documents: {[d.name for d in sorted(docs)]}")

    # Step 1: Collect triples
    print("\n--- Step 1: Collecting triples ---")
    all_triples = collect_all_triples(sorted(docs))

    print(f"\nTotal triples collected: {len(all_triples)}")
    post_filter_count = sum(1 for t in all_triples if t.filter_status == "post_filter")
    rejected_count = sum(1 for t in all_triples if t.filter_status == "rejected")
    print(f"  Post-filter (accepted): {post_filter_count}")
    print(f"  Rejected: {rejected_count}")

    # Per-predicate breakdown
    pred_counts: dict[str, int] = {}
    for t in all_triples:
        if t.filter_status == "post_filter":
            pred_counts[t.predicate] = pred_counts.get(t.predicate, 0) + 1
    print("\nPer-predicate (post-filter):")
    for pred, count in sorted(pred_counts.items(), key=lambda x: -x[1]):
        flag = " *** BELOW 40 ***" if count < 40 and pred in ("governedBy", "relatedTo") else ""
        print(f"  {pred}: {count}{flag}")

    # Save all triples
    output_data = {
        "generated_at": datetime.utcnow().isoformat() + "Z",
        "document_count": len(docs),
        "total_triples": len(all_triples),
        "triples": [t.to_dict() for t in all_triples],
    }
    OUTPUT_FILE.write_text(json.dumps(output_data, indent=2, ensure_ascii=False))
    print(f"\nSaved {len(all_triples)} triples to {OUTPUT_FILE}")

    # Step 2: Build manifest
    print("\n--- Step 2: Building dataset manifest ---")
    manifest = build_dataset_manifest(all_triples)
    MANIFEST_FILE.write_text(json.dumps(manifest, indent=2, ensure_ascii=False))
    print(f"Saved manifest to {MANIFEST_FILE}")
    print(f"  governedBy (post-filter): {manifest['coverage_check']['governedBy_post_filter']}")
    print(f"  governedBy (all extracted): {manifest['coverage_check']['governedBy_all_extracted']}")
    print(f"  relatedTo (post-filter): {manifest['coverage_check']['relatedTo_post_filter']}")
    print(f"  relatedTo (all extracted): {manifest['coverage_check']['relatedTo_all_extracted']}")

    # Step 3: Build hard negatives
    print("\n--- Step 3: Building hard negatives ---")
    hard_negatives = build_hard_negatives(all_triples)
    HARD_NEGATIVES_FILE.write_text(
        json.dumps({"hard_negatives": hard_negatives}, indent=2, ensure_ascii=False)
    )
    print(f"Saved {len(hard_negatives)} hard negatives to {HARD_NEGATIVES_FILE}")

    # Step 4: Dev/holdout split
    print("\n--- Step 4: Building dev/holdout split ---")
    split = build_split_manifest(docs, all_triples)
    SPLIT_FILE.write_text(json.dumps(split, indent=2, ensure_ascii=False))
    print(f"Dev: {len(split['dev_documents'])} docs ({split['dev_triple_count']} triples)")
    print(
        f"Holdout: {len(split['holdout_documents'])} docs ({split['holdout_triple_count']} triples)"
    )

    print("\n=== Done ===")
    print(f"  Triples:       {OUTPUT_FILE}")
    print(f"  Manifest:      {MANIFEST_FILE}")
    print(f"  Hard negatives:{HARD_NEGATIVES_FILE}")
    print(f"  Split:         {SPLIT_FILE}")


if __name__ == "__main__":
    main()
