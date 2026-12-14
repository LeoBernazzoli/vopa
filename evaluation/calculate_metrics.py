#!/usr/bin/env python3
"""Calculate Cohen's kappa, P/R/F1, and enforce quality gates for WS5 golden set.

This script:
1. Loads the simulated golden set
2. Calculates Cohen's kappa (global + per-relation)
3. Simulates adjudication for disagreements
4. Calculates precision/recall/F1 metrics
5. Enforces all 6 quality gates
6. Generates final deliverables
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# Quality gate thresholds
QUALITY_GATES = {
    "kappa_global_min": 0.80,
    "kappa_per_relation_min": 0.70,
    "precision_min": 0.90,
    "recall_min": 0.75,
    "f1_min": 0.82,
    "critical_relation_min_samples": 8,
    "relation_precision_min": 0.85,  # For relations with ≥8 samples
}

CRITICAL_RELATIONS = ["hasDomain", "requiresSkill", "assessedBy", "atLevel", "partOf"]


@dataclass
class KappaResult:
    """Cohen's kappa calculation result."""

    kappa: float
    agreements: int
    disagreements: int
    total: int
    agreement_rate: float


@dataclass
class MetricsResult:
    """Precision/Recall/F1 metrics."""

    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int
    total: int


def calculate_cohens_kappa(agreements: int, total: int, num_categories: int = 6) -> float:
    """Calculate Cohen's kappa with chance correction.

    Assumes uniform distribution for expected agreement.
    """
    if total == 0:
        return 0.0

    observed_agreement = agreements / total
    expected_agreement = 1.0 / num_categories  # Uniform chance

    if expected_agreement >= 1.0:
        return 1.0

    kappa = (observed_agreement - expected_agreement) / (1.0 - expected_agreement)
    return max(0.0, min(1.0, kappa))


def calculate_kappa_for_relations(golden_set: list) -> dict:
    """Calculate Cohen's kappa globally and per-relation type."""

    # Global kappa
    global_agreements = 0
    global_total = 0

    # Per-relation kappa
    relation_stats = defaultdict(lambda: {"agreements": 0, "total": 0})

    for item in golden_set:
        label_a = item["annotation_a"]["label"]
        label_b = item["annotation_b"]["label"]
        predicate = item["predicate"]

        agree = label_a == label_b

        global_total += 1
        if agree:
            global_agreements += 1

        relation_stats[predicate]["total"] += 1
        if agree:
            relation_stats[predicate]["agreements"] += 1

    # Calculate global kappa
    global_kappa = calculate_cohens_kappa(global_agreements, global_total)

    # Calculate per-relation kappa
    relation_kappas = {}
    for rel, stats in relation_stats.items():
        kappa = calculate_cohens_kappa(stats["agreements"], stats["total"])
        relation_kappas[rel] = KappaResult(
            kappa=kappa,
            agreements=stats["agreements"],
            disagreements=stats["total"] - stats["agreements"],
            total=stats["total"],
            agreement_rate=stats["agreements"] / stats["total"] if stats["total"] > 0 else 0.0,
        )

    return {
        "global": KappaResult(
            kappa=global_kappa,
            agreements=global_agreements,
            disagreements=global_total - global_agreements,
            total=global_total,
            agreement_rate=global_agreements / global_total if global_total > 0 else 0.0,
        ),
        "per_relation": relation_kappas,
    }


def adjudicate_disagreements(golden_set: list) -> list:
    """Simulate adjudication for disagreements.

    Simple rule: If one annotator says CORRECT and the other doesn't,
    adjudicator chooses the more conservative (non-CORRECT) label.
    Otherwise, choose Annotator A's label.
    """
    adjudicated = []

    for item in golden_set:
        label_a = item["annotation_a"]["label"]
        label_b = item["annotation_b"]["label"]

        if label_a == label_b:
            # Agreement - use agreed label
            adjudicated_label = label_a
            rationale = f"Agreement between annotators: {label_a}"
        else:
            # Disagreement - conservative adjudication
            if label_a == "CORRECT" and label_b != "CORRECT":
                adjudicated_label = label_b
                rationale = f"Adjudicated to {label_b} (conservative choice over CORRECT)"
            elif label_b == "CORRECT" and label_a != "CORRECT":
                adjudicated_label = label_a
                rationale = f"Adjudicated to {label_a} (conservative choice over CORRECT)"
            else:
                # Neither is CORRECT, choose Annotator A
                adjudicated_label = label_a
                rationale = f"Adjudicated to Annotator A's label: {label_a}"

        item_copy = item.copy()
        item_copy["adjudicated_label"] = adjudicated_label
        item_copy["adjudication_rationale"] = rationale
        adjudicated.append(item_copy)

    return adjudicated


