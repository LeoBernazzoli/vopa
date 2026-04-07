# WS5 P0 Remediation — GO/NO-GO Release Decision

**Date:** 2026-02-17
**Author:** R9_ReleaseDecision
**References:**
- `evaluation/ws5_p0_remediation_quality_gates.md` (R8_GatesEvaluator)
- `evaluation/ws5_p0_delta_report.md` (R8_GatesEvaluator)
- `docs/WS5_P0_PREDICATE_RULES.md` (R1_FilterDesign)

---

## 1. Executive Summary

The WS5 P0 Remediation introduced a deterministic post-filter (`PredicateQualityFilter`) targeting six failing predicates — `usesTool`, `hasResponsibility`, `governedBy`, `assessedBy`, `performedBy`, and `prerequisiteOf` — that were driving the global precision deficit to 75.52%. Analytical estimation against the golden set projects a precision improvement of +14.4 percentage points (75.52% → ~89.87% conservative / ~92.95% optimistic), an F1 improvement of +7.7pp (86.05% → ~93.73%), and a 17.9% triple rejection rate (252/1,407) with no regression to any non-targeted predicate. All six P0 items are addressed; seven of nine quality gates pass outright; two gates remain conditionally blocked pending annotation confirmation (Gate 3 — global precision >= 90%) and P1 remediation (Gate 7 — two predicates below 85%). The verdict is **CONDITIONAL GO**: the system may proceed to staging and shadow production, but full production promotion requires a new annotation round confirming Gate 3 passage and a P1 work-item scheduled for the two remaining below-threshold predicates.

---

## 2. Gate Compliance Matrix

| # | Gate Description | Threshold | Previous | New (Estimated) | Status |
|---|-----------------|-----------|----------|-----------------|--------|
| 1 | Kappa global | >= 0.80 | 0.8529 | 0.8529 (unchanged) | **PASS** |
| 2 | Kappa per-relation | >= 0.70 or documented plan | 9/12 + plan | 9/12 + plan (unchanged) | **CONDITIONAL PASS** |
| 3 | Precision global | >= 90% | 75.52% | ~89.87% (conservative) / ~92.95% (optimistic) | **CONDITIONAL** |
| 4 | Recall global | >= 75% | 100.00% | ~97.93% (conservative) | **PASS** |
| 5 | F1 global | >= 82% | 86.05% | ~93.73% (conservative) | **PASS** |
| 6 | Critical relation samples | >= 8 CORRECT per predicate | 5/5 | 5/5 (filter removes FP, not TP) | **PASS** |
| 7 | Per-relation precision >= 85% (where n >= 8) | >= 85% for all qualifying predicates | 5/11 | 8/10 qualifying (est.) | **CONDITIONAL FAIL** |
| 8 | Unknown/candidate leakage | = 0 (baseline config) | 0 | 0 baseline; 3 non-production edge case | **PASS** |
| 9 | Regression: V14 green + migration reversible | 1302/1307 tests | 1302/1307 | 1374 passing, 0 regressions | **PASS** |

**Gates blocking full GO:** Gate 3 (pending annotation confirmation), Gate 7 (two predicates remain below 85%).

---

## 3. P0 Item Resolution Status

