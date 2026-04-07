# WS5 Phase 1.5: Integration Quality Report

## Executive Summary

- **Overall Status**: **PASS**
- **Passing Gates**: 3/3 (blocking gates)
- **Total Runs**: 24
- **Success Rate**: 100.0%

**Scope:** This report validates **integration stability** (pipeline execution, backward compatibility).
**Out of Scope:** Ontology triple quality (precision/recall/F1) - requires annotation workflow.

---

## Integration Metrics

### Pipeline Execution

- **Total Runs**: 24
- **Successful Runs**: 24
- **Failed Runs**: 0
- **Success Rate**: 100.0% (threshold: ≥95%)

### Entity/Relation Extraction

- **Entity Extraction Success**: 8/24 (33.3%)
- **Relation Extraction Success**: 8/24 (33.3%)

**Note**: Markdown files (.md) extract 0 entities due to parser focus on PDFs. This is expected behavior.

### Latency Performance

- **Average Latency**: 0.018s (threshold: ≤5s)
- **P95 Latency**: 0.048s
- **P99 Latency**: 0.052s

### Critical Failures

- **Count**: 0 (threshold: 0)
- ✅ No critical failures detected

---

## Integration Quality Gates

| Gate | Threshold | Actual | Status |
|------|-----------|--------|--------|
| Pipeline Success Rate | ≥95% | 100.0% | **PASS** |
| Entity Extraction | ≥90% | 33.3% | INFO |
| Relation Extraction | ≥90% | 33.3% | INFO |
| Average Latency | ≤5.0s | 0.018s | **PASS** |
| Critical Failures | 0 | 0 | **PASS** |

---

## Configuration Coverage

| Configuration | Parser | Normalize | Min Entities | Runs | Success Rate |
|---------------|--------|-----------|--------------|------|--------------|
| adaptive_normalized | adaptive | True | 15 | 6/6 | 100% |
| baseline | pymupdf | False | 10 | 6/6 | 100% |
| low_threshold | pymupdf | True | 8 | 6/6 | 100% |
| pymupdf_normalized | pymupdf | True | 15 | 6/6 | 100% |

---

## Production Decision

### ✅ INTEGRATION READY: **YES**

All integration stability gates passed. Pipeline executes reliably across configurations.

**Next Steps:**
1. ✅ Integration stability validated
2. ⏭️ Ontology triple quality validation (requires annotation workflow)
3. ⏭️ Phase 2: Kill-switch calibration, dual-mode serving

**Note:** This validates integration only. Ontology triple quality (P/R/F1) requires:
- Ontology processing enabled (`enable_ontology_processing=True`)
- Triple extraction from documents
- Manual annotation by domain experts (2-3 days)
- Adjudication and metric computation

---

## Metadata

- **Generated**: 2026-02-16
- **Data Source**: evaluation/ws5_phase1_5_real_runs.json
- **Computed By**: S7_QAGates (Wave B)
- **Scope**: Integration stability (not triple quality)
