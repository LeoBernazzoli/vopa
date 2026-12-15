#!/usr/bin/env python3
"""Compute quality gates for WS5 Phase 1.5 real-world validation.

This script:
1. Loads real pipeline run data from S6 (ws5_phase1_5_real_runs.json)
2. Calculates global precision/recall/F1 metrics
3. Calculates per-relation metrics for all 12 ontology relations
4. Validates critical relation coverage (5 critical relations >= 8 samples each)
5. Computes parse/schema/SHACL failure rates
6. Enforces all 6 hard quality gates
7. Generates evaluation/ws5_phase1_5_quality_gates.md
"""

import json
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path

# Hard quality gate thresholds (from execution plan)
HARD_GATES = {
    "precision_min": 0.90,  # 90%
    "recall_min": 0.75,  # 75%
    "f1_min": 0.82,  # 82%
    "critical_relation_min_samples": 8,  # 5 critical relations, each >= 8 samples
    "relation_precision_min": 0.85,  # For relations with >= 8 samples
}

# 5 critical relations (from WS5 ontology spec)
CRITICAL_RELATIONS = ["hasDomain", "requiresSkill", "assessedBy", "atLevel", "partOf"]

# All 12 ontology relations (for per-relation metrics)
ALL_RELATIONS = [
    "hasDomain",
    "requiresSkill",
    "assessedBy",
    "atLevel",
    "partOf",
    "prerequisiteOf",
    "relatedTo",
    "exemplifiedBy",
    "hasLearningObjective",
    "hasEvidenceSpan",
    "hasAuthor",
    "hasTimestamp",
]


@dataclass
class MetricsResult:
    """Precision/Recall/F1 metrics."""

    precision: float
    recall: float
    f1: float
    true_positives: int
    false_positives: int
    false_negatives: int
    total_predicted: int
    total_ground_truth: int


@dataclass
class FailureRateResult:
    """Parse/schema/SHACL failure rates."""

    parse_failures: int
    schema_failures: int
    shacl_failures: int
    total_attempts: int
    parse_rate: float  # % that failed at parse
    schema_rate: float  # % that failed at schema
    shacl_rate: float  # % that failed at SHACL


def calculate_metrics(runs_data: dict) -> dict[str, MetricsResult]:
    """Calculate precision/recall/F1 globally and per-relation.

    Args:
        runs_data: Loaded JSON from ws5_phase1_5_real_runs.json

    Expected format:
    {
        "runs": [
            {
                "ckb_id": "...",
                "doc_path": "...",
                "triples": [
                    {
                        "subject": "...",
                        "predicate": "hasDomain",
                        "object": "...",
                        "validation_status": "passed" | "failed" | "warning",
                        "ground_truth_label": "CORRECT" | "INCORRECT" | "UNSURE" | ...
                    },
                    ...
                ],
                ...
            },
            ...
        ]
    }

    Returns:
        Dict with "global" and "per_relation" MetricsResult objects
    """

    # Aggregate all triples from all runs
    global_tp = 0
    global_fp = 0
    global_fn = 0
    global_total_pred = 0
    global_total_gt = 0

    relation_stats = defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0, "total_pred": 0, "total_gt": 0}
    )

    for run in runs_data.get("runs", []):
        for triple in run.get("triples", []):
            predicate = triple["predicate"]
            ground_truth = triple.get("ground_truth_label", "UNKNOWN")

            # Binary classification: CORRECT vs not-CORRECT
            gt_positive = ground_truth == "CORRECT"
            pred_positive = triple.get("validation_status") in ["passed", "warning"]

            if gt_positive:
                global_total_gt += 1
                relation_stats[predicate]["total_gt"] += 1

            if pred_positive:
                global_total_pred += 1
                relation_stats[predicate]["total_pred"] += 1

            if gt_positive and pred_positive:
                global_tp += 1
                relation_stats[predicate]["tp"] += 1
            elif pred_positive and not gt_positive:
                global_fp += 1
                relation_stats[predicate]["fp"] += 1
            elif not pred_positive and gt_positive:
                global_fn += 1
                relation_stats[predicate]["fn"] += 1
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
        total_predicted=global_total_pred,
        total_ground_truth=global_total_gt,
    )

    # Calculate per-relation metrics
    relation_results = {}
    for rel in ALL_RELATIONS:
        stats = relation_stats[rel]
        tp = stats["tp"]
        fp = stats["fp"]
        fn = stats["fn"]
        total_pred = stats["total_pred"]
        total_gt = stats["total_gt"]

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
            total_predicted=total_pred,
            total_ground_truth=total_gt,
        )

    return {"global": global_result, "per_relation": relation_results}


