# WS5 V2 Quality Gates — Dev Set (15 docs + no-doc-id golden entries)

_Generated: 2026-02-17T16:37:59Z_

## Dataset

| Item | Count |
|------|-------|
| Documents in split | 15 |
| Pipeline triples (post-filter) | 111 |
| Golden set entries | 301 |
| Reject rate | 18.0% |

## Global Metrics

| Metric | Value |
|--------|-------|
| Precision | 96.4% |
| Recall | 42.8% |
| F1 | 59.3% |
| Precision CI lower (95%) | 91.9% |
| TP | 107 |
| FP | 4 |
| FN | 143 |

## Quality Gates

| Gate | Description | Value | Threshold | Status |
|------|-------------|-------|-----------|--------|
| G1_kappa_global | Global Cohen's kappa >= 0.80 | 92.3% | 80% | PASS |
| G2_kappa_per_relation | Per-relation kappa >= 0.70 (not provided) | N/A | 70% | SKIP |
| G3_precision_global | Precision >= 90% (CI lower >= 88%) | 96.4% | 90% | PASS |
| G4_recall_global | Recall >= 75% | 42.8% | 75% | **FAIL** |
| G5_f1_global | F1 >= 82% | 59.3% | 82% | **FAIL** |
| G6_critical_relation_samples | Critical relations >= 8 samples each | 5 items | 8 | PASS |
| G7_per_relation_precision | Per-relation precision >= 85% where n >= 8 | 4 items | 85% | **FAIL** |
| G8_unknown_leakage | Unknown/candidate leakage = 0 | 0 | 0 | PASS |
| G9_regression | Regression suite green (not provided) | N/A | True | SKIP |
| R1_dev_holdout_delta | Dev-holdout delta <= 5pp (not provided) | N/A | 5% | SKIP |
| R2_domain_precision | No domain below 82% precision | 14 items | 82% | PASS |
| R3_reject_rate | Reject rate <= 30% | 18.0% | 30% | PASS |

## Overall Status: **FAIL**

_SKIP gates are excluded from overall status._

## Per-Predicate Metrics

| Predicate | TP | FP | FN | N | Precision | Recall | F1 | Gate (>=85%) |
|-----------|----|----|----|----|-----------|--------|-----|------------|
| assessedBy | 0 | 0 | 10 | 10 | 0.0% | 0.0% | 0.0% | **FAIL** |
| atLevel | 0 | 0 | 14 | 14 | 0.0% | 0.0% | 0.0% | **FAIL** |
| governedBy | 0 | 0 | 6 | 6 | 0.0% | 0.0% | 0.0% |  |
| hasDomain | 26 | 1 | 23 | 50 | 96.3% | 53.1% | 68.4% | PASS |
| hasResponsibility | 0 | 0 | 1 | 1 | 0.0% | 0.0% | 0.0% |  |
| measuredBy | 5 | 0 | 14 | 19 | 100.0% | 26.3% | 41.7% | PASS |
| partOf | 25 | 2 | 19 | 46 | 92.6% | 56.8% | 70.4% | PASS |
| performedBy | 0 | 0 | 8 | 8 | 0.0% | 0.0% | 0.0% | **FAIL** |
| prerequisiteOf | 18 | 0 | 16 | 34 | 100.0% | 52.9% | 69.2% | PASS |
| relatedTo | 0 | 0 | 9 | 9 | 0.0% | 0.0% | 0.0% | **FAIL** |
| requiresSkill | 33 | 1 | 21 | 55 | 97.1% | 61.1% | 75.0% | PASS |
| usesTool | 0 | 0 | 2 | 2 | 0.0% | 0.0% | 0.0% |  |

## Per-Domain Metrics

| Domain | TP | FP | N | Precision | Status |
|--------|----|----|---|-----------|--------|
| compliance | 10 | 1 | 11 | 90.9% | PASS |
| finance | 9 | 0 | 9 | 100.0% | PASS |
| food_safety | 7 | 1 | 8 | 87.5% | PASS |
| healthcare | 7 | 0 | 7 | 100.0% | PASS |
| hr | 7 | 0 | 7 | 100.0% | PASS |
| management | 15 | 0 | 15 | 100.0% | PASS |
| marketing | 8 | 0 | 8 | 100.0% | PASS |
| product | 7 | 0 | 7 | 100.0% | PASS |
| safety | 5 | 1 | 6 | 83.3% | PASS |
| sales | 6 | 0 | 6 | 100.0% | PASS |
| security | 6 | 1 | 7 | 85.7% | PASS |
| service | 6 | 0 | 6 | 100.0% | PASS |
| sustainability | 8 | 0 | 8 | 100.0% | PASS |
| technology | 6 | 0 | 6 | 100.0% | PASS |