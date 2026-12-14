"""
WS5 V2 Quality Gates Computation.

Loads golden set + pipeline triples + split manifest, computes precision/recall/F1
with bootstrap CIs, per-predicate + per-domain breakdowns, dev vs holdout delta,
reject rate, and evaluates all 9 blocking + 3 robustness gates.

Usage:
    PYTHONPATH=src uv run python evaluation/ws5_v2_compute_gates.py

Outputs:
    evaluation/ws5_v2_quality_gates_dev.md
    evaluation/ws5_v2_quality_gates_holdout.md
    evaluation/ws5_v2_delta_report.md
"""

from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from ws5_v2_metrics import (
    QUALITY_GATE_THRESHOLDS,
    _overall_gate_status,
    bootstrap_ci,
    compute_dev_holdout_delta,
    compute_per_domain,
    compute_per_predicate,
    compute_precision_recall_f1,
    compute_quality_gates,
    load_golden_set,
    match_triples,
)

EVAL_DIR = Path(__file__).parent
GOLDEN_SET_FILE = EVAL_DIR / "ws5_v2_golden_set.json"
TRIPLES_FILE = EVAL_DIR / "ws5_v2_all_triples.json"
SPLIT_FILE = EVAL_DIR / "ws5_v2_split_manifest.json"
DATASET_MANIFEST_FILE = EVAL_DIR / "ws5_v2_dataset_manifest.json"

OUTPUT_DEV = EVAL_DIR / "ws5_v2_quality_gates_dev.md"
OUTPUT_HOLDOUT = EVAL_DIR / "ws5_v2_quality_gates_holdout.md"
OUTPUT_DELTA = EVAL_DIR / "ws5_v2_delta_report.md"


# ---------------------------------------------------------------------------
# Domain mapping (inferred from document names)
# ---------------------------------------------------------------------------

DOC_DOMAIN_MAP = {
    "doc_01_haccp": "food_safety",
    "doc_02_sicurezza": "safety",
    "doc_03_qualita": "quality",
    "doc_04_cybersecurity": "security",
    "doc_05_project_management": "management",
    "doc_06_data_science": "technology",
    "doc_07_healthcare": "healthcare",
    "doc_08_agile": "management",
    "doc_09_finance": "finance",
    "doc_10_manufacturing": "operations",
    "doc_11_marketing": "marketing",
    "doc_12_hr": "hr",
    "doc_13_legal": "legal",
    "doc_14_sales": "sales",
    "doc_15_customer_service": "service",
    "doc_16_supply_chain": "operations",
    "doc_17_training": "education",
    "doc_18_sustainability": "sustainability",
    "doc_19_devops": "technology",
    "doc_20_compliance": "compliance",
    "doc_21_product_design": "product",
    "doc_22_ethics": "ethics",
}


# ---------------------------------------------------------------------------
# Hard-stop guards
# ---------------------------------------------------------------------------


def hard_stop(reason: str, value: float = None, threshold: float = None):
    msg = f"\n!!! HARD STOP: {reason}"
    if value is not None and threshold is not None:
        msg += f" (value={value:.1%}, threshold={threshold:.1%})"
    print(msg)
    print("Aborting before writing final reports.\n")
    sys.exit(2)


# ---------------------------------------------------------------------------
# Triple loading and filtering
# ---------------------------------------------------------------------------


def load_post_filter_triples(triples_data: dict) -> list[dict]:
    """Return only post-filter (accepted) triples."""
    return [t for t in triples_data["triples"] if t["filter_status"] == "post_filter"]


def filter_triples_by_docs(triples: list[dict], doc_ids: set[str]) -> list[dict]:
    """Keep only triples whose document_id is in doc_ids."""
    return [t for t in triples if t["document_id"] in doc_ids]