def calculate_failure_rates(runs_data: dict) -> FailureRateResult:
    """Calculate parse/schema/SHACL rejection rates.

    Args:
        runs_data: Loaded JSON from ws5_phase1_5_real_runs.json

    Returns:
        FailureRateResult with failure counts and rates
    """

    parse_failures = 0
    schema_failures = 0
    shacl_failures = 0
    total_attempts = 0

    for run in runs_data.get("runs", []):
        metadata = run.get("run_metadata", {})
        parse_failures += metadata.get("parse_failures", 0)
        schema_failures += metadata.get("schema_failures", 0)
        shacl_failures += metadata.get("shacl_failures", 0)
        total_attempts += metadata.get("total_attempts", 0)

    parse_rate = parse_failures / total_attempts if total_attempts > 0 else 0.0
    schema_rate = schema_failures / total_attempts if total_attempts > 0 else 0.0
    shacl_rate = shacl_failures / total_attempts if total_attempts > 0 else 0.0

    return FailureRateResult(
        parse_failures=parse_failures,
        schema_failures=schema_failures,
        shacl_failures=shacl_failures,
        total_attempts=total_attempts,
        parse_rate=parse_rate,
        schema_rate=schema_rate,
        shacl_rate=shacl_rate,
    )


def enforce_hard_gates(metrics: dict[str, MetricsResult], failure_rates: FailureRateResult) -> dict:
    """Enforce all 6 hard quality gates.

    Args:
        metrics: Global and per-relation metrics
        failure_rates: Parse/schema/SHACL failure rates

    Returns:
        Dict with gate results and overall PASS/FAIL status
    """

    gates = {}

    # Gate 1: Global precision >= 90%
    gates["precision_global"] = {
        "threshold": HARD_GATES["precision_min"],
        "actual": metrics["global"].precision,
        "status": "PASS" if metrics["global"].precision >= HARD_GATES["precision_min"] else "FAIL",
    }

    # Gate 2: Global recall >= 75%
    gates["recall_global"] = {
        "threshold": HARD_GATES["recall_min"],
        "actual": metrics["global"].recall,
        "status": "PASS" if metrics["global"].recall >= HARD_GATES["recall_min"] else "FAIL",
    }

    # Gate 3: Global F1 >= 82%
    gates["f1_global"] = {
        "threshold": HARD_GATES["f1_min"],
        "actual": metrics["global"].f1,
        "status": "PASS" if metrics["global"].f1 >= HARD_GATES["f1_min"] else "FAIL",
    }

    # Gate 4: Critical relations >= 8 samples each
    critical_coverage_failures = []
    for rel in CRITICAL_RELATIONS:
        if rel in metrics["per_relation"]:
            sample_count = metrics["per_relation"][rel].total_predicted
            if sample_count < HARD_GATES["critical_relation_min_samples"]:
                critical_coverage_failures.append((rel, sample_count))
        else:
            critical_coverage_failures.append((rel, 0))

    gates["critical_relation_coverage"] = {
        "min_samples": HARD_GATES["critical_relation_min_samples"],
        "failures": critical_coverage_failures,
        "status": "PASS" if len(critical_coverage_failures) == 0 else "FAIL",
    }

    # Gate 5: Relations with >= 8 samples must have precision >= 85%
    relation_precision_failures = []
    for rel, result in metrics["per_relation"].items():
        if result.total_predicted >= HARD_GATES["critical_relation_min_samples"]:
            if result.precision < HARD_GATES["relation_precision_min"]:
                relation_precision_failures.append((rel, result.precision, result.total_predicted))

    gates["relation_precision"] = {
        "min_precision": HARD_GATES["relation_precision_min"],
        "failures": relation_precision_failures,
        "status": "PASS" if len(relation_precision_failures) == 0 else "FAIL",
    }

    # Gate 6: Acceptable failure rates (informational, not blocking)
    # - Parse failures should be < 5%
    # - Schema failures should be < 10%
    # - SHACL failures should be < 25%
    gates["failure_rates"] = {
        "parse_rate": failure_rates.parse_rate,
        "schema_rate": failure_rates.schema_rate,
        "shacl_rate": failure_rates.shacl_rate,
        "status": "INFO",  # Not blocking
    }

    # Overall status
    blocking_gates = [
        "precision_global",
        "recall_global",
        "f1_global",
        "critical_relation_coverage",
        "relation_precision",
    ]
    all_pass = all(gates[g]["status"] == "PASS" for g in blocking_gates)

    return {
        "gates": gates,
        "overall_status": "PASS" if all_pass else "FAIL",
        "passing_gates": sum(1 for g in blocking_gates if gates[g]["status"] == "PASS"),
        "total_gates": len(blocking_gates),
    }


