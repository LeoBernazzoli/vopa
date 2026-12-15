"""
Metrics computation framework for WS5 V2 precision recovery evaluation.

Provides reusable functions for:
- Loading golden sets and pipeline runs
- Triple matching (subject+predicate+object, fuzzy)
- Precision/Recall/F1 computation
- Bootstrap confidence intervals
- Per-predicate, per-domain breakdowns
- Quality gate evaluation
- Markdown report formatting
"""

from __future__ import annotations

import json
import random
from collections import defaultdict

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------

CRITICAL_RELATIONS = ["hasDomain", "requiresSkill", "assessedBy", "atLevel", "partOf"]

QUALITY_GATE_THRESHOLDS = {
    "kappa_global_min": 0.80,
    "kappa_per_relation_min": 0.70,
    "precision_min": 0.90,
    "precision_ci_lower_min": 0.88,
    "recall_min": 0.75,
    "f1_min": 0.82,
    "critical_relation_min_samples": 8,
    "relation_precision_min": 0.85,  # for n >= 8
    "unknown_leakage_max": 0,
    "dev_holdout_delta_max": 0.05,
    "domain_precision_min": 0.82,
    "reject_rate_max": 0.30,
}


# ---------------------------------------------------------------------------
# Loaders
# ---------------------------------------------------------------------------


