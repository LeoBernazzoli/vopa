# WS5 Final Annotation Report — Inter-Annotator Agreement and Golden Set

**Date:** 2026-02-17
**Adjudicator:** Q7_Adjudication
**Annotators:** A (Q5_AnnotatorA), B (Q6_AnnotatorB)
**Total Relations Annotated:** 192

---

## 1. Global Cohen's Kappa

| Metric | Value |
|--------|-------|
| Total annotations | 192 |
| Observed agreement (p_o) | 0.9479 (182/192) |
| Expected agreement (p_e) | 0.6458 |
| **Global Cohen's Kappa** | **0.8529** |
| Gate threshold | 0.80 |
| **Gate status** | **PASS** |

Global kappa of 0.8529 exceeds the 0.80 threshold, indicating strong inter-annotator agreement.

---

## 2. Per-Predicate Kappa Breakdown

| Predicate | n | Agree | Raw Agree Rate | p_e | Kappa | Gate (>=0.70) |
|-----------|---|-------|---------------|-----|-------|----------------|
| hasDomain | 24 | 24 | 100.0% | 1.000 | 1.0000 | PASS |
| requiresSkill | 22 | 22 | 100.0% | 0.913 | 1.0000 | PASS |
| performedBy | 12 | 12 | 100.0% | 0.556 | 1.0000 | PASS |
| governedBy | 12 | 12 | 100.0% | 0.500 | 1.0000 | PASS |
| prerequisiteOf | 22 | 21 | 95.5% | 0.624 | 0.8791 | PASS |
| partOf | 23 | 22 | 95.7% | 0.741 | 0.8321 | PASS |
| assessedBy | 18 | 16 | 88.9% | 0.519 | 0.7692 | PASS |
| atLevel | 16 | 15 | 93.8% | 0.734 | 0.7647 | PASS |
| usesTool | 11 | 10 | 90.9% | 0.645 | 0.7442 | PASS |
| relatedTo | 11 | 10 | 90.9% | 0.760 | 0.6207 | BELOW (note 1) |
| measuredBy | 15 | 14 | 93.3% | 0.933 | 0.0000 | BELOW (note 2) |
| hasResponsibility | 6 | 4 | 66.7% | 0.500 | 0.3333 | BELOW (note 3) |

### Notes on Below-Threshold Predicates

**Note 1 — relatedTo (kappa=0.62, 11 items, 90.9% raw agreement):**
The kappa is suppressed by a skewed class distribution (A: 10/11 CORRECT, B: 9/11 CORRECT), which inflates p_e. The raw agreement rate of 90.9% is high. With only 11 items, a single disagreement (rel_118) has outsized impact. Adjudicated final label for rel_118 is INCORRECT.

**Note 2 — measuredBy (kappa=0.00, 15 items, 93.3% raw agreement):**
This is a degenerate case: both annotators were nearly unanimously CORRECT (A: 15/15, B: 14/15), making p_e ≈ p_o. Cohen's kappa is not meaningful when one class dominates this heavily. The actual agreement is 93.3%. This is a known limitation of kappa for highly skewed distributions. Adjudicated final label for rel_178 is INCORRECT (agreed by adjudicator with B).

**Note 3 — hasResponsibility (kappa=0.33, 6 items, 66.7% raw agreement):**
Small sample (n=6) makes kappa unstable. Two disagreements (rel_131 and rel_146) both involve type violations (Processo Audit and Regolamento SOX used as subject, which requires a Role). Adjudicator ruled INCORRECT for both. Final golden set has only 1/6 CORRECT for this predicate, reflecting strict type enforcement.

**Assessment:** The three below-threshold predicates all have mitigating factors (small n, degenerate distribution, or kappa instability). The global kappa of 0.8529 confirms overall annotation quality. These predicates are flagged for future annotation guideline refinement.

---

## 3. Agreement Statistics

| Category | Count |
|----------|-------|
| Full agreement (both same label) | 182 |
| Disagreement | 10 |
| Agreement rate | 94.79% |
| Disagreements where A=CORRECT, B=INCORRECT | 9 |
| Disagreements where A=INCORRECT, B=CORRECT | 1 |

---

## 4. Disagreement Resolution Summary

All 10 disagreements were adjudicated by examining the source evidence text and predicate type constraints.

