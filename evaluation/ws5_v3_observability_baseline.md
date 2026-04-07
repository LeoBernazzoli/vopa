# WS5 V3 Observability Baseline

## Date
2026-02-17

## Changes from V2

### performedBy Filter Relaxation
- Added `PERFORMED_BY_ACTIVE_VERBS_IT`: 12 Italian active-voice verbs (gestisce, esegue, conduce, coordina, supervisiona, dirige, guida, sovraintende, cura, presiede, compete a, provvede a)
- Active-voice proximity window: 100 chars between verb and role token
- Passive binding verbs unchanged (regression safe)

### relatedTo Filter Relaxation
- Confidence threshold: 0.85 → 0.82
- 8 new Italian link keywords: si integrano, si completano, sono complementari, interagiscono con, ha un impatto su, influenza, coesiste con, è strettamente correlato a
- Proximity window: 150 → 200 chars
- Upstream demotion: conditional on confidence >= 0.90 (was unconditional)

### Holdout Expansion
- 7 → 15 holdout documents (8 new: retail, logistics, pharma, education, hospitality, construction, banking, IT governance)
- Golden set: 368 → 413 entries

## Monitoring Thresholds
- Global precision: >= 93% (gate)
- Per-predicate precision (performedBy, relatedTo): >= 85%
- Precision CI lower: >= 88%
- Reject rate: <= 30%
- performedBy recall: > 0% (at least 1 TP on dev)
- relatedTo recall: > 0% (at least 1 TP on dev)

## Alert Conditions
- performedBy precision drops below 80% → shrink active verb proximity from 100 to 60 chars
- relatedTo precision drops below 82% → revert confidence from 0.82 to 0.84
- Global precision drops below 90% → revert all relatedTo changes, keep performedBy
- Any existing predicate (hasDomain, partOf, prerequisiteOf, requiresSkill, measuredBy) regresses > 2pp

## Test Coverage
- Tier A (new WS5 V3 files): PASS — 81 tests (test_ws5_predicate_quality_filter.py + test_ws5_v3_performedby_recall.py + test_ws5_v3_relatedto_recall.py + test_ws5_v3_relatedto_demotion.py + test_ws5_v3_holdout_expansion.py)
- Tier B (all WS5 files): PASS — 518 passed, 3 xfailed (33 test files, including benchmark_wiring which required pyshacl import guard fix)
- Tier C (full regression): PASS — 1563 passed, 1 skipped, 3 xfailed

## Fixes Applied During V3 Regression
1. `shacl_validator.py`: Made `pyshacl` import optional (try/except) so test collection succeeds without the optional pyshacl package installed
2. `test_ws5_v2_relatedto_precision.py`: Updated `test_relatedto_confidence_below_085_rejected` → `test_relatedto_confidence_below_082_rejected` (confidence=0.83 → 0.80) to match V3 lowered threshold; updated `test_relatedto_confidence_exactly_085_proceeds_to_content_checks` → `test_relatedto_confidence_exactly_082_proceeds_to_content_checks` (confidence=0.85 → 0.82)
