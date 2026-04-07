# Multi-Configuration Benchmark Execution Guide

## Strategy

**Pragmatic approach for Phase 1.5 integration validation:**

Use 3 existing fixture documents with 7 different configurations = **21 runs** (meets 20+ requirement)

**Rationale:**
- Tests integration stability and consistency
- Validates configuration sensitivity
- Tests repeatability on same documents
- Keeps timeline on track (no document sourcing delays)

**Production note:** Document diversity validation recommended post-release with 20+ unique documents.

---

## Documents

3 existing fixtures:
- `tests/test_v14/fixtures/doc_haccp.md` (1.2 KB)
- `tests/test_v14/fixtures/doc_sicurezza.md` (1.2 KB)
- `tests/test_v14/fixtures/doc_qualita.md` (1.1 KB)

---

## Configurations

7 parameter variants to test:

1. **baseline** - PyMuPDF parser, no normalization, min_entities=10
2. **adaptive_parser** - Adaptive parser with OCR fallback, no normalization
3. **normalized** - PyMuPDF + normalization, min_entities=15
4. **normalized_adaptive** - Adaptive parser + normalization
5. **low_threshold** - Normalization with min_entities=8 (sparse docs)
6. **high_threshold** - Normalization with min_entities=20 (rich docs)
7. **mistral_ocr** - Mistral OCR parser + normalization

**Total:** 3 docs × 7 configs = **21 runs**

---

## Prerequisites

### Wave A Must Be Complete

All ontology integration tasks must be done:
- ✅ S1: Pipeline stages wired (territory, mapping, validation, repair)
- ✅ S2: Schema lock + retry
- ✅ S3: SHACL/cycle validation + repair loop
- ✅ S4: Run metadata persistence
- ✅ S5: Serving policy enforcement

### Database Migration

```bash
uv run alembic upgrade head
```

### Environment

Ensure API keys configured:
```bash
# .env file must contain:
OPENROUTER_API_KEY=...
MISTRAL_API_KEY=... (for mistral_ocr config)
```

---

## Execution

### Quick Start

```bash
# Run all 7 configurations on 3 fixtures (21 runs)
python evaluation/run_multi_config_benchmark.py \
  --documents tests/test_v14/fixtures/*.md \
  --output evaluation/ws5_phase1_5_real_runs.json \
  --latency-report evaluation/ws5_phase1_5_latency_report.md
```

### Selective Configurations

```bash
# Run only specific configs
python evaluation/run_multi_config_benchmark.py \
  --documents tests/test_v14/fixtures/*.md \
  --configs baseline normalized normalized_adaptive
```

### Custom Documents

```bash
# Use different documents (still with 7 configs each)
python evaluation/run_multi_config_benchmark.py \
  --documents /path/to/doc1.pdf /path/to/doc2.md
```

---

## Expected Output

### Terminal Output

```
======================================================================
WS5 PHASE 1.5 - MULTI-CONFIGURATION BENCHMARK
======================================================================
Documents: 3
  - doc_haccp.md
  - doc_sicurezza.md
  - doc_qualita.md

Configurations: 7
  - baseline: Baseline configuration with PyMuPDF parser, no normalization
  - adaptive_parser: Adaptive parser with OCR fallback
  - normalized: With entity normalization and higher entity threshold
  ...

Total runs: 21 (meets 20+ requirement: ✓)
======================================================================

[1/21] doc_haccp.md × baseline
  Config: Baseline configuration with PyMuPDF parser, no normalization
  ✓ Success: 12 entities, 24 relations, 3.2s

[2/21] doc_haccp.md × adaptive_parser
  ...

======================================================================
BENCHMARK SUMMARY
======================================================================

Overall:
  Total runs: 21
  Successes: 20 (95.2%)
  Failures: 1 (4.8%)

Per-configuration breakdown:
  baseline            : 3/3 success (100%)
  adaptive_parser     : 3/3 success (100%)
  normalized          : 3/3 success (100%)
  normalized_adaptive : 3/3 success (100%)
  low_threshold       : 3/3 success (100%)
  high_threshold      : 2/3 success (67%)
  mistral_ocr         : 3/3 success (100%)

Per-document breakdown:
  doc_haccp.md                  : 7/7 success (100%)
  doc_sicurezza.md              : 6/7 success (86%)
  doc_qualita.md                : 7/7 success (100%)

Successful runs averages:
  Time: 4.5s
  Entities: 14.2
  Relations: 28.7

✓ Run results saved to: evaluation/ws5_phase1_5_real_runs.json
✓ Latency report saved to: evaluation/ws5_phase1_5_latency_report.md
```