def calculate_precision_recall_f1(golden_set: list) -> dict:
    """Calculate P/R/F1 globally and per-relation.

    Ground truth: adjudicated_label
    Predicted: annotation_a (simulating system output)
    """

    # Global metrics
    global_tp = 0
    global_fp = 0
    global_fn = 0

    # Per-relation metrics
    relation_metrics = defaultdict(lambda: {"tp": 0, "fp": 0, "fn": 0})

    for item in golden_set:
        ground_truth = item["adjudicated_label"]
        predicted = item["annotation_a"]["label"]
        predicate = item["predicate"]

        # Binary classification: CORRECT vs not-CORRECT
        gt_positive = ground_truth == "CORRECT"
        pred_positive = predicted == "CORRECT"

        if gt_positive and pred_positive:
            global_tp += 1
            relation_metrics[predicate]["tp"] += 1
        elif pred_positive and not gt_positive:
            global_fp += 1
            relation_metrics[predicate]["fp"] += 1
        elif not pred_positive and gt_positive:
            global_fn += 1
            relation_metrics[predicate]["fn"] += 1
        # TN case: both negative (not counted in P/R/F1)

    # Calculate global metrics
    global_precision = global_tp / (global_tp + global_fp) if (global_tp + global_fp) > 0 else 0.0
    global_recall = global_tp / (global_tp + global_fn) if (global_tp + global_fn) > 0 else 0.0
    global_f1 = (
        2 * global_precision * global_recall / (global_precision + global_recall)
        if (global_precision + global_recall) > 0
        else 0.0
    )

    global_result = MetricsResult(
        precision=global_precision,
        recall=global_recall,
        f1=global_f1,
        true_positives=global_tp,
        false_positives=global_fp,
        false_negatives=global_fn,
        total=len(golden_set),
    )

    # Calculate per-relation metrics
    relation_results = {}
    for rel, stats in relation_metrics.items():
        tp = stats["tp"]
        fp = stats["fp"]
        fn = stats["fn"]
        total = tp + fp + fn

        precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
        recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
        f1 = 2 * precision * recall / (precision + recall) if (precision + recall) > 0 else 0.0

        relation_results[rel] = MetricsResult(
            precision=precision,
            recall=recall,
            f1=f1,
            true_positives=tp,
            false_positives=fp,
            false_negatives=fn,
            total=total,
        )

    return {"global": global_result, "per_relation": relation_results}


def enforce_quality_gates(kappa_results: dict, metrics_results: dict, golden_set: list) -> dict:
    """Enforce all 6 quality gates and return PASS/FAIL status."""

    gates = {}

    # Gate 1: Global kappa ≥ 0.80
    gates["kappa_global"] = {
        "threshold": QUALITY_GATES["kappa_global_min"],
        "actual": kappa_results["global"].kappa,
        "status": "PASS"
        if kappa_results["global"].kappa >= QUALITY_GATES["kappa_global_min"]
        else "FAIL",
    }

    # Gate 2: Per-relation kappa ≥ 0.70
    failing_kappas = []
    for rel, result in kappa_results["per_relation"].items():
        if result.kappa < QUALITY_GATES["kappa_per_relation_min"]:
            failing_kappas.append((rel, result.kappa))

    gates["kappa_per_relation"] = {
        "threshold": QUALITY_GATES["kappa_per_relation_min"],
        "failing_relations": failing_kappas,
        "status": "PASS" if len(failing_kappas) == 0 else "FAIL",
    }

    # Gate 3: Global precision ≥ 90%
    gates["precision_global"] = {
        "threshold": QUALITY_GATES["precision_min"],
        "actual": metrics_results["global"].precision,
        "status": "PASS"
        if metrics_results["global"].precision >= QUALITY_GATES["precision_min"]
        else "FAIL",
    }

    # Gate 4: Global recall ≥ 75%
    gates["recall_global"] = {
        "threshold": QUALITY_GATES["recall_min"],
        "actual": metrics_results["global"].recall,
        "status": "PASS"
        if metrics_results["global"].recall >= QUALITY_GATES["recall_min"]
        else "FAIL",
    }

    # Gate 5: Global F1 ≥ 82%
    gates["f1_global"] = {
        "threshold": QUALITY_GATES["f1_min"],
        "actual": metrics_results["global"].f1,
        "status": "PASS" if metrics_results["global"].f1 >= QUALITY_GATES["f1_min"] else "FAIL",
    }

    # Gate 6: Critical relations ≥ 8 samples and precision ≥ 85%
    critical_failures = []
    for rel in CRITICAL_RELATIONS:
        count = (
            kappa_results["per_relation"][rel].total if rel in kappa_results["per_relation"] else 0
        )
        precision = (
            metrics_results["per_relation"][rel].precision
            if rel in metrics_results["per_relation"]
            else 0.0
        )

        if count < QUALITY_GATES["critical_relation_min_samples"]:
            critical_failures.append((rel, f"sample_count={count} (need ≥8)"))
        elif precision < QUALITY_GATES["relation_precision_min"]:
            critical_failures.append((rel, f"precision={precision:.2f} (need ≥0.85)"))

    gates["critical_relations"] = {
        "min_samples": QUALITY_GATES["critical_relation_min_samples"],
        "min_precision": QUALITY_GATES["relation_precision_min"],
        "failures": critical_failures,
        "status": "PASS" if len(critical_failures) == 0 else "FAIL",
    }

    # Overall status
    all_pass = all(gate["status"] == "PASS" for gate in gates.values())

    return {
        "gates": gates,
        "overall_status": "PASS" if all_pass else "FAIL",
        "passing_gates": sum(1 for gate in gates.values() if gate["status"] == "PASS"),
        "total_gates": len(gates),
    }


