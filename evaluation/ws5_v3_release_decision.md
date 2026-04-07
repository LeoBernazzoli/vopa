# WS5 V3 Release Decision

## Date
2026-02-17

## Scope
performedBy + relatedTo recall recovery. assessedBy + atLevel deferred to V4.

## Gate Results

### Unit Tests
- Tier A (new files): PASS — 81 tests
- Tier B (all WS5): PASS — 518 passed, 3 xfailed
- Tier C (full regression): PASS — 1563 passed, 1 skipped, 3 xfailed

### Precision Gates (pending benchmark run)
- Global precision: TBD (gate: >= 93%)
- performedBy precision: TBD (gate: >= 85%)
- relatedTo precision: TBD (gate: >= 85%)
- Precision CI lower: TBD (gate: >= 88%)
- Reject rate: TBD (gate: <= 30%)

### Recall Gates (pending benchmark run)
- performedBy TP on dev: TBD (gate: > 0)
- relatedTo TP on dev: TBD (gate: > 0)

### Existing Predicate Regression
- TBD (requires benchmark run)

## Decision
**CONDITIONAL GO** — Unit tests pass. Precision/recall gates require live benchmark run (ws5_v3_compute_gates.py) against collected triples.

## Fallback Plan
- performedBy precision < 80% → shrink active verb proximity 100 → 60 chars
- relatedTo precision < 82% → revert confidence 0.82 → 0.84
- Global precision < 90% → revert all relatedTo changes, keep performedBy

## Changes Delivered
1. predicate_quality_filter.py: PERFORMED_BY_ACTIVE_VERBS_IT + active-voice check in _check_performed_by()
2. predicate_quality_filter.py: RELATED_TO confidence 0.82, 8 new keywords, proximity 200
3. mapping_client.py: HIGH_CONFIDENCE_DEMOTION_THRESHOLD = 0.90 in _demote_relatedto_triples()
4. 8 new benchmark documents (doc_23 through doc_30)
5. ws5_v3_split_manifest.json (15+15 split)
6. ws5_v3_golden_set.json (413 entries)
7. ws5_v3_compute_gates.py
8. 4 new test files (~58 tests)
9. shacl_validator.py: optional pyshacl import (try/except) to unblock test collection
10. test_ws5_v2_relatedto_precision.py: updated confidence threshold tests to reflect V3 lowered threshold (0.85 → 0.82)