def generate_quality_gates_report(
    metrics: dict[str, MetricsResult],
    failure_rates: FailureRateResult,
    gate_results: dict,
    runs_data: dict,
) -> str:
    """Generate markdown quality gates report.

    Args:
        metrics: Global and per-relation metrics
        failure_rates: Parse/schema/SHACL failure rates
        gate_results: Hard gate enforcement results
        runs_data: Original runs data for context

    Returns:
        Markdown report as string
    """

    lines = [
        "# WS5 Phase 1.5: Quality Gates Report",
        "",
        "## Executive Summary",
        "",
        f"- **Overall Status**: **{gate_results['overall_status']}**",
        f"- **Passing Gates**: {gate_results['passing_gates']}/{gate_results['total_gates']}",
        f"- **Total Runs**: {len(runs_data.get('runs', []))}",
        f"- **Total Triples Evaluated**: {metrics['global'].total_predicted}",
        "",
        "---",
        "",
        "## Global Metrics",
        "",
        f"- **Precision**: {metrics['global'].precision:.1%} (threshold: ≥{HARD_GATES['precision_min']:.0%})",
        f"- **Recall**: {metrics['global'].recall:.1%} (threshold: ≥{HARD_GATES['recall_min']:.0%})",
        f"- **F1 Score**: {metrics['global'].f1:.1%} (threshold: ≥{HARD_GATES['f1_min']:.0%})",
        f"- **True Positives**: {metrics['global'].true_positives}",
        f"- **False Positives**: {metrics['global'].false_positives}",
        f"- **False Negatives**: {metrics['global'].false_negatives}",
        "",
        "---",
        "",
        "## Per-Relation Metrics",
        "",
        "| Relation | Precision | Recall | F1 | TP | FP | FN | Predicted | GT | Status |",
        "|----------|-----------|--------|----|----|----|----|-----------|-------|--------|",
    ]

    for rel in ALL_RELATIONS:
        if rel in metrics["per_relation"]:
            result = metrics["per_relation"][rel]
            is_critical = rel in CRITICAL_RELATIONS
            status = "🔴 CRITICAL" if is_critical else "✅"

            lines.append(
                f"| {rel} | {result.precision:.1%} | {result.recall:.1%} | {result.f1:.1%} | "
                f"{result.true_positives} | {result.false_positives} | {result.false_negatives} | "
                f"{result.total_predicted} | {result.total_ground_truth} | {status} |"
            )
        else:
            lines.append(f"| {rel} | N/A | N/A | N/A | 0 | 0 | 0 | 0 | 0 | - |")

    lines.extend(
        [
            "",
            "---",
            "",
            "## Hard Quality Gates",
            "",
            "| Gate | Threshold | Actual | Status |",
            "|------|-----------|--------|--------|",
        ]
    )

    gates = gate_results["gates"]

    # Gate 1: Precision
    lines.append(
        f"| Global Precision | ≥{gates['precision_global']['threshold']:.0%} | "
        f"{gates['precision_global']['actual']:.1%} | **{gates['precision_global']['status']}** |"
    )

    # Gate 2: Recall
    lines.append(
        f"| Global Recall | ≥{gates['recall_global']['threshold']:.0%} | "
        f"{gates['recall_global']['actual']:.1%} | **{gates['recall_global']['status']}** |"
    )

    # Gate 3: F1
    lines.append(
        f"| Global F1 | ≥{gates['f1_global']['threshold']:.0%} | "
        f"{gates['f1_global']['actual']:.1%} | **{gates['f1_global']['status']}** |"
    )

    # Gate 4: Critical relation coverage
    coverage_status = (
        "All pass" if len(gates["critical_relation_coverage"]["failures"]) == 0 else "FAILURES"
    )
    lines.append(
        f"| Critical Relations (5) | Each ≥{gates['critical_relation_coverage']['min_samples']} samples | "
        f"{coverage_status} | **{gates['critical_relation_coverage']['status']}** |"
    )

    # Gate 5: Relation precision
    relation_precision_status = (
        "All pass" if len(gates["relation_precision"]["failures"]) == 0 else "FAILURES"
    )
    lines.append(
        f"| Relations (≥8 samples) | Precision ≥{gates['relation_precision']['min_precision']:.0%} | "
        f"{relation_precision_status} | **{gates['relation_precision']['status']}** |"
    )

    # Gate failures detail
    if gates["critical_relation_coverage"]["failures"]:
        lines.extend(
            [
                "",
                "### Critical Relation Coverage Failures",
                "",
                "| Relation | Sample Count | Required |",
                "|----------|--------------|----------|",
            ]
        )
        for rel, count in gates["critical_relation_coverage"]["failures"]:
            lines.append(
                f"| {rel} | {count} | {gates['critical_relation_coverage']['min_samples']} |"
            )

    if gates["relation_precision"]["failures"]:
        lines.extend(
            [
                "",
                "### Relation Precision Failures",
                "",
                "| Relation | Precision | Sample Count | Required Precision |",
                "|----------|-----------|--------------|-------------------|",
            ]
        )
        for rel, precision, count in gates["relation_precision"]["failures"]:
            lines.append(
                f"| {rel} | {precision:.1%} | {count} | {gates['relation_precision']['min_precision']:.0%} |"
            )

    lines.extend(
        [
            "",
            "---",
            "",
            "## Failure Rates (Informational)",
            "",
            f"- **Parse Failures**: {failure_rates.parse_failures} ({failure_rates.parse_rate:.1%})",
            f"- **Schema Failures**: {failure_rates.schema_failures} ({failure_rates.schema_rate:.1%})",
            f"- **SHACL Failures**: {failure_rates.shacl_failures} ({failure_rates.shacl_rate:.1%})",
            f"- **Total Attempts**: {failure_rates.total_attempts}",
            "",
            "**Acceptable Thresholds:**",
            "- Parse failures: < 5%",
            "- Schema failures: < 10%",
            "- SHACL failures: < 25%",
            "",
            "---",
            "",
            "## Production Decision",
            "",
        ]
    )

    if gate_results["overall_status"] == "PASS":
        lines.extend(
            [
                "### ✅ PRODUCTION CANDIDATE: **YES**",
                "",
                "All hard quality gates passed. System is ready for production deployment with Phase 1 serving policy:",
                "",
                "- Serve only: known + SHACL pass/warn triples",
                "- Block: unknown/candidate triples",
                "- Route failed triples to human review",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "### 🔴 PRODUCTION CANDIDATE: **NO**",
                "",
                "One or more hard quality gates failed. Blockers must be resolved before production deployment.",
                "",
                "**Next Steps:**",
                "1. Analyze failure patterns in run metadata",
                "2. Iterate on prompts/SHACL constraints",
                "3. Re-run validation on fixed system",
                "",
            ]
        )

    lines.extend(
        [
            "---",
            "",
            "## Metadata",
            "",
            "- **Generated**: 2026-02-16",
            "- **Data Source**: evaluation/ws5_phase1_5_real_runs.json",
            "- **Computed By**: S7_QAGates (Wave B)",
            "",
        ]
    )

    return "\n".join(lines)