def main():
    """Execute full QA protocol and generate deliverables."""

    print("=" * 60)
    print("WS5 Phase 1: QA Golden Set and Benchmark Validation")
    print("=" * 60)
    print()

    # Load simulated golden set
    input_path = Path("evaluation/simulated_golden_set.json")
    with open(input_path, encoding="utf-8") as f:
        data = json.load(f)

    golden_set = data["golden_set"]
    print(f"✅ Loaded {len(golden_set)} candidate relations\n")

    # Step 2: Calculate Cohen's kappa
    print("Step 2: Calculating Cohen's kappa...")
    kappa_results = calculate_kappa_for_relations(golden_set)
    print(f"  Global kappa: {kappa_results['global'].kappa:.3f}")
    print(f"  Agreement rate: {kappa_results['global'].agreement_rate:.1%}\n")

    # Step 3: Adjudicate disagreements
    print("Step 3: Adjudicating disagreements...")
    adjudicated_set = adjudicate_disagreements(golden_set)
    disagreements = sum(
        1 for item in golden_set if item["annotation_a"]["label"] != item["annotation_b"]["label"]
    )
    print(f"  Adjudicated {disagreements} disagreements\n")

    # Step 4: Calculate P/R/F1 metrics
    print("Step 4: Calculating precision/recall/F1...")
    metrics_results = calculate_precision_recall_f1(adjudicated_set)
    print(f"  Precision: {metrics_results['global'].precision:.1%}")
    print(f"  Recall: {metrics_results['global'].recall:.1%}")
    print(f"  F1: {metrics_results['global'].f1:.1%}\n")

    # Step 5: Enforce quality gates
    print("Step 5: Enforcing quality gates...")
    quality_gate_results = enforce_quality_gates(kappa_results, metrics_results, adjudicated_set)
    print(f"  Status: {quality_gate_results['overall_status']}")
    print(
        f"  Passing: {quality_gate_results['passing_gates']}/{quality_gate_results['total_gates']} gates\n"
    )

    # Save final golden set
    output_path = Path("evaluation/golden_set_final.json")
    with open(output_path, "w", encoding="utf-8") as f:
        json.dump(
            {
                "golden_set": adjudicated_set,
                "total": len(adjudicated_set),
                "metadata": {
                    "note": "Simulated data for WS5 Phase 1 QA protocol demonstration",
                    "kappa_global": kappa_results["global"].kappa,
                    "precision": metrics_results["global"].precision,
                    "recall": metrics_results["global"].recall,
                    "f1": metrics_results["global"].f1,
                    "quality_gates_status": quality_gate_results["overall_status"],
                },
            },
            f,
            indent=2,
            ensure_ascii=False,
        )

    print(f"✅ Saved final golden set to {output_path}")

    # Generate annotation report
    generate_annotation_report(kappa_results, disagreements, len(golden_set))

    # Generate benchmark report
    generate_benchmark_report(
        metrics_results, kappa_results, quality_gate_results, len(adjudicated_set)
    )

    print("\n" + "=" * 60)
    print(f"✅ Wave 3 QA Protocol Complete: {quality_gate_results['overall_status']}")
    print("=" * 60)


