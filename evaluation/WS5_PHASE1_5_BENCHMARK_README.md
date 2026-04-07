# WS5 Phase 1.5 - Real Document Benchmark Execution Guide

## Overview

This directory contains scripts for executing the real-world benchmark validation of the WS5 ontology integration, as required by Phase 1.5 (Wave B).

## Objectives

1. Execute full ingestion pipeline on **20+ real documents**
2. Collect run metadata for every execution
3. Measure latency metrics (p50/p95/p99) per stage and overall
4. Generate success/failure breakdown by stage
5. Validate ontology integration quality gates on real data

## Prerequisites

### Wave A Must Be Complete

The following Wave A tasks must be completed before running this benchmark:

- ✅ S1: Pipeline ontology stages wired (territory, mapping, validation, repair)
- ✅ S2: Mapping schema lock + retry implemented
- ✅ S3: SHACL/cycle validation + repair loop integrated
- ✅ S4: Run metadata persistence in `v14_pipeline_runs` table
- ✅ S5: Serving policy enforcement (known + validated only)

### Database Migration

Ensure migration `v14_002_pipeline_runs.py` is applied:

```bash
uv run alembic upgrade head
```

### Document Requirements

Minimum **20 documents** with the following characteristics:

- **Mixed complexity**: Simple procedures + complex manuals
- **Realistic content**: Actual training/SOP materials (not lorem ipsum)
- **Supported formats**: PDF, DOCX, Markdown, HTML
- **Size range**: 1 KB - 100 MB per document
- **Quality**: Real organizational content (preferred) or public domain training materials

## Usage

### Step 1: Find/Validate Documents

Use the discovery script to check document availability:

```bash
# Scan a directory
python evaluation/find_benchmark_documents.py --scan /path/to/documents/

# Multiple directories
python evaluation/find_benchmark_documents.py --scan tests/test_v14/fixtures/ ~/training_docs/

# Generate document list
python evaluation/find_benchmark_documents.py \
  --scan /path/to/documents/ \
  --output-list evaluation/benchmark_documents.txt
```

**Output:**
- Document count and breakdown by type
- Size statistics
- Validation result (✓ if ≥20 documents)
- Optional: document list file for pipeline input

### Step 2: Run Benchmark

Execute the full ingestion benchmark:

```bash
# Basic usage (20+ documents required)
python evaluation/run_real_benchmark.py \
  --documents /path/to/doc1.pdf /path/to/doc2.pdf ... \
  --output evaluation/ws5_phase1_5_real_runs.json \
  --latency-report evaluation/ws5_phase1_5_latency_report.md

# Using document list from Step 1
python evaluation/run_real_benchmark.py \
  --documents $(cat evaluation/benchmark_documents.txt) \
  --parser adaptive \
  --normalize \
  --min-entities 15

# Specific parser selection
python evaluation/run_real_benchmark.py \
  --documents *.pdf \
  --parser mistral  # Use Mistral OCR for scanned documents
```

**Parameters:**
- `--documents`: Paths to documents (must be ≥20)
- `--output`: JSON file for run results (default: `ws5_phase1_5_real_runs.json`)
- `--latency-report`: Markdown file for latency metrics (default: `ws5_phase1_5_latency_report.md`)
- `--parser`: Parser to use (`pymupdf`, `adaptive`, `mistral`, `dotsocr`)
- `--normalize`: Enable entity normalization (recommended)
- `--min-entities`: Minimum entities after normalization (default: 15)

### Step 3: Review Results

Check the output files:

**Run Results (`ws5_phase1_5_real_runs.json`):**
- Per-document run status (success/failure)
- Stage-level metrics (if instrumented)
- Entity/relation/chunk counts
- Total ingestion time
- Error messages for failures

**Latency Report (`ws5_phase1_5_latency_report.md`):**
- Overall latency: mean, median (p50), p95, p99, min, max
- Per-stage latency breakdown (if available)
- Failure breakdown by error type

## Expected Outputs

### Success Criteria

For Wave B (S6) to be complete:

1. **Document count**: ≥20 real documents ingested
2. **Output files generated**:
   - `evaluation/ws5_phase1_5_real_runs.json` (run data)
   - `evaluation/ws5_phase1_5_latency_report.md` (performance metrics)
3. **Metrics captured**:
   - Success/failure rate by stage
   - p50/p95/p99 latency for overall and per-stage
   - Entity/relation counts per document
4. **Run metadata persisted**: Each run saved to `v14_pipeline_runs` table

### Acceptance Thresholds

While S6 focuses on *execution* and *data collection*, the following are informational targets (S7 will validate):

- Success rate: ≥80% (informational)
- Average latency: <60s per document (informational)
- Entity extraction rate: ≥10 entities/document (informational)

**Note:** Quality gate validation (precision/recall/F1) is performed by S7 in parallel.

## Troubleshooting

### Insufficient Documents

**Problem:** Only 3 fixture documents exist in `tests/test_v14/fixtures/`

**Solutions:**
1. Ask user for 20+ real training/SOP documents
2. Use public domain training materials (e.g., safety procedures, technical manuals)
3. Generate synthetic variants (not recommended for authentic validation)

### Pipeline Failures

**Common issues:**
- **Parser errors**: Try different parser (`--parser adaptive` or `--parser mistral`)
- **Timeout errors**: Check LLM API availability and rate limits
- **Schema validation errors**: Verify Wave A (S2) schema lock is implemented
- **Missing ontology stages**: Verify Wave A (S1) pipeline wiring is complete

**Debugging:**
```bash
# Enable verbose logging
VOPA_LOG_LEVEL=DEBUG python evaluation/run_real_benchmark.py --documents ...

# Test single document first
python evaluation/run_real_benchmark.py --documents single_test.pdf
```

### Missing Stage Timings

If per-stage latencies are not captured, add instrumentation to `IngestionPipeline`:

```python
# In src/vopa/v14/ingestion/pipeline.py
self.stage_timings = {}

def _stage_example(self):
    t0 = time.time()
    # ... stage logic ...
    self.stage_timings["example_stage"] = time.time() - t0
```

## Integration with Wave B

S6 (this script) runs in parallel with S7 (quality gates):

- **S6 output** → `ws5_phase1_5_real_runs.json` (raw run data)
- **S7 input** ← `ws5_phase1_5_real_runs.json` (compute quality metrics)
- **S7 output** → `ws5_phase1_5_quality_gates.md` (pass/fail table)

Both must complete before Wave C (S8 regression + release decision).

## Contact

For issues or questions:
- Check Wave A completion status with team lead
- Review WS5 Phase 1 report: `evaluation/ws5_phase1_benchmark.md`
- Refer to execution plan: `docs/WS5_PHASE1_5_ONE_SHOT_EXECUTION.md`
