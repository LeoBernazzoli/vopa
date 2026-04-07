# WS5 Phase 1.5: Quality Gates Report

## Executive Summary

- **Overall Status**: **FAIL**
- **Passing Gates**: 1/5
- **Total Runs**: 88
- **Total Triples Evaluated**: 0

---

## Global Metrics

- **Precision**: 0.0% (threshold: ≥90%)
- **Recall**: 0.0% (threshold: ≥75%)
- **F1 Score**: 0.0% (threshold: ≥82%)
- **True Positives**: 0
- **False Positives**: 0
- **False Negatives**: 0

---

## Per-Relation Metrics

| Relation | Precision | Recall | F1 | TP | FP | FN | Predicted | GT | Status |
|----------|-----------|--------|----|----|----|----|-----------|-------|--------|
| hasDomain | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | 🔴 CRITICAL |
| requiresSkill | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | 🔴 CRITICAL |
| assessedBy | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | 🔴 CRITICAL |
| atLevel | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | 🔴 CRITICAL |
| partOf | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | 🔴 CRITICAL |
| prerequisiteOf | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| relatedTo | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| exemplifiedBy | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| hasLearningObjective | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| hasEvidenceSpan | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| hasAuthor | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |
| hasTimestamp | 0.0% | 0.0% | 0.0% | 0 | 0 | 0 | 0 | 0 | ✅ |

---

## Hard Quality Gates

| Gate | Threshold | Actual | Status |
|------|-----------|--------|--------|
| Global Precision | ≥90% | 0.0% | **FAIL** |
| Global Recall | ≥75% | 0.0% | **FAIL** |
| Global F1 | ≥82% | 0.0% | **FAIL** |
| Critical Relations (5) | Each ≥8 samples | FAILURES | **FAIL** |
| Relations (≥8 samples) | Precision ≥85% | All pass | **PASS** |

### Critical Relation Coverage Failures

| Relation | Sample Count | Required |
|----------|--------------|----------|
| hasDomain | 0 | 8 |
| requiresSkill | 0 | 8 |
| assessedBy | 0 | 8 |
| atLevel | 0 | 8 |
| partOf | 0 | 8 |

---

## Failure Rates (Informational)

- **Parse Failures**: 0 (0.0%)
- **Schema Failures**: 0 (0.0%)
- **SHACL Failures**: 0 (0.0%)
- **Total Attempts**: 0

**Acceptable Thresholds:**
- Parse failures: < 5%
- Schema failures: < 10%
- SHACL failures: < 25%

---

## Production Decision

### 🔴 PRODUCTION CANDIDATE: **NO**

One or more hard quality gates failed. Blockers must be resolved before production deployment.

**Next Steps:**
1. Analyze failure patterns in run metadata
2. Iterate on prompts/SHACL constraints
3. Re-run validation on fixed system

---

## Metadata

- **Generated**: 2026-02-16
- **Data Source**: evaluation/ws5_phase1_5_real_runs.json
- **Computed By**: S7_QAGates (Wave B)