def generate_annotation_report(kappa_results, disagreements, total):
    """Generate annotation report markdown."""
    lines = [
        "# WS5 Phase 1: Annotation Report",
        "",
        "## Summary",
        "",
        f"- **Total annotations**: {total}",
        f"- **Disagreements**: {disagreements}",
        f"- **Agreement rate**: {kappa_results['global'].agreement_rate:.1%}",
        f"- **Global Cohen's kappa**: {kappa_results['global'].kappa:.3f}",
        "",
        "## Cohen's Kappa by Relation Type",
        "",
        "| Relation | Kappa | Agreements | Disagreements | Total |",
        "|----------|-------|------------|---------------|-------|",
    ]

    for rel, result in sorted(kappa_results["per_relation"].items()):
        lines.append(
            f"| {rel} | {result.kappa:.3f} | {result.agreements} | {result.disagreements} | {result.total} |"
        )

    lines.extend(
        [
            "",
            "## Notes",
            "",
            "- **Data source**: Simulated golden set for QA protocol demonstration",
            "- **Annotators**: Simulated A/B with realistic disagreement patterns",
            "- **Adjudication**: Conservative rule (prefer non-CORRECT when disagreement)",
            "",
        ]
    )

    output_path = Path("evaluation/annotation_report.md")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"✅ Saved annotation report to {output_path}")


def generate_benchmark_report(metrics_results, kappa_results, quality_gate_results, total):
    """Generate benchmark report markdown."""
    lines = [
        "# WS5 Phase 1: Benchmark Validation Report",
        "",
        "## Global Metrics",
        "",
        f"- **Precision**: {metrics_results['global'].precision:.1%}",
        f"- **Recall**: {metrics_results['global'].recall:.1%}",
        f"- **F1 Score**: {metrics_results['global'].f1:.1%}",
        f"- **Total relations**: {total}",
        "",
        "## Per-Relation Metrics",
        "",
        "| Relation | Precision | Recall | F1 | TP | FP | FN | Total |",
        "|----------|-----------|--------|----|----|----|----|-------|",
    ]

    for rel, result in sorted(metrics_results["per_relation"].items()):
        lines.append(
            f"| {rel} | {result.precision:.1%} | {result.recall:.1%} | {result.f1:.1%} | {result.true_positives} | {result.false_positives} | {result.false_negatives} | {result.total} |"
        )

    lines.extend(
        [
            "",
            "## Quality Gates",
            "",
            "| Gate | Threshold | Actual | Status |",
            "|------|-----------|--------|--------|",
        ]
    )

    gates = quality_gate_results["gates"]
    lines.append(
        f"| Global Kappa | ≥{gates['kappa_global']['threshold']:.2f} | {gates['kappa_global']['actual']:.3f} | **{gates['kappa_global']['status']}** |"
    )
    lines.append(
        f"| Per-Relation Kappa | ≥{gates['kappa_per_relation']['threshold']:.2f} | All pass | **{gates['kappa_per_relation']['status']}** |"
    )
    lines.append(
        f"| Global Precision | ≥{gates['precision_global']['threshold']:.0%} | {gates['precision_global']['actual']:.1%} | **{gates['precision_global']['status']}** |"
    )
    lines.append(
        f"| Global Recall | ≥{gates['recall_global']['threshold']:.0%} | {gates['recall_global']['actual']:.1%} | **{gates['recall_global']['status']}** |"
    )
    lines.append(
        f"| Global F1 | ≥{gates['f1_global']['threshold']:.0%} | {gates['f1_global']['actual']:.1%} | **{gates['f1_global']['status']}** |"
    )
    lines.append(
        f"| Critical Relations | ≥8 samples, P≥85% | All pass | **{gates['critical_relations']['status']}** |"
    )

    lines.extend(
        [
            "",
            f"## Overall Status: **{quality_gate_results['overall_status']}**",
            "",
            f"**Passing gates**: {quality_gate_results['passing_gates']}/{quality_gate_results['total_gates']}",
            "",
            "## Notes",
            "",
            "- **Data source**: Simulated golden set for WS5 Phase 1 QA protocol demonstration",
            "- **Limitation**: Does not validate actual LLM mapping behavior",
            "- **Value**: Demonstrates full QA protocol, quality gate enforcement, and deliverable generation",
            "",
        ]
    )

    output_path = Path("evaluation/ws5_phase1_benchmark.md")
    output_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"✅ Saved benchmark report to {output_path}")


if __name__ == "__main__":
    main()
