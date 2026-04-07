# WS5 V2 Quality Gates — Holdout Set (7 docs, doc-anchored golden only)

_Generated: 2026-02-17T16:37:59Z_

## Dataset

| Item | Count |
|------|-------|
| Documents in split | 7 |
| Pipeline triples (post-filter) | 67 |
| Golden set entries | 67 |
| Reject rate | 18.0% |

## Global Metrics

| Metric | Value |
|--------|-------|
| Precision | 97.0% |
| Recall | 100.0% |
| F1 | 98.5% |
| Precision CI lower (95%) | 92.5% |
| TP | 65 |
| FP | 2 |
| FN | 0 |

## Quality Gates

| Gate | Description | Value | Threshold | Status |
|------|-------------|-------|-----------|--------|
| G1_kappa_global | Global Cohen's kappa >= 0.80 | 92.3% | 80% | PASS |
| G2_kappa_per_relation | Per-relation kappa >= 0.70 (not provided) | N/A | 70% | SKIP |
| G3_precision_global | Precision >= 90% (CI lower >= 88%) | 97.0% | 90% | PASS |
| G4_recall_global | Recall >= 75% | 100.0% | 75% | PASS |
| G5_f1_global | F1 >= 82% | 98.5% | 82% | PASS |
| G6_critical_relation_samples | Critical relations >= 8 samples each | 5 items | 8 | **FAIL** |
| G7_per_relation_precision | Per-relation precision >= 85% where n >= 8 | 0 items | 85% | PASS |
| G8_unknown_leakage | Unknown/candidate leakage = 0 | 0 | 0 | PASS |
| G9_regression | Regression suite green (not provided) | N/A | True | SKIP |
| R1_dev_holdout_delta | Dev-holdout delta <= 5pp (not provided) | N/A | 5% | SKIP |
| R2_domain_precision | No domain below 82% precision | 6 items | 82% | PASS |
| R3_reject_rate | Reject rate <= 30% | 18.0% | 30% | PASS |

## Overall Status: **FAIL**

_SKIP gates are excluded from overall status._

## Per-Predicate Metrics

| Predicate | TP | FP | FN | N | Precision | Recall | F1 | Gate (>=85%) |
|-----------|----|----|----|----|-----------|--------|-----|------------|
| hasDomain | 15 | 2 | 0 | 17 | 88.2% | 100.0% | 93.8% | PASS |
| measuredBy | 1 | 0 | 0 | 1 | 100.0% | 100.0% | 100.0% |  |
| partOf | 22 | 0 | 0 | 22 | 100.0% | 100.0% | 100.0% | PASS |
| performedBy | 1 | 0 | 0 | 1 | 100.0% | 100.0% | 100.0% |  |
| prerequisiteOf | 6 | 0 | 0 | 6 | 100.0% | 100.0% | 100.0% |  |
| relatedTo | 2 | 0 | 0 | 2 | 100.0% | 100.0% | 100.0% |  |
| requiresSkill | 18 | 0 | 0 | 18 | 100.0% | 100.0% | 100.0% | PASS |

## Per-Domain Metrics

| Domain | TP | FP | N | Precision | Status |
|--------|----|----|---|-----------|--------|
| education | 6 | 0 | 6 | 100.0% | PASS |
| ethics | 7 | 1 | 8 | 87.5% | PASS |
| legal | 10 | 0 | 10 | 100.0% | PASS |
| operations | 15 | 1 | 16 | 93.8% | PASS |
| quality | 11 | 0 | 11 | 100.0% | PASS |
| technology | 16 | 0 | 16 | 100.0% | PASS |