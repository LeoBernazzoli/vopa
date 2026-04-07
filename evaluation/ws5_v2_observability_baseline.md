# WS5 V2 Observability Baseline

**Pipeline version:** V2
**Established:** 2026-02-17
**Status:** ACTIVE — this is the reference baseline for all future monitoring comparisons.

All future benchmark runs must be diffed against these numbers. A regression is defined as any metric crossing an alert threshold defined in `docs/WS5_V2_MONITORING_SPEC.md`, or as any metric declining more than 3 pp from the values recorded here without a documented explanation.

---

## Corpus

| Item | Value |
|------|-------|
| Total documents | 22 |
| Dev documents | 15 |
| Holdout documents | 7 |
| Total pipeline triples (post-filter) | 178 |
| Dev triples (post-filter) | 111 |
| Holdout triples (post-filter) | 67 |
| Golden set total entries | 368 |
| Golden set — CORRECT | 315 |
| Golden set — INCORRECT | 53 |
| Global Cohen's kappa | 92.3% |

Source files:
- `evaluation/ws5_v2_all_triples.json`
- `evaluation/ws5_v2_golden_set.json`
- `evaluation/ws5_v2_split_manifest.json`
- `evaluation/ws5_v2_dataset_manifest.json`

---

## Global Metrics (All 22 Documents)

| Metric | Value |
|--------|-------|
| Precision | 96.6% |
| Precision CI lower (95%) | 91.9% |
| Recall | 54.6% |
| F1 | 69.8% |
| TP | 172 |
| FP | 6 |
| FN | 143 |
| Reject rate | 18.0% |

---

## Dev Split (15 Documents)

| Metric | Value |
|--------|-------|
| Precision | 96.4% |
| Precision CI lower (95%) | 91.9% |
| Recall | 42.8% |
| F1 | 59.3% |
| TP | 107 |
| FP | 4 |
| FN | 143 |
| Reject rate | 18.0% |

---

## Holdout Split (7 Documents)

| Metric | Value |
|--------|-------|
| Precision | 97.0% |
| Precision CI lower (95%) | 92.5% |
| Recall | 100.0% |
| F1 | 98.5% |
| TP | 65 |
| FP | 2 |
| FN | 0 |
| Reject rate | 18.0% |

> Note: Holdout recall is 100% because the holdout golden set contains only doc-anchored entries (triples where the pipeline document ID matches). This is a structural property of the split design, not a real-world recall ceiling. The dev recall of 42.8% is the operationally relevant recall figure.

---

## Dev-Holdout Delta

| Metric | Dev | Holdout | Delta | Status |
|--------|-----|---------|-------|--------|
| Precision | 96.4% | 97.0% | 0.6 pp | OK |
| Recall | 42.8% | 100.0% | 57.2 pp | Structural artifact (see note above) |
| F1 | 59.3% | 98.5% | 39.2 pp | Structural artifact (see note above) |

The monitored delta gate (R1, threshold 5 pp) applies to **precision only**. Baseline precision delta: **0.6 pp**.

---

## Per-Predicate Precision (Dev Split)

Predicates with n >= 8 are subject to the 85% gate. Predicates with n < 8 are monitored but not gated.

| Predicate | TP | FP | FN | n | Precision | Recall | F1 | Gated (n>=8) | Gate status |
|-----------|----|----|----|----|-----------|--------|-----|--------------|-------------|
| hasDomain | 26 | 1 | 23 | 50 | 96.3% | 53.1% | 68.4% | Yes | PASS |
| partOf | 25 | 2 | 19 | 46 | 92.6% | 56.8% | 70.4% | Yes | PASS |
| prerequisiteOf | 18 | 0 | 16 | 34 | 100.0% | 52.9% | 69.2% | Yes | PASS |
| requiresSkill | 33 | 1 | 21 | 55 | 97.1% | 61.1% | 75.0% | Yes | PASS |
| measuredBy | 5 | 0 | 14 | 19 | 100.0% | 26.3% | 41.7% | Yes | PASS |
| assessedBy | 0 | 0 | 10 | 10 | 0.0% | 0.0% | 0.0% | Yes | FAIL (0 pipeline triples emitted) |
| atLevel | 0 | 0 | 14 | 14 | 0.0% | 0.0% | 0.0% | Yes | FAIL (0 pipeline triples emitted) |
| performedBy | 0 | 0 | 8 | 8 | 0.0% | 0.0% | 0.0% | Yes | FAIL (0 pipeline triples emitted) |
| relatedTo | 0 | 0 | 9 | 9 | 0.0% | 0.0% | 0.0% | Yes | FAIL (0 pipeline triples emitted) |
| governedBy | 0 | 0 | 6 | 6 | — | — | — | No (n<8) | Not gated |
| hasResponsibility | 0 | 0 | 1 | 1 | — | — | — | No (n<8) | Not gated |
| usesTool | 0 | 0 | 2 | 2 | — | — | — | No (n<8) | Not gated |

> Note: `assessedBy`, `atLevel`, `performedBy`, and `relatedTo` show 0 TP and 0 FP because the V2 filter is currently too restrictive for these predicates — the pipeline emits no candidates that pass the filter. These are tracked as known coverage gaps, not precision failures. Precision for these predicates is undefined (no denominator). The G7 gate skips predicates with TP + FP = 0. See `docs/WS5_V2_ROOT_CAUSE_ANALYSIS.md` for details.

### Predicates Passing G7 Gate (n >= 8, precision >= 85%)