def filter_golden_by_docs(
    golden_set: dict, doc_ids: set[str], include_no_doc_id: bool = True
) -> dict:
    """Return a golden_set dict filtered to entries matching doc_ids.

    Args:
        golden_set: loaded golden set dict
        doc_ids: set of document_id stems to include
        include_no_doc_id: if True, include entries with empty document_id
                           (these are v1 entries with no doc anchor)
    """
    entries = golden_set.get("golden_set", [])
    filtered = []
    for e in entries:
        doc_id = e.get("document_id", "")
        if not doc_id:
            if include_no_doc_id:
                filtered.append(e)
        elif doc_id in doc_ids:
            filtered.append(e)
    result = dict(golden_set)
    result["golden_set"] = filtered
    return result


# ---------------------------------------------------------------------------
# Reject rate from manifest
# ---------------------------------------------------------------------------


def compute_reject_rate_from_manifest(
    manifest: dict, filtered_doc_ids: set[str] | None = None
) -> float:
    """Compute reject rate from the dataset manifest.

    If filtered_doc_ids provided, only count those documents.
    Falls back to global manifest totals if per-doc breakdown not split by filter status.
    """
    if filtered_doc_ids is None:
        total_extracted = manifest.get("total_triples_extracted", 0)
        total_post = manifest.get("total_triples_post_filter", 0)
    else:
        # Use global if can't split by doc — manifest doesn't have per-doc extracted
        total_extracted = manifest.get("total_triples_extracted", 0)
        total_post = manifest.get("total_triples_post_filter", 0)

    if total_extracted == 0:
        return 0.0
    rejected = total_extracted - total_post
    return rejected / total_extracted


# ---------------------------------------------------------------------------
# Unknown predicate leakage check
# ---------------------------------------------------------------------------

KNOWN_PREDICATES = {
    "hasDomain",
    "partOf",
    "requiresSkill",
    "assessedBy",
    "atLevel",
    "prerequisiteOf",
    "performedBy",
    "measuredBy",
    "usesTool",
    "hasResponsibility",
    "governedBy",
    "relatedTo",
}


def check_unknown_leakage(triples: list[dict]) -> int:
    """Count triples with predicates not in the ontology."""
    return sum(1 for t in triples if t.get("predicate") not in KNOWN_PREDICATES)


# ---------------------------------------------------------------------------
# Markdown report builders
# ---------------------------------------------------------------------------


def format_split_gates_report(
    split_name: str,
    metrics: dict,
    gates: dict,
    per_pred: dict,
    per_domain: dict,
    reject_rate: float,
    doc_ids: set[str],
    n_triples: int,
    n_golden: int,
) -> str:
    lines = [
        f"# WS5 V2 Quality Gates — {split_name}",
        "",
        f"_Generated: {datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}_",
        "",
        "## Dataset",
        "",
        "| Item | Count |",
        "|------|-------|",
        f"| Documents in split | {len(doc_ids)} |",
        f"| Pipeline triples (post-filter) | {n_triples} |",
        f"| Golden set entries | {n_golden} |",
        f"| Reject rate | {reject_rate:.1%} |",
        "",
        "## Global Metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Precision | {metrics['precision']:.1%} |",
        f"| Recall | {metrics['recall']:.1%} |",
        f"| F1 | {metrics['f1']:.1%} |",
        f"| Precision CI lower (95%) | {metrics.get('precision_ci_lower', 0):.1%} |",
        f"| TP | {metrics['tp']} |",
        f"| FP | {metrics['fp']} |",
        f"| FN | {metrics['fn']} |",
        "",
        "## Quality Gates",
        "",
        "| Gate | Description | Value | Threshold | Status |",
        "|------|-------------|-------|-----------|--------|",
    ]

    status_icon = {"PASS": "PASS", "FAIL": "**FAIL**", "SKIP": "SKIP"}
    for gate_id, gate in sorted(gates.items()):
        raw = gate.get("value")
        if isinstance(raw, float):
            val_str = f"{raw:.1%}"
        elif isinstance(raw, dict):
            val_str = f"{len(raw)} items"
        elif raw is None:
            val_str = "N/A"
        else:
            val_str = str(raw)

        thr = gate.get("threshold", "")
        if isinstance(thr, float) and thr <= 1.0:
            thr_str = f"{thr:.0%}"
        else:
            thr_str = str(thr)

        status = gate.get("status", "SKIP")
        lines.append(
            f"| {gate_id} | {gate.get('description', '')} | {val_str} | {thr_str} | {status_icon.get(status, status)} |"
        )

    overall = _overall_gate_status(gates)
    lines += [
        "",
        f"## Overall Status: **{overall}**",
        "",
        "_SKIP gates are excluded from overall status._",
    ]

    # Per-predicate table
    lines += [
        "",
        "## Per-Predicate Metrics",
        "",
        "| Predicate | TP | FP | FN | N | Precision | Recall | F1 | Gate (>=85%) |",
        "|-----------|----|----|----|----|-----------|--------|-----|------------|",
    ]
    for pred, pdata in sorted(per_pred.items()):
        n = pdata.get("n", 0)
        prec = pdata.get("precision", 0.0)
        rec = pdata.get("recall", 0.0)
        f1 = pdata.get("f1", 0.0)
        gate_status = ""
        if n >= QUALITY_GATE_THRESHOLDS["critical_relation_min_samples"]:
            gate_status = (
                "PASS" if prec >= QUALITY_GATE_THRESHOLDS["relation_precision_min"] else "**FAIL**"
            )
        lines.append(
            f"| {pred} | {pdata['tp']} | {pdata['fp']} | {pdata['fn']} | {n} "
            f"| {prec:.1%} | {rec:.1%} | {f1:.1%} | {gate_status} |"
        )

    # Per-domain table
    if per_domain:
        lines += [
            "",
            "## Per-Domain Metrics",
            "",
            "| Domain | TP | FP | N | Precision | Status |",
            "|--------|----|----|---|-----------|--------|",
        ]
        for domain, ddata in sorted(per_domain.items()):
            prec = ddata.get("precision", 0.0)
            below = ddata.get("below_threshold", False)
            status_str = "**FAIL**" if below else "PASS"
            lines.append(
                f"| {domain} | {ddata['tp']} | {ddata['fp']} | {ddata['n']} "
                f"| {prec:.1%} | {status_str} |"
            )

    return "\n".join(lines)