def load_golden_set(path: str) -> dict:
    """Load golden set JSON, return structured data.

    Supports two golden set formats:
    - ws5_final_golden_set.json: has top-level 'golden_set' list + 'metadata'
    - simulated_golden_set.json: same structure
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data


def load_pipeline_runs(path: str) -> dict:
    """Load benchmark runs JSON.

    Supports ws5_final_real_runs.json format:
    - top-level 'runs' list + 'metadata'
    """
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return data


# ---------------------------------------------------------------------------
# Fuzzy name matching helpers
# ---------------------------------------------------------------------------


def _normalize_name(name: str) -> str:
    """Lowercase, strip punctuation for fuzzy comparison."""
    return name.lower().strip()


def _names_match(a: str, b: str, threshold: float = 0.80) -> bool:
    """Fuzzy match: exact or Jaccard-on-tokens >= threshold."""
    na, nb = _normalize_name(a), _normalize_name(b)
    if na == nb:
        return True
    toks_a = set(na.split())
    toks_b = set(nb.split())
    if not toks_a or not toks_b:
        return False
    jaccard = len(toks_a & toks_b) / len(toks_a | toks_b)
    return jaccard >= threshold


def _triple_key(subject: str, predicate: str, obj: str) -> tuple:
    return (_normalize_name(subject), predicate.lower().strip(), _normalize_name(obj))


# ---------------------------------------------------------------------------
# Triple matching
# ---------------------------------------------------------------------------


def match_triples(golden_set: dict, pipeline_triples: list[dict]) -> dict:
    """Match pipeline output triples against golden set.

    Golden set entries have keys:
        subject (str or dict with 'label'), predicate (str), object (str or dict with 'label'),
        label ('CORRECT' | 'INCORRECT')

    Pipeline triples are dicts with subject, predicate, object.

    Returns:
        {
            'true_positives': [...],   # pipeline triples matching CORRECT golden
            'false_positives': [...],  # pipeline triples with no match or matching INCORRECT golden
            'false_negatives': [...],  # CORRECT golden triples not in pipeline output
        }
    """
    golden_entries = golden_set.get(
        "golden_set", golden_set if isinstance(golden_set, list) else []
    )

    def _entry_subject(e: dict) -> str:
        s = e.get("subject", "")
        return s["label"] if isinstance(s, dict) else str(s)

    def _entry_object(e: dict) -> str:
        o = e.get("object", "")
        return o["label"] if isinstance(o, dict) else str(o)

    def _entry_label(e: dict) -> str:
        # Support both 'label' and 'adjudicated_label'
        return e.get("adjudicated_label", e.get("label", "")).upper()

    # Build lookup: (subj_norm, pred, obj_norm) -> golden entry
    golden_lookup: dict[tuple, dict] = {}
    for entry in golden_entries:
        key = _triple_key(_entry_subject(entry), entry["predicate"], _entry_object(entry))
        golden_lookup[key] = entry

    # CORRECT golden keys
    correct_golden_keys = {k for k, e in golden_lookup.items() if _entry_label(e) == "CORRECT"}

    # Match pipeline triples
    true_positives: list[dict] = []
    false_positives: list[dict] = []
    matched_correct_keys: set[tuple] = set()

    for triple in pipeline_triples:
        subj = str(triple.get("subject", ""))
        pred = str(triple.get("predicate", ""))
        obj = str(triple.get("object", ""))
        # Try exact key first
        key = _triple_key(subj, pred, obj)
        if key in golden_lookup:
            entry = golden_lookup[key]
            if _entry_label(entry) == "CORRECT":
                true_positives.append(triple)
                matched_correct_keys.add(key)
            else:
                false_positives.append(triple)
        else:
            # Fuzzy match against golden
            found = False
            for gk, entry in golden_lookup.items():
                if gk[1] != pred.lower().strip():
                    continue
                if _names_match(subj, _entry_subject(entry)) and _names_match(
                    obj, _entry_object(entry)
                ):
                    if _entry_label(entry) == "CORRECT":
                        true_positives.append(triple)
                        matched_correct_keys.add(gk)
                    else:
                        false_positives.append(triple)
                    found = True
                    break
            if not found:
                # Pipeline triple not in golden set → treat as FP (unverified = penalises precision)
                false_positives.append(triple)

    # False negatives: CORRECT golden not matched
    false_negatives = [
        golden_lookup[k] for k in correct_golden_keys if k not in matched_correct_keys
    ]

    return {
        "true_positives": true_positives,
        "false_positives": false_positives,
        "false_negatives": false_negatives,
    }


# ---------------------------------------------------------------------------
# Core metrics
# ---------------------------------------------------------------------------


def compute_precision_recall_f1(matches: dict) -> dict:
    """Compute global Precision/Recall/F1.

    Returns:
        {'precision': float, 'recall': float, 'f1': float,
         'tp': int, 'fp': int, 'fn': int}
    """
    tp = len(matches["true_positives"])
    fp = len(matches["false_positives"])
    fn = len(matches["false_negatives"])

    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

    return {
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "tp": tp,
        "fp": fp,
        "fn": fn,
    }


def compute_per_predicate(matches: dict) -> dict:
    """Compute Precision/Recall/F1 per predicate.

    Returns:
        {predicate: {'precision': float, 'recall': float, 'f1': float,
                     'tp': int, 'fp': int, 'fn': int, 'n': int}}
    """
    stats: dict[str, dict] = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})

    def _pred_of(triple: dict) -> str:
        return str(triple.get("predicate", "")).strip()

    def _pred_of_golden(entry: dict) -> str:
        return str(entry.get("predicate", "")).strip()

    for t in matches["true_positives"]:
        stats[_pred_of(t)]["tp"] += 1
    for t in matches["false_positives"]:
        stats[_pred_of(t)]["fp"] += 1
    for e in matches["false_negatives"]:
        stats[_pred_of_golden(e)]["fn"] += 1

    result = {}
    for pred, s in stats.items():
        tp, fp, fn = s["tp"], s["fp"], s["fn"]
        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0
        result[pred] = {
            "precision": precision,
            "recall": recall,
            "f1": f1,
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "n": tp + fp + fn,
        }
    return result


# ---------------------------------------------------------------------------
# Bootstrap CI
# ---------------------------------------------------------------------------


def bootstrap_ci(
    labels: list[bool],
    n_resamples: int = 1000,
    ci: float = 0.95,
    seed: int | None = 42,
) -> tuple[float, float]:
    """Bootstrap confidence interval for precision.

    Args:
        labels: list of True (TP) / False (FP) for each pipeline triple.
        n_resamples: number of bootstrap samples.
        ci: confidence level (default 0.95 → 95%).
        seed: random seed for reproducibility.

    Returns:
        (lower_bound, upper_bound)
    """
    if not labels:
        return (0.0, 0.0)

    rng = random.Random(seed)
    n = len(labels)
    precisions: list[float] = []

    for _ in range(n_resamples):
        sample = [labels[rng.randrange(n)] for _ in range(n)]
        tp = sum(1 for v in sample if v)
        precisions.append(tp / n)

    alpha = 1 - ci
    lower_idx = int(alpha / 2 * n_resamples)
    upper_idx = int((1 - alpha / 2) * n_resamples)
    precisions_sorted = sorted(precisions)

    lower = precisions_sorted[max(0, lower_idx)]
    upper = precisions_sorted[min(n_resamples - 1, upper_idx)]
    return (lower, upper)


# ---------------------------------------------------------------------------
# Per-domain
# ---------------------------------------------------------------------------


def compute_per_domain(matches: dict, doc_to_domain: dict) -> dict:
    """Per-domain precision.

    Args:
        matches: output of match_triples()
        doc_to_domain: {doc_id: domain_str} mapping

    Returns:
        {domain: {'precision': float, 'tp': int, 'fp': int, 'n': int,
                  'below_threshold': bool}}
    """

    def _doc_of(triple: dict) -> str:
        return str(triple.get("doc_id", triple.get("document_id", "")))

    stats: dict[str, dict] = defaultdict(lambda: {"tp": 0, "fp": 0})

    for t in matches["true_positives"]:
        domain = doc_to_domain.get(_doc_of(t), "unknown")
        stats[domain]["tp"] += 1
    for t in matches["false_positives"]:
        domain = doc_to_domain.get(_doc_of(t), "unknown")
        stats[domain]["fp"] += 1

    threshold = QUALITY_GATE_THRESHOLDS["domain_precision_min"]
    result = {}
    for domain, s in stats.items():
        tp, fp = s["tp"], s["fp"]
        n = tp + fp
        precision = tp / n if n > 0 else 0.0
        result[domain] = {
            "precision": precision,
            "tp": tp,
            "fp": fp,
            "n": n,
            "below_threshold": precision < threshold,
        }
    return result


# ---------------------------------------------------------------------------
# Reject rate
# ---------------------------------------------------------------------------


def compute_reject_rate(pipeline_metrics: dict) -> float:
    """Post-filter rejection rate.

    Expects pipeline_metrics with keys:
        'triples_generated' (int) and 'triples_passed_shacl' (int)
    OR a 'runs' list with those keys per run (aggregated).

    Returns: fraction rejected (0.0–1.0). Alerts if > 30%.
    """
    # Support aggregated pipeline_metrics dict or single-run dict
    if "runs" in pipeline_metrics:
        total_gen = sum(r.get("triples_generated", 0) for r in pipeline_metrics["runs"])
        total_passed = sum(r.get("triples_passed_shacl", 0) for r in pipeline_metrics["runs"])
    else:
        total_gen = pipeline_metrics.get("triples_generated", 0)
        total_passed = pipeline_metrics.get("triples_passed_shacl", total_gen)

    if total_gen == 0:
        return 0.0

    rejected = total_gen - total_passed
    rate = rejected / total_gen
    if rate > QUALITY_GATE_THRESHOLDS["reject_rate_max"]:
        import warnings

        warnings.warn(
            f"Reject rate {rate:.1%} exceeds threshold "
            f"{QUALITY_GATE_THRESHOLDS['reject_rate_max']:.0%}",
            RuntimeWarning,
            stacklevel=2,
        )
    return rate


# ---------------------------------------------------------------------------
# Dev-holdout delta
# ---------------------------------------------------------------------------


def compute_dev_holdout_delta(dev_metrics: dict, holdout_metrics: dict) -> dict:
    """Delta between dev and holdout metrics.

    Args:
        dev_metrics: output of compute_precision_recall_f1() for dev set
        holdout_metrics: output of compute_precision_recall_f1() for holdout set

    Returns:
        {'precision_delta': float, 'recall_delta': float, 'f1_delta': float,
         'flag': bool}  — flag=True if any delta > 5pp
    """
    threshold = QUALITY_GATE_THRESHOLDS["dev_holdout_delta_max"]
    p_delta = abs(dev_metrics["precision"] - holdout_metrics["precision"])
    r_delta = abs(dev_metrics["recall"] - holdout_metrics["recall"])
    f1_delta = abs(dev_metrics["f1"] - holdout_metrics["f1"])

    return {
        "precision_delta": p_delta,
        "recall_delta": r_delta,
        "f1_delta": f1_delta,
        "flag": max(p_delta, r_delta, f1_delta) > threshold,
    }


# ---------------------------------------------------------------------------
# Quality gates
# ---------------------------------------------------------------------------


def compute_quality_gates(metrics: dict) -> dict:
    """Evaluate ALL blocking quality gates.

    Args:
        metrics: dict with keys:
            'precision', 'recall', 'f1', 'tp', 'fp', 'fn'  (global)
            'precision_ci_lower'  (optional — from bootstrap_ci)
            'kappa_global'        (optional — Cohen's kappa)
            'kappa_per_relation'  (optional — {pred: float})
            'per_predicate'       (optional — from compute_per_predicate())
            'unknown_leakage'     (optional — int count)
            'regression_green'    (optional — bool)
            'dev_holdout_delta'   (optional — from compute_dev_holdout_delta())
            'per_domain'          (optional — from compute_per_domain())
            'reject_rate'         (optional — float)

    Returns:
        {gate_id: {'status': 'PASS'|'FAIL', 'value': ..., 'threshold': ...}}
    """
    gates: dict[str, dict] = {}
    th = QUALITY_GATE_THRESHOLDS

    # Gate 1: Kappa global >= 0.80
    kappa_global = metrics.get("kappa_global", None)
    if kappa_global is not None:
        gates["G1_kappa_global"] = {
            "status": "PASS" if kappa_global >= th["kappa_global_min"] else "FAIL",
            "value": kappa_global,
            "threshold": th["kappa_global_min"],
            "description": "Global Cohen's kappa >= 0.80",
        }
    else:
        gates["G1_kappa_global"] = {
            "status": "SKIP",
            "value": None,
            "threshold": th["kappa_global_min"],
            "description": "Global Cohen's kappa >= 0.80 (not provided)",
        }

    # Gate 2: Kappa per-relation >= 0.70
    kappa_per_rel = metrics.get("kappa_per_relation", None)
    if kappa_per_rel is not None:
        failing = {k: v for k, v in kappa_per_rel.items() if v < th["kappa_per_relation_min"]}
        gates["G2_kappa_per_relation"] = {
            "status": "PASS" if not failing else "FAIL",
            "value": kappa_per_rel,
            "threshold": th["kappa_per_relation_min"],
            "failing_relations": failing,
            "description": "Per-relation kappa >= 0.70",
        }
    else:
        gates["G2_kappa_per_relation"] = {
            "status": "SKIP",
            "value": None,
            "threshold": th["kappa_per_relation_min"],
            "failing_relations": {},
            "description": "Per-relation kappa >= 0.70 (not provided)",
        }

    # Gate 3: Precision global >= 90% (bootstrap CI lower >= 88%)
    precision = metrics.get("precision", 0.0)
    ci_lower = metrics.get("precision_ci_lower", precision)  # fallback to point estimate
    gates["G3_precision_global"] = {
        "status": "PASS"
        if (precision >= th["precision_min"] and ci_lower >= th["precision_ci_lower_min"])
        else "FAIL",
        "value": precision,
        "ci_lower": ci_lower,
        "threshold": th["precision_min"],
        "ci_threshold": th["precision_ci_lower_min"],
        "description": "Precision >= 90% (CI lower >= 88%)",
    }

    # Gate 4: Recall global >= 75%
    recall = metrics.get("recall", 0.0)
    gates["G4_recall_global"] = {
        "status": "PASS" if recall >= th["recall_min"] else "FAIL",
        "value": recall,
        "threshold": th["recall_min"],
        "description": "Recall >= 75%",
    }

    # Gate 5: F1 global >= 82%
    f1 = metrics.get("f1", 0.0)
    gates["G5_f1_global"] = {
        "status": "PASS" if f1 >= th["f1_min"] else "FAIL",
        "value": f1,
        "threshold": th["f1_min"],
        "description": "F1 >= 82%",
    }

    # Gate 6: Critical relations >= 8 samples
    per_pred = metrics.get("per_predicate", {})
    missing_samples = [
        rel
        for rel in CRITICAL_RELATIONS
        if per_pred.get(rel, {}).get("n", 0) < th["critical_relation_min_samples"]
    ]
    gates["G6_critical_relation_samples"] = {
        "status": "PASS" if not missing_samples else "FAIL",
        "value": {rel: per_pred.get(rel, {}).get("n", 0) for rel in CRITICAL_RELATIONS},
        "threshold": th["critical_relation_min_samples"],
        "missing": missing_samples,
        "description": "Critical relations >= 8 samples each",
    }

    # Gate 7: Per-relation precision >= 85% where n >= 8
    failing_rel_precision = {}
    for pred, pdata in per_pred.items():
        if pdata.get("n", 0) >= th["critical_relation_min_samples"]:
            if pdata.get("precision", 0.0) < th["relation_precision_min"]:
                failing_rel_precision[pred] = pdata.get("precision", 0.0)
    gates["G7_per_relation_precision"] = {
        "status": "PASS" if not failing_rel_precision else "FAIL",
        "value": {k: v for k, v in failing_rel_precision.items()},
        "threshold": th["relation_precision_min"],
        "description": "Per-relation precision >= 85% where n >= 8",
    }

    # Gate 8: Unknown/candidate leakage = 0
    leakage = metrics.get("unknown_leakage", 0)
    gates["G8_unknown_leakage"] = {
        "status": "PASS" if leakage == 0 else "FAIL",
        "value": leakage,
        "threshold": th["unknown_leakage_max"],
        "description": "Unknown/candidate leakage = 0",
    }

    # Gate 9: Regression green
    regression = metrics.get("regression_green", None)
    if regression is not None:
        gates["G9_regression"] = {
            "status": "PASS" if regression else "FAIL",
            "value": regression,
            "threshold": True,
            "description": "Regression suite green",
        }
    else:
        gates["G9_regression"] = {
            "status": "SKIP",
            "value": None,
            "threshold": True,
            "description": "Regression suite green (not provided)",
        }

    # Robustness Gate R1: Dev-holdout delta <= 5pp
    dh_delta = metrics.get("dev_holdout_delta", None)
    if dh_delta is not None:
        flag = dh_delta if isinstance(dh_delta, bool) else dh_delta.get("flag", False)
        gates["R1_dev_holdout_delta"] = {
            "status": "FAIL" if flag else "PASS",
            "value": dh_delta,
            "threshold": th["dev_holdout_delta_max"],
            "description": "Dev-holdout delta <= 5pp",
        }
    else:
        gates["R1_dev_holdout_delta"] = {
            "status": "SKIP",
            "value": None,
            "threshold": th["dev_holdout_delta_max"],
            "description": "Dev-holdout delta <= 5pp (not provided)",
        }

    # Robustness Gate R2: No domain < 82%
    per_domain = metrics.get("per_domain", None)
    if per_domain is not None:
        below = {
            d: v["precision"] for d, v in per_domain.items() if v.get("below_threshold", False)
        }
        gates["R2_domain_precision"] = {
            "status": "PASS" if not below else "FAIL",
            "value": {d: v["precision"] for d, v in per_domain.items()},
            "threshold": th["domain_precision_min"],
            "below_threshold": below,
            "description": "No domain below 82% precision",
        }
    else:
        gates["R2_domain_precision"] = {
            "status": "SKIP",
            "value": None,
            "threshold": th["domain_precision_min"],
            "below_threshold": {},
            "description": "No domain below 82% precision (not provided)",
        }

    # Robustness Gate R3: Reject rate <= 30%
    reject_rate = metrics.get("reject_rate", None)
    if reject_rate is not None:
        gates["R3_reject_rate"] = {
            "status": "PASS" if reject_rate <= th["reject_rate_max"] else "FAIL",
            "value": reject_rate,
            "threshold": th["reject_rate_max"],
            "description": "Reject rate <= 30%",
        }
    else:
        gates["R3_reject_rate"] = {
            "status": "SKIP",
            "value": None,
            "threshold": th["reject_rate_max"],
            "description": "Reject rate <= 30% (not provided)",
        }

    return gates


# ---------------------------------------------------------------------------
# Report formatting
# ---------------------------------------------------------------------------


def format_gates_report(gates: dict, metrics: dict) -> str:
    """Format quality gates + metrics as a Markdown report."""
    lines: list[str] = [
        "# WS5 V2 Quality Gates Report",
        "",
        "## Global Metrics",
        "",
        "| Metric | Value |",
        "|--------|-------|",
        f"| Precision | {metrics.get('precision', 0.0):.1%} |",
        f"| Recall | {metrics.get('recall', 0.0):.1%} |",
        f"| F1 | {metrics.get('f1', 0.0):.1%} |",
        f"| TP | {metrics.get('tp', 0)} |",
        f"| FP | {metrics.get('fp', 0)} |",
        f"| FN | {metrics.get('fn', 0)} |",
    ]
    if "precision_ci_lower" in metrics:
        lines.append(f"| Precision CI lower | {metrics['precision_ci_lower']:.1%} |")

    lines += [
        "",
        "## Quality Gates",
        "",
        "| Gate | Description | Value | Threshold | Status |",
        "|------|-------------|-------|-----------|--------|",
    ]

    status_icon = {"PASS": "PASS", "FAIL": "**FAIL**", "SKIP": "SKIP"}

    for gate_id, gate in sorted(gates.items()):
        raw_value = gate.get("value")
        if isinstance(raw_value, float):
            val_str = f"{raw_value:.1%}"
        elif isinstance(raw_value, dict):
            val_str = f"{len(raw_value)} entries"
        else:
            val_str = str(raw_value)

        threshold = gate.get("threshold", "")
        if isinstance(threshold, float) and threshold < 1.1:
            thr_str = f"{threshold:.0%}" if threshold < 1.0 else f"{threshold:.2f}"
        else:
            thr_str = str(threshold)

        status = gate.get("status", "SKIP")
        lines.append(
            f"| {gate_id} | {gate.get('description', '')} "
            f"| {val_str} | {thr_str} | {status_icon.get(status, status)} |"
        )

    overall_status = _overall_gate_status(gates)
    lines += [
        "",
        f"## Overall Status: **{overall_status}**",
        "",
        "_SKIP gates are excluded from overall status._",
    ]
    return "\n".join(lines)


def _overall_gate_status(gates: dict) -> str:
    """Returns 'PASS' if all non-SKIP gates pass, else 'FAIL'."""
    for gate in gates.values():
        if gate.get("status") == "FAIL":
            return "FAIL"
    return "PASS"