| Predicate | Precision | Baseline |
|-----------|-----------|---------|
| hasDomain | 96.3% | 96.3% |
| partOf | 92.6% | 92.6% |
| prerequisiteOf | 100.0% | 100.0% |
| requiresSkill | 97.1% | 97.1% |
| measuredBy | 100.0% | 100.0% |

---

## Per-Predicate Precision (Holdout Split)

| Predicate | TP | FP | FN | n | Precision | Gate status |
|-----------|----|----|----|----|-----------|-------------|
| hasDomain | 15 | 2 | 0 | 17 | 88.2% | PASS |
| partOf | 22 | 0 | 0 | 22 | 100.0% | PASS |
| prerequisiteOf | 6 | 0 | 0 | 6 | 100.0% | Not gated (n<8) |
| requiresSkill | 18 | 0 | 0 | 18 | 100.0% | PASS |
| measuredBy | 1 | 0 | 0 | 1 | 100.0% | Not gated (n<8) |
| performedBy | 1 | 0 | 0 | 1 | 100.0% | Not gated (n<8) |
| relatedTo | 2 | 0 | 0 | 2 | 100.0% | Not gated (n<8) |

---

## Per-Domain Precision (Dev Split)

All domains at baseline are at or above the 82% gate. The two lowest are `safety` (83.3%) and `food_safety` (87.5%).

| Domain | TP | FP | n | Precision | Baseline |
|--------|----|----|---|-----------|---------|
| compliance | 10 | 1 | 11 | 90.9% | 90.9% |
| finance | 9 | 0 | 9 | 100.0% | 100.0% |
| food_safety | 7 | 1 | 8 | 87.5% | 87.5% |
| healthcare | 7 | 0 | 7 | 100.0% | 100.0% |
| hr | 7 | 0 | 7 | 100.0% | 100.0% |
| management | 15 | 0 | 15 | 100.0% | 100.0% |
| marketing | 8 | 0 | 8 | 100.0% | 100.0% |
| product | 7 | 0 | 7 | 100.0% | 100.0% |
| safety | 5 | 1 | 6 | 83.3% | 83.3% |
| sales | 6 | 0 | 6 | 100.0% | 100.0% |
| security | 6 | 1 | 7 | 85.7% | 85.7% |
| service | 6 | 0 | 6 | 100.0% | 100.0% |
| sustainability | 8 | 0 | 8 | 100.0% | 100.0% |
| technology | 6 | 0 | 6 | 100.0% | 100.0% |

> Note: `food_safety` and `safety` are the closest to the 82% gate. These domains use Italian regulatory terminology (HACCP, DPI) and are the first candidates for regression if the extraction prompts are modified.

---

## Per-Domain Precision (Holdout Split)

| Domain | TP | FP | n | Precision | Gate status |
|--------|----|----|---|-----------|-------------|
| education | 6 | 0 | 6 | 100.0% | PASS |
| ethics | 7 | 1 | 8 | 87.5% | PASS |
| legal | 10 | 0 | 10 | 100.0% | PASS |
| operations | 15 | 1 | 16 | 93.8% | PASS |
| quality | 11 | 0 | 11 | 100.0% | PASS |
| technology | 16 | 0 | 16 | 100.0% | PASS |

---

## Annotation Quality

| Metric | Value |
|--------|-------|
| V1 entries inherited | 192 |
| New triples annotated (V2) | 176 |
| Total golden set | 368 |
| V2 annotator agreement | 100% (0 disagreements) |
| V2 Cohen's kappa (new entries only) | 1.0 |
| Combined kappa (V1 + V2) | 0.923 |

---

## Quality Gate Summary at V2 Baseline

| Gate | Description | Value | Threshold | Status |
|------|-------------|-------|-----------|--------|
| G1 | Global kappa >= 80% | 92.3% | 80% | PASS |
| G3 | Global precision >= 90% | 96.6% | 90% | PASS |
| G3-CI | Precision CI lower >= 88% | 91.9% | 88% | PASS |
| G7 | Per-predicate precision >= 85% (n>=8, emitting predicates only) | 5/5 pass | 85% | PASS |
| G8 | Unknown/candidate leakage = 0 | 0 | 0 | PASS |
| R2 | No domain below 82% precision | All 20 domains pass | 82% | PASS |
| R3 | Reject rate <= 30% | 18.0% | 30% | PASS |
| R1 | Precision delta dev-holdout <= 5 pp | 0.6 pp | 5 pp | PASS |

Known open items at V2 baseline (not blocking, tracked for V3):

- `assessedBy`, `atLevel`, `performedBy`, `relatedTo`: 0 triples emitted. Precision gate vacuously passes; recall for these predicates is 0%. Coverage improvement is the primary V3 target.
- `governedBy`, `hasResponsibility`, `usesTool`: fewer than 8 examples; not gated. Precision undefined or limited-sample.
- G6 (critical relation samples >= 8): FAIL on holdout split — only 3 predicates reach n >= 8 in the holdout. Not a blocking gate for V2.

---

## How to Update This Baseline

This file must be updated whenever a new pipeline version is released and its benchmark results supersede the V2 numbers. Procedure:

1. Run the full benchmark (dev + holdout) using the scripts in `evaluation/`.
2. Verify all hard gates pass (G3, G3-CI, G7, G8, R2, R3, R1).
3. Open a PR that updates this file with the new numbers, clearly marking the previous version (e.g., add a "V2 Historical" section below).
4. Record the new version tag and date in the header of this file.
5. Update the monitoring dashboard to point to the new baseline.

Do not update this file in-place for a run that fails any hard gate.