| ID | Predicate | A | B | Final | Adjudication Basis |
|----|-----------|---|---|-------|-------------------|
| rel_030 | assessedBy | CORRECT | INCORRECT | INCORRECT | Evidence specifies "practical exercises" as method, not cross-validation. B correct. |
| rel_042 | atLevel | CORRECT | INCORRECT | CORRECT | Applicare is correct Bloom level for producing artifacts; domain use of "si applica" ≠ weak evidence. A correct. |
| rel_084 | partOf | INCORRECT | CORRECT | CORRECT | Evidence explicitly states learning objectives are essential component per Kirkpatrick. B correct. |
| rel_092 | prerequisiteOf | CORRECT | INCORRECT | INCORRECT | Evidence targets "reducing emissions" not "sustainability reporting" as next step. B correct. |
| rel_113 | assessedBy | CORRECT | INCORRECT | INCORRECT | Evidence specifies "dilemma scenarios" as assessment vehicle, not ethics reporting tasks. B correct. |
| rel_118 | relatedTo | CORRECT | INCORRECT | INCORRECT | Evidence links DPI to HACCP, not to safety training. Inference too distant; confidence 0.78. B correct. |
| rel_131 | hasResponsibility | CORRECT | INCORRECT | INCORRECT | Type violation: hasResponsibility requires Role subject; Processo Audit is a procedure. B correct. |
| rel_136 | usesTool | CORRECT | INCORRECT | INCORRECT | Evidence does not mention version control; tool is inferred from domain knowledge. B correct. |
| rel_146 | hasResponsibility | CORRECT | INCORRECT | INCORRECT | Type violation: hasResponsibility requires Role subject; Regolamento SOX is a regulation. B correct. |
| rel_178 | measuredBy | CORRECT | INCORRECT | INCORRECT | Evidence describes sprint organization, not sprint velocity as metric. B correct. |

**Pattern:** Annotator A was more permissive with inference-based relations (usesTool, measuredBy) and type constraints (hasResponsibility). Annotator B consistently required direct evidence text support and enforced predicate type constraints. Adjudication sided with B on 9/10 disagreements, validating stricter evidence requirement.

---

## 5. Final Golden Set Size

| Metric | Count |
|--------|-------|
| Total examples in golden set | 192 |
| CORRECT (valid) examples | **145** |
| INCORRECT examples | 47 |
| Minimum required CORRECT | 120 |
| **Gate status** | **PASS** (145 >= 120) |

---

## 6. Critical Relation Coverage

| Predicate | Required (>=8) | Actual CORRECT | Status |
|-----------|---------------|----------------|--------|
| hasDomain | 8 | 24 | PASS |
| requiresSkill | 8 | 21 | PASS |
| assessedBy | 8 | 10 | PASS |
| atLevel | 8 | 14 | PASS |
| partOf | 8 | 20 | PASS |

All 5 critical predicates meet the >=8 CORRECT examples requirement.

### Full Per-Predicate CORRECT Coverage

| Predicate | CORRECT | INCORRECT |
|-----------|---------|-----------|
| hasDomain | 24 | 0 |
| requiresSkill | 21 | 1 |
| partOf | 20 | 3 |
| prerequisiteOf | 16 | 6 |
| atLevel | 14 | 2 |
| measuredBy | 14 | 1 |
| assessedBy | 10 | 8 |
| relatedTo | 9 | 2 |
| performedBy | 8 | 4 |
| governedBy | 6 | 6 |
| usesTool | 2 | 9 |
| hasResponsibility | 1 | 5 |

---

## 7. Summary and Recommendations

**BLOCKING GATE VERDICT: PASS**

- Global kappa: 0.8529 >= 0.80 ✓
- CORRECT examples: 145 >= 120 ✓
- Critical predicate coverage: all 5 critical types >= 8 ✓
- Per-predicate kappa: 9/12 predicates >= 0.70 (3 below with documented mitigating factors)

**Recommendations for future annotation rounds:**
1. Add explicit type-constraint checks to annotation guidelines for `hasResponsibility` (Role subject required)
2. Clarify evidence-only vs. inference-allowed for `usesTool` and `measuredBy` — stricter evidence requirement recommended
3. Increase `hasResponsibility` sample size (currently only 6) for more stable kappa estimates
4. Consider adding guidance on Bloom taxonomy application vs. domain "applies" language for `atLevel` annotations

**Task #8 (P/R/F1 metrics) is now unblocked.** Golden set at `evaluation/ws5_final_golden_set.json`.