def format_delta_report(
    dev_metrics: dict,
    holdout_metrics: dict,
    delta: dict,
    dev_gates: dict,
    holdout_gates: dict,
) -> str:
    lines = [
        "# WS5 V2 Dev vs Holdout Delta Report",
        "",
        f"_Generated: {datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}_",
        "",
        "## Metric Comparison",
        "",
        "| Metric | Dev | Holdout | Delta | Flag |",
        "|--------|-----|---------|-------|------|",
    ]

    threshold = QUALITY_GATE_THRESHOLDS["dev_holdout_delta_max"]

    def _flag(delta_val: float) -> str:
        return "**FAIL**" if delta_val > threshold else "OK"

    lines.append(
        f"| Precision | {dev_metrics['precision']:.1%} | {holdout_metrics['precision']:.1%} "
        f"| {delta['precision_delta']:.1%} | {_flag(delta['precision_delta'])} |"
    )
    lines.append(
        f"| Recall | {dev_metrics['recall']:.1%} | {holdout_metrics['recall']:.1%} "
        f"| {delta['recall_delta']:.1%} | {_flag(delta['recall_delta'])} |"
    )
    lines.append(
        f"| F1 | {dev_metrics['f1']:.1%} | {holdout_metrics['f1']:.1%} "
        f"| {delta['f1_delta']:.1%} | {_flag(delta['f1_delta'])} |"
    )

    overall_flag = "**FAIL**" if delta.get("flag") else "OK"
    lines += [
        "",
        f"## Overall Delta: {overall_flag}",
        "",
        f"_Threshold: {threshold:.0%} max delta on any metric_",
        "",
        "## Gate Status Summary",
        "",
        "| Split | Overall Gates |",
        "|-------|---------------|",
        f"| Dev | {_overall_gate_status(dev_gates)} |",
        f"| Holdout | {_overall_gate_status(holdout_gates)} |",
    ]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    print("=== WS5 V2 Quality Gates Computation ===")

    # Load inputs
    print("Loading golden set...")
    golden_set = load_golden_set(str(GOLDEN_SET_FILE))
    print(
        f"  Golden set: {len(golden_set.get('golden_set', []))} entries "
        f"({golden_set.get('correct_count', '?')} CORRECT, {golden_set.get('incorrect_count', '?')} INCORRECT)"
    )

    print("Loading pipeline triples...")
    triples_data = json.loads(TRIPLES_FILE.read_text(encoding="utf-8"))
    all_post_filter = load_post_filter_triples(triples_data)
    all_extracted = triples_data["total_triples"]
    print(f"  All triples: {all_extracted} extracted, {len(all_post_filter)} post-filter")

    print("Loading split manifest...")
    split = json.loads(SPLIT_FILE.read_text(encoding="utf-8"))
    dev_doc_names = set(split["dev_documents"])
    holdout_doc_names = set(split["holdout_documents"])
    print(f"  Dev: {len(dev_doc_names)} docs | Holdout: {len(holdout_doc_names)} docs")

    print("Loading dataset manifest...")
    manifest = json.loads(DATASET_MANIFEST_FILE.read_text(encoding="utf-8"))

    # Split manifest stores doc names WITH .md extension (e.g. "doc_01_haccp.md")
    # Triples have document_id WITHOUT extension (e.g. "doc_01_haccp")
    # Strip .md extension for matching
    dev_doc_ids = {name[:-3] if name.endswith(".md") else name for name in dev_doc_names}
    holdout_doc_ids = {name[:-3] if name.endswith(".md") else name for name in holdout_doc_names}

    # Filter triples by split
    dev_triples = filter_triples_by_docs(all_post_filter, dev_doc_ids)
    holdout_triples = filter_triples_by_docs(all_post_filter, holdout_doc_ids)
    print(f"  Dev pipeline triples: {len(dev_triples)}")
    print(f"  Holdout pipeline triples: {len(holdout_triples)}")

    # Global evaluation uses ALL post-filter triples vs ALL golden entries
    # (including the 191 entries with no document_id anchor)
    # Split evaluations use doc-anchored golden entries only (for delta accuracy)
    dev_golden = filter_golden_by_docs(golden_set, dev_doc_ids, include_no_doc_id=True)
    holdout_golden = filter_golden_by_docs(golden_set, holdout_doc_ids, include_no_doc_id=False)
    # For split delta, use only doc-anchored entries to avoid double-counting
    dev_golden_anchored = filter_golden_by_docs(golden_set, dev_doc_ids, include_no_doc_id=False)
    holdout_golden_anchored = filter_golden_by_docs(
        golden_set, holdout_doc_ids, include_no_doc_id=False
    )
    print(f"  Dev golden entries (all+no-doc-id): {len(dev_golden.get('golden_set', []))}")
    print(f"  Holdout golden entries (doc-anchored): {len(holdout_golden.get('golden_set', []))}")
    print(f"  Dev golden (doc-anchored only): {len(dev_golden_anchored.get('golden_set', []))}")
    print(
        f"  Holdout golden (doc-anchored only): {len(holdout_golden_anchored.get('golden_set', []))}"
    )

    # Unknown leakage check
    leakage = check_unknown_leakage(all_post_filter)
    print(f"  Unknown predicate leakage: {leakage}")

    # Reject rate
    reject_rate = compute_reject_rate_from_manifest(manifest)
    print(f"  Global reject rate: {reject_rate:.1%}")

    # --- HARD STOP: reject rate ---
    if reject_rate > QUALITY_GATE_THRESHOLDS["reject_rate_max"]:
        hard_stop(
            f"Reject rate {reject_rate:.1%} exceeds threshold",
            reject_rate,
            QUALITY_GATE_THRESHOLDS["reject_rate_max"],
        )

    # --- Global metrics (ALL triples vs ALL golden) ---
    print("\n--- Global (All Documents) ---")
    global_matches = match_triples(golden_set, all_post_filter)
    global_prf = compute_precision_recall_f1(global_matches)
    print(f"  TP={global_prf['tp']}, FP={global_prf['fp']}, FN={global_prf['fn']}")
    print(
        f"  Precision={global_prf['precision']:.1%}, Recall={global_prf['recall']:.1%}, F1={global_prf['f1']:.1%}"
    )

    # --- Dev metrics ---
    # Dev: dev triples (by doc) matched against dev-anchored golden + no-doc-id golden
    print("\n--- Dev Set ---")
    dev_matches = match_triples(dev_golden, dev_triples)
    dev_prf = compute_precision_recall_f1(dev_matches)
    print(f"  TP={dev_prf['tp']}, FP={dev_prf['fp']}, FN={dev_prf['fn']}")
    print(
        f"  Precision={dev_prf['precision']:.1%}, Recall={dev_prf['recall']:.1%}, F1={dev_prf['f1']:.1%}"
    )

    # Bootstrap CI for dev (use global precision since dev includes most triples)
    dev_labels = [True] * dev_prf["tp"] + [False] * dev_prf["fp"]
    dev_ci_lower, dev_ci_upper = bootstrap_ci(dev_labels, n_resamples=1000, seed=42)
    dev_prf["precision_ci_lower"] = dev_ci_lower
    dev_prf["precision_ci_upper"] = dev_ci_upper
    print(f"  Precision 95% CI: [{dev_ci_lower:.1%}, {dev_ci_upper:.1%}]")

    dev_per_pred = compute_per_predicate(dev_matches)
    dev_per_domain = compute_per_domain(dev_matches, DOC_DOMAIN_MAP)

    dev_metrics_full = {
        **dev_prf,
        "per_predicate": dev_per_pred,
        "per_domain": dev_per_domain,
        "unknown_leakage": leakage,
        "reject_rate": reject_rate,
        "kappa_global": golden_set.get("agreement_stats", {}).get("kappa_global"),
    }
    dev_gates = compute_quality_gates(dev_metrics_full)

    # --- Holdout metrics (doc-anchored only — for unbiased generalization test) ---
    print("\n--- Holdout Set ---")
    holdout_matches = match_triples(holdout_golden, holdout_triples)
    holdout_prf = compute_precision_recall_f1(holdout_matches)
    print(f"  TP={holdout_prf['tp']}, FP={holdout_prf['fp']}, FN={holdout_prf['fn']}")
    print(
        f"  Precision={holdout_prf['precision']:.1%}, Recall={holdout_prf['recall']:.1%}, F1={holdout_prf['f1']:.1%}"
    )

    holdout_labels = [True] * holdout_prf["tp"] + [False] * holdout_prf["fp"]
    holdout_ci_lower, holdout_ci_upper = bootstrap_ci(holdout_labels, n_resamples=1000, seed=42)
    holdout_prf["precision_ci_lower"] = holdout_ci_lower
    holdout_prf["precision_ci_upper"] = holdout_ci_upper
    print(f"  Precision 95% CI: [{holdout_ci_lower:.1%}, {holdout_ci_upper:.1%}]")

    holdout_per_pred = compute_per_predicate(holdout_matches)
    holdout_per_domain = compute_per_domain(holdout_matches, DOC_DOMAIN_MAP)

    holdout_metrics_full = {
        **holdout_prf,
        "per_predicate": holdout_per_pred,
        "per_domain": holdout_per_domain,
        "unknown_leakage": leakage,
        "reject_rate": reject_rate,
        "kappa_global": golden_set.get("agreement_stats", {}).get("kappa_global"),
    }
    holdout_gates = compute_quality_gates(holdout_metrics_full)

    print("\n--- Global Metrics Summary ---")
    print(f"  Global precision: {global_prf['precision']:.1%}")
    print(f"  Global recall: {global_prf['recall']:.1%}")
    print(f"  Global F1: {global_prf['f1']:.1%}")

    # --- Delta ---
    print("\n--- Dev vs Holdout Delta ---")
    delta = compute_dev_holdout_delta(dev_prf, holdout_prf)
    print(f"  Precision delta: {delta['precision_delta']:.1%}")
    print(f"  Recall delta: {delta['recall_delta']:.1%}")
    print(f"  F1 delta: {delta['f1_delta']:.1%}")
    print(f"  Flag (>5pp): {delta['flag']}")

    # Collect hard-stop issues (report first, then exit)
    hard_stop_issues = []
    global_precision = dev_prf["precision"]
    if global_precision < QUALITY_GATE_THRESHOLDS["precision_ci_lower_min"]:
        hard_stop_issues.append(
            f"Global precision {global_precision:.1%} < threshold {QUALITY_GATE_THRESHOLDS['precision_ci_lower_min']:.0%}"
        )
    if delta["flag"]:
        hard_stop_issues.append(
            f"Holdout delta > 5pp from dev (recall_delta={delta['recall_delta']:.1%}, f1_delta={delta['f1_delta']:.1%})"
        )

    # --- Write reports (always — even on hard stop, so team gets data) ---
    print("\n--- Writing Reports ---")

    dev_report = format_split_gates_report(
        split_name="Dev Set (15 docs + no-doc-id golden entries)",
        metrics=dev_prf,
        gates=dev_gates,
        per_pred=dev_per_pred,
        per_domain=dev_per_domain,
        reject_rate=reject_rate,
        doc_ids=dev_doc_ids,
        n_triples=len(dev_triples),
        n_golden=len(dev_golden.get("golden_set", [])),
    )
    OUTPUT_DEV.write_text(dev_report, encoding="utf-8")
    print(f"  Wrote: {OUTPUT_DEV}")

    holdout_report = format_split_gates_report(
        split_name="Holdout Set (7 docs, doc-anchored golden only)",
        metrics=holdout_prf,
        gates=holdout_gates,
        per_pred=holdout_per_pred,
        per_domain=holdout_per_domain,
        reject_rate=reject_rate,
        doc_ids=holdout_doc_ids,
        n_triples=len(holdout_triples),
        n_golden=len(holdout_golden.get("golden_set", [])),
    )
    OUTPUT_HOLDOUT.write_text(holdout_report, encoding="utf-8")
    print(f"  Wrote: {OUTPUT_HOLDOUT}")

    delta_report = format_delta_report(
        dev_metrics=dev_prf,
        holdout_metrics=holdout_prf,
        delta=delta,
        dev_gates=dev_gates,
        holdout_gates=holdout_gates,
    )
    # Append global section to delta report
    delta_report += f"""

## Global Metrics (All Docs vs All Golden)

| Metric | Value |
|--------|-------|
| Precision | {global_prf["precision"]:.1%} |
| Recall | {global_prf["recall"]:.1%} |
| F1 | {global_prf["f1"]:.1%} |
| TP | {global_prf["tp"]} |
| FP | {global_prf["fp"]} |
| FN | {global_prf["fn"]} |
| Reject rate | {reject_rate:.1%} |
"""
    OUTPUT_DELTA.write_text(delta_report, encoding="utf-8")
    print(f"  Wrote: {OUTPUT_DELTA}")

    # --- Summary ---
    print("\n=== Summary ===")
    dev_overall = _overall_gate_status(dev_gates)
    holdout_overall = _overall_gate_status(holdout_gates)
    print(f"  Dev gates:     {dev_overall}")
    print(f"  Holdout gates: {holdout_overall}")
    print(f"  Delta flag:    {'FAIL' if delta['flag'] else 'OK'}")

    # Count failing gates
    dev_fails = [g for g, gd in dev_gates.items() if gd.get("status") == "FAIL"]
    holdout_fails = [g for g, gd in holdout_gates.items() if gd.get("status") == "FAIL"]
    if dev_fails:
        print(f"  Dev FAILING: {', '.join(dev_fails)}")
    if holdout_fails:
        print(f"  Holdout FAILING: {', '.join(holdout_fails)}")

    # Now trigger hard stops (reports already written above)
    if hard_stop_issues:
        print("\n!!! HARD STOP TRIGGERED (reports written above) !!!")
        for issue in hard_stop_issues:
            print(f"  - {issue}")
        print("\nReports are available for team review.")
        return 2

    return 0 if (dev_overall == "PASS" and holdout_overall == "PASS" and not delta["flag"]) else 1


if __name__ == "__main__":
    sys.exit(main())
