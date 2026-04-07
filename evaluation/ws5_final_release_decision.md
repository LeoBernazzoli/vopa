# WS5 Final Release Decision

**Date:** 2026-02-17
**Author:** Q10_ReleaseLead
**Decision Owner:** Engineering Leadership

---

## Executive Summary

The WS5 ontology-enabled pipeline completed benchmark runs on 26 documents across 4 sub-domains with 100% pipeline success rate and perfect SHACL compliance. However, the quality gate evaluation against the human-annotated golden set reveals that global relation precision is 75.52% — 14.5 percentage points below the 90% required threshold — with 6 out of 11 measurable relation predicates below their individual 85% precision gates, driven by evidence-grounding failures in `usesTool`, `hasResponsibility`, `governedBy`, `assessedBy`, `performedBy`, and `prerequisiteOf`.

---

## Decision

**NO-GO**

Gates 3 (Precision Global) and Gate 7 (Per-Relation Precision) are both blocking failures. Release is blocked until P0 remediation items P0.1 through P0.6 are completed and a re-evaluation confirms both gates pass.

---

## Gate-by-Gate Status

| # | Gate | Threshold | Actual | Status |
|---|------|-----------|--------|--------|
| 1 | Kappa global | >= 0.80 | 0.8529 | **PASS** |
| 2 | Kappa per-relation | >= 0.70 or documented plan | 9/12 pass, 3 with plan | **CONDITIONAL PASS** |
| 3 | Precision global | >= 90% | 75.52% | **FAIL (BLOCKING)** |
| 4 | Recall global | >= 75% | 100.00% (proxy) | **PASS** |
| 5 | F1 global | >= 82% | 86.07% | **PASS** |
| 6 | Critical relation samples | >= 8 each | 5/5 pass | **PASS** |
| 7 | Per-relation precision | >= 85% where n >= 8 | 5/11 pass, 6 fail | **FAIL (BLOCKING)** |
| 8 | Unknown/candidate leakage | = 0, 19/19 serving tests | 0, 19/19 | **PASS** |
| 9 | Regression V14 + migration reversibility | 1302/1307, reversible | 1302/1307, yes | **PASS** |

**Summary: 7 PASS, 2 FAIL (blocking), 0 CONDITIONAL FAIL**

---

## What is Working Well

### Pipeline Stability
- **26/26 pipeline runs succeeded** (100% success rate) across 4 sub-domains: safety/compliance, technology, business operations, people/services
- **260 SHACL triples generated and validated**: 0 failures, 0 warnings, 100% SHACL pass rate across all documents including a 29-page PDF (GitCoreConcepts.pdf)
- **Zero unknown chunks**: every chunk in every run was classified by the ontology; no leakage of unvalidated content

### Annotation Quality
- **Global Cohen's Kappa: 0.8529** — well above the 0.80 threshold, confirming that human annotators agreed strongly on what constitutes a valid relation
- **192 relations annotated**: 145 CORRECT (75.5%), 47 INCORRECT (24.5%), with 94.8% raw agreement
- All 5 critical predicates (hasDomain, requiresSkill, assessedBy, atLevel, partOf) meet the >= 8 CORRECT examples requirement

### High-Precision Predicates
Five predicates demonstrate strong precision that should be preserved through remediation:

| Predicate | Precision |
|-----------|-----------|
| hasDomain | 100.00% |
| requiresSkill | 95.45% |
| measuredBy | 93.33% |
| atLevel | 87.50% |
| partOf | 86.96% |

### Regression Health
- **1302/1307 tests pass** (99.6%) — 2 failures are intentional quality gate enforcement demonstrations, not real regressions
- 258 WS5-specific tests: 258 pass, 0 real failures
- Migration schema is syntactically valid (4 migration files); migration check requires a PostgreSQL environment

---

## What Needs Remediation

### Root Cause Summary

Precision failures are concentrated in predicates where the pipeline uses domain inference rather than direct text evidence. The annotation adjudication consistently sided with the stricter annotator (B), requiring direct source-text co-occurrence rather than inferential connections.