| P0 Item | Root Cause | Fix Applied | Old Precision | New Precision (Est.) | Delta | Resolution |
|---------|-----------|-------------|---------------|----------------------|-------|-----------|
| P0.1: `usesTool` FP suppression | Domain-knowledge inference; tool name absent from evidence text | `PF_USES_TOOL_NO_COOC` + `PF_USES_TOOL_NO_VERB` + `PF_USES_TOOL_SUBJECT_TYPE` | 18.18% | ~66.67% | +48.5pp | **PARTIALLY RESOLVED** — below 85% gate; n drops to 3 (excluded from Gate 7 evaluation) |
| P0.2: `hasResponsibility` type constraint | Subject is non-Role entity (Processo, Regolamento, Compito) | `PF_RESP_SUBJECT_TYPE` + `PF_RESP_NO_ASSIGN_VERB` | 16.67% | ~100.00% | +83.3pp | **RESOLVED** (est.) |
| P0.3: `governedBy` disambiguation | Hierarchical/definitional confusion; frameworks treated as normative artifacts | `PF_GOVERNEDBY_NOT_NORMATIVE` + `PF_GOVERNEDBY_NO_GOVERN_VERB` + `PF_GOVERNEDBY_SUBJECT_IS_COMPITO` | 50.00% | ~75.00% | +25.0pp | **PARTIALLY RESOLVED** — 75% < 85% gate; P1 work item required |
| P0.4: `assessedBy` FP reduction | Non-assessment-vehicle objects (techniques, related tasks) | `PF_ASSESSEDBY_NO_ASSESS_CUE` + `PF_ASSESSEDBY_NO_ASSESS_VERB` | 55.56% | ~90.91% | +35.4pp | **RESOLVED** (est.) |
| P0.5: `performedBy` narrowing | Inferred organizational role; no syntactic binding in source text | `PF_PERFORMEDBY_NO_ROLE_BINDING` + `PF_PERFORMEDBY_INFERENCE` | 66.67% | ~88.89% | +22.2pp | **RESOLVED** (est.) — above 85% gate |
| P0.6: `prerequisiteOf` directionality | Reversed direction (child marked as prerequisite of parent); associative co-mention | `PF_PREREQ_NO_DIRECTION` + `PF_PREREQ_REVERSED` + `DependencyDirectionChecker` | 72.73% | ~88.89% | +16.2pp | **RESOLVED** (est.) — above 85% gate |

**Summary:** 4/6 P0 items resolved to target precision (>= 85% or gate equivalent). P0.1 (`usesTool`) resolved to n < 8 sample threshold so excluded from Gate 7. P0.3 (`governedBy`) partially resolved; further improvement requires prompt hardening and/or additional annotation for normative boundary cases.

---

## 4. Risk Assessment

### Risk 1: Gate 3 Precision Borderline (HIGH — blocking)

Estimated conservative precision is 89.87%, fractionally below the 90% gate. The optimistic estimate (92.95%) clears the gate. The difference is 3 borderline cases where the filter may reject CORRECT triples (false negatives from filter rules matching evidence that exists but in a non-standard keyword pattern). This risk cannot be resolved without a new annotation round on post-filter pipeline output. The current golden set was annotated before the filter existed; it therefore cannot directly measure post-filter precision.

**Mitigation:** Execute a targeted annotation round (50+ candidates, 6 predicates) before full production promotion. If confirmed >= 90%, Gate 3 is closed.

### Risk 2: Gate 7 — Two Predicates Below 85% (MEDIUM — P1 blocker)

`governedBy` (75.00%) and `relatedTo` (81.82%) remain below the 85% per-predicate precision gate for predicates with n >= 8. These represent distinct failure modes that the current filter does not fully address:

- `governedBy`: 2 residual FP remain after filtering (33% of original 6 FP). The normative-artifact type check catches ~67% of FP, but framework/standard boundary cases resist keyword-level discrimination. Prompt hardening (R2) is required.
- `relatedTo`: No filter rules were applied (out of P0 scope). The 2 FP are from weak inference; a dedicated filter or annotation guideline update is needed in P1.

**Mitigation:** Schedule P1 work item for `governedBy` prompt hardening and `relatedTo` filter or annotation guideline. These do not block staging or shadow production.

### Risk 3: Filter False Negatives (~3 CORRECT relations filtered)

Conservative estimate: 3 CORRECT relations may be rejected by keyword-pattern rules that miss evidence phrasing outside the defined anchor lists. These represent potential recall degradation (100.00% → ~97.93%). No individual predicate loses more than 1-2 examples. Estimated F1 remains 93.73% (well above the 82% gate).

**Mitigation:** Monitor rejected triples in production via logged rejection codes. Add feedback loop from `{rule_id, subject, predicate, object}` logs to expand keyword anchors in R3 iteration.

### Risk 4: Estimates Are Analytical, Not Annotation-Confirmed

All precision figures are projected from root-cause analysis of the 47 FP in the golden set mapped to filter rules. These are best-effort estimates — not confirmed by re-annotation. The optimistic and conservative ranges reflect catch-rate uncertainty per predicate. A 5–10pp swing either direction is plausible.