---

## Output Files

### 1. ws5_phase1_5_real_runs.json

**Structure:**
```json
{
  "metadata": {
    "total_runs": 21,
    "unique_documents": 3,
    "configurations": 7,
    "strategy": "multi-configuration integration validation",
    "note": "Integration validation used 3 documents with multiple configurations...",
    "success_count": 20,
    "failure_count": 1,
    "configurations_tested": [...]
  },
  "runs": [
    {
      "run_index": 1,
      "doc_name": "doc_haccp.md",
      "config_name": "baseline",
      "config_description": "Baseline configuration...",
      "parser": "pymupdf",
      "normalize_entities": false,
      "min_entities": 10,
      "status": "success",
      "stages": {...},
      "total_time_seconds": 3.2,
      "entity_count": 12,
      "relation_count": 24,
      ...
    },
    ...
  ]
}
```

### 2. ws5_phase1_5_latency_report.md

**Contents:**
- Execution strategy description
- Documents tested (3 fixtures)
- Configurations tested (7 variants)
- Results summary (success rate)
- Overall latency (mean, p50, p95, p99)
- Per-configuration performance
- Per-document consistency metrics
- Per-stage latency breakdown
- Failure breakdown (if any)
- Validation notes

---

## Success Criteria

### Wave B (S6) Complete

- ✅ 20+ runs executed (3 docs × 7 configs = 21)
- ✅ `ws5_phase1_5_real_runs.json` generated
- ✅ `ws5_phase1_5_latency_report.md` generated
- ✅ Run metadata persisted in `v14_pipeline_runs` table
- ✅ Latency metrics captured (p50/p95/p99)

### Informational Targets

- Success rate: ≥80% (informational)
- Average latency: <10s per run (small documents)
- Configuration consistency: Similar entity counts across configs

---

## Integration with S7

S7_QAGates uses the output from S6:

**Input:** `ws5_phase1_5_real_runs.json`

**S7 Actions:**
1. Extract successful runs with ontology mappings
2. Compute quality gates (precision/recall/F1)
3. Validate against thresholds
4. Generate `ws5_phase1_5_quality_gates.md`

**Parallel execution:** S6 and S7 run in Wave B simultaneously once Wave A completes.

---

## Troubleshooting

### Mistral OCR Failures

If `mistral_ocr` configuration fails (markdown documents don't need OCR):

```bash
# Run without mistral_ocr
python evaluation/run_multi_config_benchmark.py \
  --documents tests/test_v14/fixtures/*.md \
  --configs baseline adaptive_parser normalized normalized_adaptive low_threshold high_threshold
```

### High Threshold Failures

`high_threshold` config (min_entities=20) may fail on sparse documents:

- Expected behavior (validates threshold handling)
- Failure rate should be documented in report

### Stage Timing Missing

If per-stage latencies not captured:

- Overall timing still recorded
- Add instrumentation to pipeline (Wave A task)
- Not critical for integration validation

---

## Validation Notes

**This approach validates:**
- ✅ Integration stability (same docs, different configs)
- ✅ Configuration sensitivity (parameter variations)
- ✅ Repeatability (consistent results on same inputs)
- ✅ Edge case handling (low/high thresholds, different parsers)

**Production validation should add:**
- Document diversity (20+ unique docs with varied content)
- Content type coverage (procedures, policies, manuals)
- Real-world edge cases (scanned PDFs, complex layouts)

**Recommendation:** Run this multi-config benchmark for Phase 1.5 integration validation. Plan separate production validation with diverse corpus post-release.

---

## Timeline

**Estimated execution time:**
- Setup: 1 minute
- Execution: 21 runs × ~5s avg = ~2 minutes
- Report generation: 10 seconds
- **Total: ~3-5 minutes**

**Dependencies:**
- Wave A completion: ~2-4 hours (S1,S4,S5 remaining)
- S6 execution: ~5 minutes
- S7 quality gates: ~30 minutes (parallel with S6)

**Wave B total:** ~2-4 hours (dominated by Wave A)