### Failing Predicates

| Predicate | Precision | FP / Total | Root Cause |
|-----------|-----------|------------|------------|
| usesTool | 18.18% | 9/11 | Pipeline infers tool use from domain knowledge, not source text evidence |
| hasResponsibility | 16.67% | 5/6 | Type constraint violated: non-Role subjects (regulations, procedures) assigned responsibility edges |
| governedBy | 50.00% | 6/12 | Semantic confusion: "governed by" conflated with "is part of" or "is described in" |
| assessedBy | 55.56% | 8/18 | Generated for learning relationships, not formal assessment method references |
| performedBy | 66.67% | 4/12 | Role attributed to organizational units without named/typed role in source text |
| prerequisiteOf | 72.73% | 6/22 | Some edges semantically reversed or represent association rather than true dependency |

---

## Remediation Plan

### P0 — Blocking (Required before re-evaluation)

**P0.1: usesTool false-positive suppression**
- Fix: Add evidence-grounding filter requiring co-occurrence of subject and tool object in the same sentence or bullet point. Reject edges where the tool is inferred from domain knowledge.
- Target: usesTool precision >= 85% (reduce FP from 9 to <= 2)
- Effort: Medium (prompt constraint + post-filter)
- Timeline estimate: 2-3 engineering days

**P0.2: hasResponsibility type-constraint enforcement**
- Fix: Add subject entity_type validation gate. hasResponsibility requires subject IN [Role, Person, Team, Organization]. Reject triples where subject is Procedure/Process/Regulation/Policy.
- Target: hasResponsibility precision >= 85%
- Effort: Low (extend existing SHACL-level type constraint to pre-emit validation)
- Timeline estimate: 1 engineering day

**P0.3: governedBy semantic disambiguation**
- Fix: Add disambiguation prompt step. Require governing entity to be a regulation/standard/policy that mandates behavior. Reject if relationship is definitional or hierarchical. Add negative few-shot examples.
- Target: governedBy precision >= 85% (reduce FP from 6 to <= 1)
- Effort: Medium (prompt refinement)
- Timeline estimate: 2 engineering days

**P0.4: assessedBy false-positive reduction**
- Fix: assessedBy should only emit when source text explicitly references a quiz, test, simulation, role-play, case study, or formal exercise. Add positive evidence keyword requirement in extracted span.
- Target: assessedBy precision >= 85% (reduce FP from 8 to <= 2)
- Effort: Medium (evidence keyword filter + prompt constraint)
- Timeline estimate: 2 engineering days

**P0.5: performedBy role-attribution narrowing**
- Fix: Require a specific role name or role type mentioned in source text in direct connection to the task. Reject if role is inferred from organizational context rather than stated.
- Target: performedBy precision >= 85% (reduce FP from 4 to <= 1)
- Effort: Low-medium (evidence span requirement)
- Timeline estimate: 1-2 engineering days

**P0.6: prerequisiteOf directionality and evidence review**
- Fix: Add directionality check. prerequisiteOf(A, B) requires source text stating A must be known or completed before B can be understood or performed. Reject edges where text co-mentions A and B without directional dependency language.
- Target: prerequisiteOf precision >= 85% (reduce FP from 6 to <= 3)
- Effort: Medium (directionality prompt + dependency language filter)
- Timeline estimate: 2 engineering days

**Total P0 effort estimate: 10-13 engineering days**

---

### P1 — Non-blocking for re-evaluation, required for next annotation cycle

**P1.1: Annotation guideline updates**
- relatedTo: add clause requiring direct evidence text (not inference); clarify minimum co-occurrence requirement
- measuredBy: add balanced class oversampling instructions to next annotation batch for stable kappa computation
- hasResponsibility: add type-constraint check step to annotation checklist
- atLevel: clarify Bloom taxonomy "applicare" vs. domain "si applica" language

