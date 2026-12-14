# Evaluation

Benchmarks for the knowledge-graph extraction pipeline, mostly from WS5: the workstream that maps extracted relations onto an ontology and validates them with SHACL (`src/vopa/v14/ontology/`).

- `benchmark_documents/`: the corpus, 30 short documents across domains such as HACCP, cybersecurity, finance and pharma.
- Golden sets: `ws5_final_golden_set.json`, `ws5_v3_golden_set.json` and `golden_set_final.json`, with the annotator files (`ws5_final_annotations_A.json`, `ws5_final_annotations_B.json`) and the dev/holdout split manifests. `generate_candidates.py` builds the candidate relations that annotators label.
- Benchmark runs: `run_real_benchmark.py` and `run_multi_config_benchmark.py` run the pipeline over the corpus. [WS5_PHASE1_5_BENCHMARK_README.md](WS5_PHASE1_5_BENCHMARK_README.md) and [MULTI_CONFIG_EXECUTION_GUIDE.md](MULTI_CONFIG_EXECUTION_GUIDE.md) explain how.
- Gates: `calculate_metrics.py` computes Cohen's kappa, precision, recall and F1 against the golden set; the `compute_*gates*.py` scripts turn benchmark runs into the quality and latency gates.
- Reports: gate results, latency measurements and the release decision for each iteration (`ws5_v2_*`, `ws5_v3_*`, `ws5_p0_*`, `ws5_final_*`).