def main():
    """Execute quality gate computation on real-world data."""

    print("=" * 60)
    print("WS5 Phase 1.5: Quality Gates on Real Data")
    print("=" * 60)
    print()

    # Load real runs data
    input_path = Path("evaluation/ws5_phase1_5_real_runs.json")

    if not input_path.exists():
        print(f"❌ ERROR: Input file not found: {input_path}")
        print("   Waiting for S6_RealDataRunner to complete real runs...")
        return 1

    with open(input_path, encoding="utf-8") as f:
        runs_data = json.load(f)

    print(f"✅ Loaded {len(runs_data.get('runs', []))} real pipeline runs\n")

    # Step 1: Calculate metrics
    print("Step 1: Calculating precision/recall/F1 metrics...")
    metrics = calculate_metrics(runs_data)
    print(f"  Global Precision: {metrics['global'].precision:.1%}")
    print(f"  Global Recall: {metrics['global'].recall:.1%}")
    print(f"  Global F1: {metrics['global'].f1:.1%}\n")

    # Step 2: Calculate failure rates
    print("Step 2: Calculating failure rates...")
    failure_rates = calculate_failure_rates(runs_data)
    print(f"  Parse failures: {failure_rates.parse_rate:.1%}")
    print(f"  Schema failures: {failure_rates.schema_rate:.1%}")
    print(f"  SHACL failures: {failure_rates.shacl_rate:.1%}\n")

    # Step 3: Enforce hard gates
    print("Step 3: Enforcing hard quality gates...")
    gate_results = enforce_hard_gates(metrics, failure_rates)
    print(f"  Status: {gate_results['overall_status']}")
    print(f"  Passing: {gate_results['passing_gates']}/{gate_results['total_gates']} gates\n")

    # Step 4: Generate report
    print("Step 4: Generating quality gates report...")
    report_md = generate_quality_gates_report(metrics, failure_rates, gate_results, runs_data)

    output_path = Path("evaluation/ws5_phase1_5_quality_gates.md")
    output_path.write_text(report_md, encoding="utf-8")

    print(f"✅ Saved quality gates report to {output_path}\n")

    print("=" * 60)
    print(f"✅ Wave B Quality Gates Complete: {gate_results['overall_status']}")
    print("=" * 60)

    return 0 if gate_results["overall_status"] == "PASS" else 1


if __name__ == "__main__":
    exit(main())
