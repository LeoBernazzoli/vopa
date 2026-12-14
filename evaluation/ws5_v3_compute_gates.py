"""
WS5 V3 Quality Gates Computation.

Loads golden set + pipeline triples + split manifest, computes precision/recall/F1
with bootstrap CIs, per-predicate + per-domain breakdowns, dev vs holdout delta,
reject rate, and evaluates all quality gates.

V3 additions over V2:
- Holdout expanded from 7 to 15 docs (doc_23 through doc_30 added)
- V3-specific recall checks: performedBy TP > 0 on dev, relatedTo TP > 0 on dev
- Stricter global precision gate: >= 93% (V2 was >= 90%)
- Per-predicate precision gate >= 85% for performedBy and relatedTo specifically

Usage:
    PYTHONPATH=src uv run python evaluation/ws5_v3_compute_gates.py

Outputs:
    evaluation/ws5_v3_quality_gates_dev.md
    evaluation/ws5_v3_quality_gates_holdout.md
    evaluation/ws5_v3_delta_report.md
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
    bootstrap_ci,
    compute_dev_holdout_delta,
    compute_per_domain,
    compute_per_predicate,
    compute_precision_recall_f1,
    load_golden_set,
    match_triples,
)

EVAL_DIR = Path(__file__).parent
GOLDEN_SET_FILE = EVAL_DIR / "ws5_v3_golden_set.json"
TRIPLES_FILE = EVAL_DIR / "ws5_v3_all_triples.json"
SPLIT_FILE = EVAL_DIR / "ws5_v3_split_manifest.json"
DATASET_MANIFEST_FILE = EVAL_DIR / "ws5_v3_dataset_manifest.json"

OUTPUT_DEV = EVAL_DIR / "ws5_v3_quality_gates_dev.md"
OUTPUT_HOLDOUT = EVAL_DIR / "ws5_v3_quality_gates_holdout.md"
OUTPUT_DELTA = EVAL_DIR / "ws5_v3_delta_report.md"

# ---------------------------------------------------------------------------
# V3 gate thresholds (overrides/additions to V2 defaults)
# ---------------------------------------------------------------------------

V3_GATE_THRESHOLDS = {
    **QUALITY_GATE_THRESHOLDS,
    "precision_min": 0.93,  # V3: stricter global precision >= 93%
    "performedby_precision_min": 0.85,
    "relatedto_precision_min": 0.85,
    "reject_rate_max": 0.30,
}

# ---------------------------------------------------------------------------
# Domain mapping (extended for V3 docs doc_23 through doc_30)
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
    # V3 new holdout docs
    "doc_23_retail": "retail",
    "doc_24_logistics": "operations",
    "doc_25_pharma": "healthcare",
    "doc_26_education": "education",
    "doc_27_hospitality": "service",
    "doc_28_construction": "operations",
    "doc_29_banking": "finance",
    "doc_30_it_governance": "technology",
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
                           (these are v1/v2 entries with no doc anchor)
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
    """Compute reject rate from the dataset manifest."""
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
# V3-specific recall gate checks
# ---------------------------------------------------------------------------


def check_v3_recall_gates(per_pred_dev: dict) -> dict[str, dict]:
    """Check V3-specific recall gates: performedBy and relatedTo must have TP > 0 on dev."""
    gates = {}

    performed_by = per_pred_dev.get("performedBy", {})
    performed_by_tp = performed_by.get("tp", 0)
    performed_by_n = performed_by.get("n", 0)
    performed_by_prec = performed_by.get("precision", 0.0)

    gates["V3_G1_performedBy_recall"] = {
        "description": "performedBy TP > 0 on dev (recall recovery)",
        "value": performed_by_tp,
        "threshold": 1,
        "status": "PASS" if performed_by_tp > 0 else "FAIL",
    }

    if performed_by_n >= V3_GATE_THRESHOLDS["critical_relation_min_samples"]:
        gates["V3_G2_performedBy_precision"] = {
            "description": "performedBy precision >= 85% (n >= 8)",
            "value": performed_by_prec,
            "threshold": V3_GATE_THRESHOLDS["performedby_precision_min"],
            "status": "PASS"
            if performed_by_prec >= V3_GATE_THRESHOLDS["performedby_precision_min"]
            else "FAIL",
        }
    else:
        gates["V3_G2_performedBy_precision"] = {
            "description": f"performedBy precision >= 85% (n={performed_by_n}, need >= 8)",
            "value": performed_by_prec,
            "threshold": V3_GATE_THRESHOLDS["performedby_precision_min"],
            "status": "SKIP",
        }

    related_to = per_pred_dev.get("relatedTo", {})
    related_to_tp = related_to.get("tp", 0)
    related_to_n = related_to.get("n", 0)
    related_to_prec = related_to.get("precision", 0.0)

    gates["V3_G3_relatedTo_recall"] = {
        "description": "relatedTo TP > 0 on dev (recall recovery)",
        "value": related_to_tp,
        "threshold": 1,
        "status": "PASS" if related_to_tp > 0 else "FAIL",
    }

    if related_to_n >= V3_GATE_THRESHOLDS["critical_relation_min_samples"]:
        gates["V3_G4_relatedTo_precision"] = {
            "description": "relatedTo precision >= 85% (n >= 8)",
            "value": related_to_prec,
            "threshold": V3_GATE_THRESHOLDS["relatedto_precision_min"],
            "status": "PASS"
            if related_to_prec >= V3_GATE_THRESHOLDS["relatedto_precision_min"]
            else "FAIL",
        }
    else:
        gates["V3_G4_relatedTo_precision"] = {
            "description": f"relatedTo precision >= 85% (n={related_to_n}, need >= 8)",
            "value": related_to_prec,
            "threshold": V3_GATE_THRESHOLDS["relatedto_precision_min"],
            "status": "SKIP",
        }

    return gates


# ---------------------------------------------------------------------------
# V3 quality gate evaluation
# ---------------------------------------------------------------------------


def compute_v3_quality_gates(metrics: dict) -> dict[str, dict]:
    """Compute all V3 quality gates, combining V2 gates with V3 additions."""
    gates = {}

    precision = metrics.get("precision", 0.0)
    ci_lower = metrics.get("precision_ci_lower", 0.0)
    reject_rate = metrics.get("reject_rate", 0.0)
    per_pred = metrics.get("per_predicate", {})
    unknown_leakage = metrics.get("unknown_leakage", 0)

    # Gate 1: Global precision >= 93% (stricter in V3)
    gates["G1_global_precision"] = {
        "description": "Global precision >= 93% (V3 stricter)",
        "value": precision,
        "threshold": V3_GATE_THRESHOLDS["precision_min"],
        "status": "PASS" if precision >= V3_GATE_THRESHOLDS["precision_min"] else "FAIL",
    }

    # Gate 2: Precision CI lower >= 88%
    gates["G2_precision_ci_lower"] = {
        "description": "Precision CI lower (95%) >= 88%",
        "value": ci_lower,
        "threshold": V3_GATE_THRESHOLDS["precision_ci_lower_min"],
        "status": "PASS" if ci_lower >= V3_GATE_THRESHOLDS["precision_ci_lower_min"] else "FAIL",
    }

    # Gate 3: Reject rate <= 30%
    gates["G3_reject_rate"] = {
        "description": "Filter reject rate <= 30%",
        "value": reject_rate,
        "threshold": V3_GATE_THRESHOLDS["reject_rate_max"],
        "status": "PASS" if reject_rate <= V3_GATE_THRESHOLDS["reject_rate_max"] else "FAIL",
    }

    # Gate 4: No unknown predicate leakage
    gates["G4_unknown_leakage"] = {
        "description": "Zero unknown predicate leakage",
        "value": unknown_leakage,
        "threshold": V3_GATE_THRESHOLDS["unknown_leakage_max"],
        "status": "PASS" if unknown_leakage == 0 else "FAIL",
    }

    # Gate 5: Per-predicate precision >= 85% for each predicate with n >= 8
    pred_gate_statuses = []
    for pred, pdata in per_pred.items():
        n = pdata.get("n", 0)
        prec = pdata.get("precision", 0.0)
        if n >= V3_GATE_THRESHOLDS["critical_relation_min_samples"]:
            pred_gate_statuses.append(prec >= V3_GATE_THRESHOLDS["relation_precision_min"])

    if pred_gate_statuses:
        all_pass = all(pred_gate_statuses)
        gates["G5_per_predicate_precision"] = {
            "description": "All predicates (n>=8) precision >= 85%",
            "value": {"pass_count": sum(pred_gate_statuses), "total": len(pred_gate_statuses)},
            "threshold": "all pass",
            "status": "PASS" if all_pass else "FAIL",
        }
    else:
        gates["G5_per_predicate_precision"] = {
            "description": "All predicates (n>=8) precision >= 85% (no predicates with n>=8)",
            "value": {},
            "threshold": "all pass",
            "status": "SKIP",
        }

    # V3-specific recall gates
    v3_recall_gates = check_v3_recall_gates(per_pred)
    gates.update(v3_recall_gates)

    return gates


# ---------------------------------------------------------------------------
# Markdown report builders
# ---------------------------------------------------------------------------


def format_v3_split_gates_report(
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
        f"# WS5 V3 Quality Gates — {split_name}",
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
        elif isinstance(raw, int):
            val_str = str(raw)
        elif isinstance(raw, dict):
            val_str = f"{raw.get('pass_count', 0)}/{raw.get('total', 0)} pass"
        elif raw is None:
            val_str = "N/A"
        else:
            val_str = str(raw)

        thr = gate.get("threshold", "")
        if isinstance(thr, float) and thr <= 1.0:
            thr_str = f"{thr:.0%}"
        elif isinstance(thr, int):
            thr_str = f"> {thr - 1}"
        else:
            thr_str = str(thr)

        status = gate.get("status", "SKIP")
        lines.append(
            f"| {gate_id} | {gate.get('description', '')} | {val_str} | {thr_str} | {status_icon.get(status, status)} |"
        )

    overall = _v3_overall_gate_status(gates)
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
        if n >= V3_GATE_THRESHOLDS["critical_relation_min_samples"]:
            gate_status = (
                "PASS" if prec >= V3_GATE_THRESHOLDS["relation_precision_min"] else "**FAIL**"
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


def format_v3_delta_report(
    dev_metrics: dict,
    holdout_metrics: dict,
    delta: dict,
    dev_gates: dict,
    holdout_gates: dict,
) -> str:
    threshold = V3_GATE_THRESHOLDS["dev_holdout_delta_max"]

    def _flag(delta_val: float) -> str:
        return "**FAIL**" if delta_val > threshold else "OK"

    lines = [
        "# WS5 V3 Dev vs Holdout Delta Report",
        "",
        f"_Generated: {datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ')}_",
        "",
        "## Metric Comparison",
        "",
        "| Metric | Dev | Holdout | Delta | Flag |",
        "|--------|-----|---------|-------|------|",
        f"| Precision | {dev_metrics['precision']:.1%} | {holdout_metrics['precision']:.1%} "
        f"| {delta['precision_delta']:.1%} | {_flag(delta['precision_delta'])} |",
        f"| Recall | {dev_metrics['recall']:.1%} | {holdout_metrics['recall']:.1%} "
        f"| {delta['recall_delta']:.1%} | {_flag(delta['recall_delta'])} |",
        f"| F1 | {dev_metrics['f1']:.1%} | {holdout_metrics['f1']:.1%} "
        f"| {delta['f1_delta']:.1%} | {_flag(delta['f1_delta'])} |",
        "",
        f"## Overall Delta: {'**FAIL**' if delta.get('flag') else 'OK'}",
        "",
        f"_Threshold: {threshold:.0%} max delta on any metric_",
        "",
        "## Gate Status Summary",
        "",
        "| Split | Overall Gates |",
        "|-------|---------------|",
        f"| Dev | {_v3_overall_gate_status(dev_gates)} |",
        f"| Holdout | {_v3_overall_gate_status(holdout_gates)} |",
    ]
    return "\n".join(lines)


def _v3_overall_gate_status(gates: dict) -> str:
    """Return GO if all non-SKIP gates pass, else NO-GO."""
    for gate_id, gate in gates.items():
        if gate.get("status") == "FAIL":
            return "NO-GO"
    return "GO"


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main():
    print("=== WS5 V3 Quality Gates Computation ===")

    # Load inputs
    print("Loading golden set...")
    if not GOLDEN_SET_FILE.exists():
        print(f"  ERROR: {GOLDEN_SET_FILE} not found. Run annotation pipeline first.")
        sys.exit(1)
    golden_set = load_golden_set(str(GOLDEN_SET_FILE))
    print(
        f"  Golden set: {len(golden_set.get('golden_set', []))} entries "
        f"({golden_set.get('correct_count', '?')} CORRECT, {golden_set.get('incorrect_count', '?')} INCORRECT)"
    )

    print("Loading pipeline triples...")
    if not TRIPLES_FILE.exists():
        print(f"  ERROR: {TRIPLES_FILE} not found. Run pipeline extraction first.")
        sys.exit(1)
    triples_data = json.loads(TRIPLES_FILE.read_text(encoding="utf-8"))
    all_post_filter = load_post_filter_triples(triples_data)
    all_extracted = triples_data.get("total_triples", len(triples_data.get("triples", [])))
    print(f"  All triples: {all_extracted} extracted, {len(all_post_filter)} post-filter")

    print("Loading split manifest...")
    split = json.loads(SPLIT_FILE.read_text(encoding="utf-8"))
    dev_doc_names = set(split["dev_documents"])
    holdout_doc_names = set(split["holdout_documents"])
    print(f"  Dev: {len(dev_doc_names)} docs | Holdout: {len(holdout_doc_names)} docs")
    print(f"  V3 note: {split.get('notes', '')}")

    print("Loading dataset manifest...")
    if not DATASET_MANIFEST_FILE.exists():
        print(f"  WARNING: {DATASET_MANIFEST_FILE} not found. Reject rate will be 0.")
        manifest = {"total_triples_extracted": 0, "total_triples_post_filter": 0}
    else:
        manifest = json.loads(DATASET_MANIFEST_FILE.read_text(encoding="utf-8"))

    # Strip .md extension for matching against triple document_ids
    dev_doc_ids = {name[:-3] if name.endswith(".md") else name for name in dev_doc_names}
    holdout_doc_ids = {name[:-3] if name.endswith(".md") else name for name in holdout_doc_names}

    # Filter triples by split
    dev_triples = filter_triples_by_docs(all_post_filter, dev_doc_ids)
    holdout_triples = filter_triples_by_docs(all_post_filter, holdout_doc_ids)
    print(f"  Dev pipeline triples: {len(dev_triples)}")
    print(f"  Holdout pipeline triples: {len(holdout_triples)}")

    # Filter golden entries by split
    dev_golden = filter_golden_by_docs(golden_set, dev_doc_ids, include_no_doc_id=True)
    holdout_golden = filter_golden_by_docs(golden_set, holdout_doc_ids, include_no_doc_id=False)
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

    # Hard stop: reject rate
    if reject_rate > V3_GATE_THRESHOLDS["reject_rate_max"]:
        hard_stop(
            f"Reject rate {reject_rate:.1%} exceeds threshold",
            reject_rate,
            V3_GATE_THRESHOLDS["reject_rate_max"],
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
    print("\n--- Dev Set ---")
    dev_matches = match_triples(dev_golden, dev_triples)
    dev_prf = compute_precision_recall_f1(dev_matches)
    print(f"  TP={dev_prf['tp']}, FP={dev_prf['fp']}, FN={dev_prf['fn']}")
    print(
        f"  Precision={dev_prf['precision']:.1%}, Recall={dev_prf['recall']:.1%}, F1={dev_prf['f1']:.1%}"
    )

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
    dev_gates = compute_v3_quality_gates(dev_metrics_full)

    # --- V3 recall gate summary for dev ---
    print("\n--- V3 Recall Gates (Dev) ---")
    for gate_id in ["V3_G1_performedBy_recall", "V3_G3_relatedTo_recall"]:
        gate = dev_gates.get(gate_id, {})
        tp_val = gate.get("value", 0)
        status = gate.get("status", "SKIP")
        pred_name = "performedBy" if "performedBy" in gate_id else "relatedTo"
        print(f"  {pred_name} TP={tp_val}: {status}")

    # --- Holdout metrics ---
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
    holdout_gates = compute_v3_quality_gates(holdout_metrics_full)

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

    # Collect hard-stop issues
    hard_stop_issues = []
    global_precision = global_prf["precision"]
    if global_precision < V3_GATE_THRESHOLDS["precision_min"]:
        hard_stop_issues.append(
            f"Global precision {global_precision:.1%} < V3 threshold {V3_GATE_THRESHOLDS['precision_min']:.0%}"
        )
    if delta["flag"]:
        hard_stop_issues.append(
            f"Holdout delta > 5pp from dev "
            f"(recall_delta={delta['recall_delta']:.1%}, f1_delta={delta['f1_delta']:.1%})"
        )

    # --- Write reports (always, even on hard stop) ---
    print("\n--- Writing Reports ---")

    dev_report = format_v3_split_gates_report(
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

    holdout_report = format_v3_split_gates_report(
        split_name="Holdout Set (15 docs, doc-anchored golden only)",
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

    delta_report = format_v3_delta_report(
        dev_metrics=dev_prf,
        holdout_metrics=holdout_prf,
        delta=delta,
        dev_gates=dev_gates,
        holdout_gates=holdout_gates,
    )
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
    dev_overall = _v3_overall_gate_status(dev_gates)
    holdout_overall = _v3_overall_gate_status(holdout_gates)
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

    # V3 recall gate summary
    print("\n=== V3 Recall Recovery Check ===")
    for gate_id in ["V3_G1_performedBy_recall", "V3_G3_relatedTo_recall"]:
        g = dev_gates.get(gate_id, {})
        print(f"  {gate_id}: {g.get('status', 'SKIP')} (TP={g.get('value', 0)})")

    # Final GO/NO-GO
    all_pass = (
        dev_overall == "GO"
        and holdout_overall == "GO"
        and not delta["flag"]
        and not hard_stop_issues
    )
    print(f"\n=== FINAL DECISION: {'GO' if all_pass else 'NO-GO'} ===")

    if hard_stop_issues:
        print("\n!!! HARD STOP TRIGGERED (reports written above) !!!")
        for issue in hard_stop_issues:
            print(f"  - {issue}")
        print("\nReports are available for team review.")
        return 2

    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(main())