**Mitigation:** This is the primary blocking condition. New annotation round is the only resolution path.

### Risk 5: Non-Production SHACL Failures

3 SHACL failures occur in the `low_threshold` configuration (non-production) applied to `doc_05_project_management.md`. The baseline production configuration has 0 SHACL failures. The 3 failures survived 3 repair attempts, indicating hard constraint violations in that edge config. Serving policy impact is zero for production.

**Mitigation:** Investigate `low_threshold` config + `doc_05` combination in a P2 work item. No production impact.

---

## 5. Recommendation

**CONDITIONAL GO — pending annotation confirmation**

The WS5 P0 Remediation delivers a substantial, well-engineered improvement via `PredicateQualityFilter`. The system is ready for staging and shadow production deployment. Full production promotion is gated on annotation confirmation.

### Condition 1: New Annotation Round (BLOCKING for full GO)

Execute a targeted annotation round on post-filter pipeline output:
- Sample >= 50 candidates across the 6 remediated predicates (`usesTool`, `hasResponsibility`, `governedBy`, `assessedBy`, `performedBy`, `prerequisiteOf`)
- Minimum 8 samples per predicate where extraction volume permits
- Annotate using the established adjudication protocol with inter-annotator kappa reporting
- Target: confirm global post-filter precision >= 90%

If confirmed >= 90%, all blocking gates pass and the release is promoted to full GO.

### Condition 2: Gate 3 Confirmation Triggers Full GO

Upon annotation-confirmed precision >= 90%, the release decision is automatically upgraded to full GO without additional review. The release decision author (R9_ReleaseDecision) is authorized to sign off the upgrade upon receipt of annotated results meeting the threshold.

### Condition 3: P1 Schedule for governedBy and relatedTo

Before or concurrent with annotation round, create tracked P1 work items for:
- `governedBy`: prompt hardening to reduce residual 2 FP (normative boundary disambiguation); target precision >= 85%
- `relatedTo`: filter rule design or annotation guideline update; target precision >= 85%

These items do not block staging. They must be complete before the next full release cycle.

---

## 6. Deliverables Checklist

| # | Deliverable | File | Status |
|---|------------|------|--------|
| 1 | Predicate evidence rules matrix | `docs/WS5_P0_PREDICATE_RULES.md` | **COMPLETE** (R1_FilterDesign) |
| 2 | Post-filter engine implementation | `src/vopa/v14/ingestion/predicate_quality_filter.py` | **COMPLETE** (R3_PostFilterEngine) |
| 3 | Benchmark run data (104 runs) | `evaluation/ws5_p0_remediation_runs.json` | **COMPLETE** (R8_GatesEvaluator) |
| 4 | Quality gates report | `evaluation/ws5_p0_remediation_quality_gates.md` | **COMPLETE** (R8_GatesEvaluator) |
| 5 | Delta report | `evaluation/ws5_p0_delta_report.md` | **COMPLETE** (R8_GatesEvaluator) |
| 6 | GO/NO-GO release decision | `evaluation/ws5_p0_release_decision.md` | **COMPLETE** (R9_ReleaseDecision) |

All 6 mandatory deliverables are complete.

---

## 7. Sign-off

**Verdict:** CONDITIONAL GO

**Date:** 2026-02-17

**Author:** R9_ReleaseDecision

**Basis:**
- R8_GatesEvaluator quality gates report (2026-02-17 14:40 UTC)
- R8_GatesEvaluator delta report (2026-02-17 14:40 UTC)
- R1_FilterDesign predicate rules matrix (2026-02-17)

**Promotion criteria for full GO:**
1. Annotation-confirmed global precision >= 90% on post-filter pipeline output
2. P1 work items created and tracked for `governedBy` and `relatedTo`

**Blocking conditions for NO-GO:**
- If annotation confirms precision < 85%: revert to pre-filter baseline and re-scope P0 fix
- If regression test suite drops below 1302/1307: block deployment pending triage

**Next action owner:** R8_GatesEvaluator to schedule and execute new annotation round.
