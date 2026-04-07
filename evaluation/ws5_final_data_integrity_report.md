# WS5 Final Benchmark — Data Integrity Report

**Date:** 2026-02-17
**Analyst:** Q3_DataIntegrity
**Source file:** `evaluation/ws5_final_real_runs.json`

---

## Summary

**PASS — All integrity checks cleared. No issues found.**

| Check | Result |
|---|---|
| JSON parseable | PASS |
| Total runs == 25 | PASS |
| All status == "success" | PASS |
| No null/NaN in numeric fields | PASS |
| triples_generated > 0 for every run | PASS |
| ontology_metrics present for every run | PASS |
| All ckb_ids valid (non-null, starts with "ckb_") | PASS |
| All ckb_ids unique (25 distinct values) | PASS |
| shacl_pass_rate == 1.0 for every run | PASS |

---

## Numeric Field Statistics

| Field | Min | Max | Avg | Null/NaN |
|---|---|---|---|---|
| triples_generated | 6 | 19 | 10.4 | 0 |
| triples_passed_shacl | 6 | 19 | 10.4 | 0 |
| triples_failed_shacl | 0 | 0 | 0.0 | 0 |
| shacl_pass_rate | 1.000 | 1.000 | 1.000 | 0 |
| entity_count | 4 | 5 | 4.04 | 0 |
| relation_count | 2 | 7 | 4.16 | 0 |

---

## Per-Run Summary

| Run | Document | status | ckb_id | triples_generated | triples_passed_shacl | shacl_pass_rate | ontology_metrics |
|---|---|---|---|---|---|---|---|
| 1 | doc_01_haccp.md | success | ckb_ee638053 | 14 | 14 | 1.0 | present |
| 2 | doc_02_sicurezza.md | success | ckb_231bb362 | 6 | 6 | 1.0 | present |
| 3 | doc_03_qualita.md | success | ckb_fea7a7f7 | 16 | 16 | 1.0 | present |
| 4 | doc_04_cybersecurity.md | success | ckb_72d0f913 | 9 | 9 | 1.0 | present |
| 5 | doc_05_project_management.md | success | ckb_2b98b020 | 10 | 10 | 1.0 | present |
| 6 | doc_06_data_science.md | success | ckb_6acb1613 | 12 | 12 | 1.0 | present |
| 7 | doc_07_healthcare.md | success | ckb_4eda5b81 | 9 | 9 | 1.0 | present |
| 8 | doc_08_agile.md | success | ckb_cdf45a68 | 8 | 8 | 1.0 | present |
| 9 | doc_09_finance.md | success | ckb_69342409 | 10 | 10 | 1.0 | present |
| 10 | doc_10_manufacturing.md | success | ckb_5d4572a7 | 9 | 9 | 1.0 | present |
| 11 | doc_11_marketing.md | success | ckb_f93d035f | 10 | 10 | 1.0 | present |
| 12 | doc_12_hr.md | success | ckb_8afa38b0 | 9 | 9 | 1.0 | present |
| 13 | doc_13_legal.md | success | ckb_dc8d0b28 | 11 | 11 | 1.0 | present |
| 14 | doc_14_sales.md | success | ckb_9bfcc880 | 9 | 9 | 1.0 | present |
| 15 | doc_15_customer_service.md | success | ckb_dc160758 | 8 | 8 | 1.0 | present |
| 16 | doc_16_supply_chain.md | success | ckb_053c1921 | 9 | 9 | 1.0 | present |
| 17 | doc_17_training.md | success | ckb_f3803d65 | 11 | 11 | 1.0 | present |
| 18 | doc_18_sustainability.md | success | ckb_ce0d6817 | 9 | 9 | 1.0 | present |
| 19 | doc_19_devops.md | success | ckb_843ab674 | 8 | 8 | 1.0 | present |
| 20 | doc_20_compliance.md | success | ckb_7056f2ca | 9 | 9 | 1.0 | present |
| 21 | doc_21_product_design.md | success | ckb_e3440975 | 8 | 8 | 1.0 | present |
| 22 | doc_22_ethics.md | success | ckb_b1b1593e | 7 | 7 | 1.0 | present |
| 23 | doc_haccp.md (fixture) | success | ckb_b2a76466 | 14 | 14 | 1.0 | present |
| 24 | doc_sicurezza.md (fixture) | success | ckb_3889f4d4 | 19 | 19 | 1.0 | present |
| 25 | doc_qualita.md (fixture) | success | ckb_3ad0eb40 | 15 | 15 | 1.0 | present |

---

## Observations and Caveats

1. **Corpus diversity note:** Runs 1-22 use the evaluation benchmark corpus (`evaluation/benchmark_documents/`). Runs 23-25 reuse the three existing test fixtures from `tests/test_v14/fixtures/`. The metadata note acknowledges this: "Production validation with diverse document corpus recommended post-release."

2. **Entity count uniformity:** All runs report `entity_count` of 4 (runs 1-25) except run 6 which reports 5. This low and uniform count may reflect the capped entity pipeline settings (`min_entities=10` requested but only 4 extracted per chunk). This is a pipeline behavior to flag for the golden-set annotation team — the entity yield is very low relative to the `min_entities` parameter.

3. **chunk_count uniformity:** Every run reports `chunk_count=2`. Combined with the 4-entity cap, this confirms all documents were chunked identically under the baseline configuration. Real document diversity may not be fully exercised.

4. **SHACL integrity is perfect:** 0 triples failed SHACL validation across all 25 runs. `triples_passed == triples_generated` in every case. This is a strong signal for ontology correctness.

5. **No null, NaN, or missing values detected** in any required field across all 25 runs.

---

## Verdict

**Data integrity: CONFIRMED CLEAN.**
The benchmark JSON is valid, complete, and internally consistent. All 25 runs passed. The dataset is suitable for downstream annotation and P/R/F1 computation (Tasks #4-#8).