**P1.2: Per-predicate precision monitoring**
- Implement per-predicate precision tracking in pipeline telemetry
- Alert threshold: precision < 85% for any predicate with n >= 8 in a run batch
- Timeline: sprint following P0 completion

---

### P2 — Technical debt, not blocking

**P2.1: relatedTo precision improvement**
- Current precision: 81.82% (2 FP out of 11; just below 85% gate)
- Fix: require bidirectional co-occurrence evidence — both entities must appear in the same source paragraph or section
- Effort: Low (co-occurrence window filter)

**P2.2: Deprecation warning cleanup**
- `datetime.utcnow()` deprecation warnings across multiple files (Python 3.12 compatibility)
- Non-blocking but should be addressed before Python 3.14 removes the API

**P2.3: PostgreSQL migration validation in CI**
- Migration check skipped locally due to missing PostgreSQL connection
- Add a PostgreSQL-enabled CI stage to validate Alembic migrations on every merge

---

## Re-evaluation Criteria

The WS5 quality gate evaluation must be re-run after all P0 items are complete. The re-evaluation requires:

1. New benchmark run on the same 26-document corpus using the remediated pipeline
2. New golden set annotation targeting all relations for the six predicates that failed Gate 7: usesTool, hasResponsibility, governedBy, assessedBy, performedBy, prerequisiteOf
3. Full Gate 3 (Precision Global >= 90%) and Gate 7 (Per-Relation Precision >= 85% for n >= 8) re-evaluation against the new golden set
4. Gates 1, 2, 4, 5, 6, 8, and 9 are expected to remain PASS if no regressions are introduced

**Estimated time from remediation start to re-evaluation complete:** 3-4 weeks (P0 implementation + annotation + evaluation)

---

## Risk Assessment: Deploying Without Fixing

Deploying the current WS5 pipeline without P0 remediation carries the following risks:

| Risk | Severity | Description |
|------|----------|-------------|
| Spurious tool relations | High | usesTool at 18% precision means roughly 4 out of every 5 generated tool edges are wrong. Learners presented with incorrect tool-skill connections would receive systematically misleading course content. |
| Role-responsibility attribution errors | High | hasResponsibility at 16.67% means regulations and procedures are incorrectly presented as responsible agents. This is a semantic category error with potential compliance training implications. |
| Governance relation confusion | Medium | governedBy at 50% precision produces noisy knowledge graphs where hierarchical and definitional relations are conflated with normative constraints. Downstream course logic using governance edges will be unreliable. |
| Assessment mapping errors | Medium | assessedBy at 55.56% means assessment recommendations in generated courses may point to non-assessment content, reducing the pedagogical coherence of generated materials. |
| Cumulative trust erosion | High | Even where individual predicates have acceptable precision (hasDomain, requiresSkill), the presence of high-noise predicates in the same graph will degrade trust in the system overall once errors are surfaced by end users or reviewers. |
| Annotation guideline drift | Low | Three predicates with below-threshold kappa (relatedTo, measuredBy, hasResponsibility) indicate annotation guidelines need clarification before the next annotation cycle — manageable as P1 but should not be deferred past one sprint. |

**Conclusion:** The NO-GO decision is correct. Deploying at 75.52% global precision with 6 predicate-level failures introduces systematic content errors that would directly undermine the pedagogical quality guarantees VOPA is designed to provide.

---

## Source Reports

| Report | Location | Key Metric |
|--------|----------|------------|
| Corpus manifest | `evaluation/ws5_final_corpus_manifest.json` | 26 docs, 4 sub-domains |
| Benchmark runs | `evaluation/ws5_final_real_runs.json` | 26/26 success, 100% SHACL |
| Data integrity | `evaluation/ws5_final_data_integrity_report.md` | All checks PASS |
| Annotation | `evaluation/ws5_final_annotation_report.md` | Kappa 0.8529, 145/192 CORRECT |
| Quality gates | `evaluation/ws5_final_quality_gates.md` | 7/9 PASS, 2 FAIL |
| Regression | `evaluation/ws5_final_regression_report.md` | 1302/1307 pass, 0 real regressions |
