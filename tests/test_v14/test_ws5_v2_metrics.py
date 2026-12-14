"""
Tests for evaluation/ws5_v2_metrics.py

Coverage:
1. Precision/recall/F1 computation with known inputs
2. Bootstrap CI contains true value
3. Per-predicate computation
4. Quality gates evaluation (all-pass case, some-fail case)
5. Reject rate computation
6. Dev-holdout delta
7. Triple matching (exact + fuzzy + golden label routing)
8. Load helpers (unit-level)
9. Per-domain precision
10. Report formatting (smoke)
"""

from __future__ import annotations

import json
import os
import sys
import tempfile

import pytest

# Make evaluation/ importable
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "..", "evaluation"))

from ws5_v2_metrics import (
    _overall_gate_status,
    bootstrap_ci,
    compute_dev_holdout_delta,
    compute_per_domain,
    compute_per_predicate,
    compute_precision_recall_f1,
    compute_quality_gates,
    compute_reject_rate,
    format_gates_report,
    load_golden_set,
    load_pipeline_runs,
    match_triples,
)

# ---------------------------------------------------------------------------
# Fixtures / helpers
# ---------------------------------------------------------------------------


def _make_golden_set(entries: list[dict]) -> dict:
    return {"golden_set": entries}


def _golden_entry(subject: str, predicate: str, obj: str, label: str = "CORRECT") -> dict:
    return {"subject": subject, "predicate": predicate, "object": obj, "label": label}


def _pipeline_triple(subject: str, predicate: str, obj: str, doc_id: str = "") -> dict:
    return {"subject": subject, "predicate": predicate, "object": obj, "doc_id": doc_id}


def _known_matches() -> dict:
    """5 TP, 2 FP, 3 FN — deterministic fixture."""
    gs = _make_golden_set(
        [
            _golden_entry("A", "hasDomain", "X"),  # will be matched → TP
            _golden_entry("B", "partOf", "Y"),  # will be matched → TP
            _golden_entry("C", "requiresSkill", "Z"),  # will be matched → TP
            _golden_entry("D", "atLevel", "W"),  # will be matched → TP
            _golden_entry("E", "assessedBy", "V"),  # will be matched → TP
            _golden_entry("F", "hasDomain", "G", "INCORRECT"),  # → FP if pipeline emits it
            _golden_entry("M", "partOf", "N"),  # not emitted → FN
            _golden_entry("P", "atLevel", "Q"),  # not emitted → FN
            _golden_entry("R", "assessedBy", "S"),  # not emitted → FN
        ]
    )
    pipeline = [
        _pipeline_triple("A", "hasDomain", "X"),
        _pipeline_triple("B", "partOf", "Y"),
        _pipeline_triple("C", "requiresSkill", "Z"),
        _pipeline_triple("D", "atLevel", "W"),
        _pipeline_triple("E", "assessedBy", "V"),
        _pipeline_triple("F", "hasDomain", "G"),  # matches INCORRECT golden → FP
        _pipeline_triple("UNKNOWN", "hasDomain", "X2"),  # no golden match → FP
    ]
    matches = match_triples(gs, pipeline)
    return matches


# ---------------------------------------------------------------------------
# 1. Precision / Recall / F1 with known inputs
# ---------------------------------------------------------------------------


class TestPrecisionRecallF1:
    def test_perfect_precision_recall(self):
        """All TP, no FP, no FN."""
        matches = {"true_positives": [1, 2, 3], "false_positives": [], "false_negatives": []}
        result = compute_precision_recall_f1(matches)
        assert result["precision"] == pytest.approx(1.0)
        assert result["recall"] == pytest.approx(1.0)
        assert result["f1"] == pytest.approx(1.0)
        assert result["tp"] == 3
        assert result["fp"] == 0
        assert result["fn"] == 0

    def test_zero_precision(self):
        """All FP, no TP."""
        matches = {"true_positives": [], "false_positives": [1, 2], "false_negatives": [3]}
        result = compute_precision_recall_f1(matches)
        assert result["precision"] == pytest.approx(0.0)
        assert result["recall"] == pytest.approx(0.0)
        assert result["f1"] == pytest.approx(0.0)

    def test_known_values(self):
        """5 TP, 2 FP, 3 FN."""
        matches = _known_matches()
        assert matches["true_positives"].__len__() == 5
        assert matches["false_positives"].__len__() == 2
        assert matches["false_negatives"].__len__() == 3

        result = compute_precision_recall_f1(matches)
        expected_p = 5 / 7
        expected_r = 5 / 8
        expected_f1 = 2 * expected_p * expected_r / (expected_p + expected_r)

        assert result["precision"] == pytest.approx(expected_p, rel=1e-6)
        assert result["recall"] == pytest.approx(expected_r, rel=1e-6)
        assert result["f1"] == pytest.approx(expected_f1, rel=1e-6)

    def test_empty_matches(self):
        """Empty input yields zeros."""
        matches = {"true_positives": [], "false_positives": [], "false_negatives": []}
        result = compute_precision_recall_f1(matches)
        assert result["precision"] == 0.0
        assert result["recall"] == 0.0
        assert result["f1"] == 0.0

    def test_recall_only(self):
        """TP + FN, no FP → precision=1.0."""
        matches = {"true_positives": [1, 2], "false_positives": [], "false_negatives": [3]}
        result = compute_precision_recall_f1(matches)
        assert result["precision"] == pytest.approx(1.0)
        assert result["recall"] == pytest.approx(2 / 3)

    def test_precision_only(self):
        """TP + FP, no FN → recall=1.0."""
        matches = {"true_positives": [1, 2], "false_positives": [3], "false_negatives": []}
        result = compute_precision_recall_f1(matches)
        assert result["precision"] == pytest.approx(2 / 3)
        assert result["recall"] == pytest.approx(1.0)


# ---------------------------------------------------------------------------
# 2. Bootstrap CI contains true value
# ---------------------------------------------------------------------------


class TestBootstrapCI:
    def test_ci_contains_true_precision_all_tp(self):
        """All TP: true precision=1.0; CI should be [1.0, 1.0]."""
        labels = [True] * 20
        lo, hi = bootstrap_ci(labels, n_resamples=500)
        assert lo <= 1.0 <= hi

    def test_ci_contains_true_precision_mixed(self):
        """80% TP: true precision=0.8; CI should contain it."""
        labels = [True] * 80 + [False] * 20
        lo, hi = bootstrap_ci(labels, n_resamples=1000)
        assert lo <= 0.8 <= hi

    def test_ci_width_shrinks_with_more_data(self):
        """Larger n → narrower CI (probabilistic — true for large n)."""
        small = [True] * 5 + [False] * 5
        large = [True] * 500 + [False] * 500
        lo_s, hi_s = bootstrap_ci(small, n_resamples=500)
        lo_l, hi_l = bootstrap_ci(large, n_resamples=500)
        assert (hi_s - lo_s) >= (hi_l - lo_l)

    def test_ci_empty_returns_zeros(self):
        lo, hi = bootstrap_ci([], n_resamples=100)
        assert lo == 0.0
        assert hi == 0.0

    def test_ci_all_false(self):
        """All FP: precision=0, CI should be [0.0, 0.0]."""
        labels = [False] * 20
        lo, hi = bootstrap_ci(labels, n_resamples=200)
        assert lo == pytest.approx(0.0, abs=0.05)
        assert hi == pytest.approx(0.0, abs=0.05)

    def test_ci_deterministic_with_seed(self):
        """Same seed → same CI."""
        labels = [True] * 60 + [False] * 40
        ci1 = bootstrap_ci(labels, n_resamples=200, seed=7)
        ci2 = bootstrap_ci(labels, n_resamples=200, seed=7)
        assert ci1 == ci2

    def test_ci_95_interval_width(self):
        """95% CI should be reasonably wide for 50% precision."""
        labels = [True] * 50 + [False] * 50
        lo, hi = bootstrap_ci(labels, n_resamples=1000, ci=0.95)
        # Width should be > 0 and < 0.3 for n=100
        assert hi > lo
        assert (hi - lo) < 0.30


# ---------------------------------------------------------------------------
# 3. Per-predicate computation
# ---------------------------------------------------------------------------


class TestPerPredicate:
    def test_per_predicate_keys(self):
        matches = _known_matches()
        per_pred = compute_per_predicate(matches)
        # All emitted predicates should appear
        assert "hasDomain" in per_pred
        assert "partOf" in per_pred

    def test_per_predicate_values(self):
        """Manual case: 3 TP hasDomain, 1 FP hasDomain, 1 FN hasDomain."""
        gs = _make_golden_set(
            [
                _golden_entry("A", "hasDomain", "X"),
                _golden_entry("B", "hasDomain", "Y"),
                _golden_entry("C", "hasDomain", "Z"),
                _golden_entry("D", "hasDomain", "W"),  # not emitted → FN
            ]
        )
        pipeline = [
            _pipeline_triple("A", "hasDomain", "X"),
            _pipeline_triple("B", "hasDomain", "Y"),
            _pipeline_triple("C", "hasDomain", "Z"),
            _pipeline_triple("EXTRA", "hasDomain", "NONE"),  # no golden → FP
        ]
        matches = match_triples(gs, pipeline)
        per_pred = compute_per_predicate(matches)
        hd = per_pred["hasDomain"]
        assert hd["tp"] == 3
        assert hd["fp"] == 1
        assert hd["fn"] == 1
        assert hd["precision"] == pytest.approx(3 / 4)
        assert hd["recall"] == pytest.approx(3 / 4)

    def test_per_predicate_n_equals_tp_fp_fn(self):
        matches = _known_matches()
        per_pred = compute_per_predicate(matches)
        for pred, data in per_pred.items():
            assert data["n"] == data["tp"] + data["fp"] + data["fn"]

    def test_per_predicate_f1_formula(self):
        matches = _known_matches()
        per_pred = compute_per_predicate(matches)
        for pred, data in per_pred.items():
            p, r = data["precision"], data["recall"]
            expected_f1 = 2 * p * r / (p + r) if (p + r) > 0 else 0.0
            assert data["f1"] == pytest.approx(expected_f1, rel=1e-6)


# ---------------------------------------------------------------------------
# 4. Quality gates — all-pass and some-fail cases
# ---------------------------------------------------------------------------


def _all_pass_metrics() -> dict:
    """Metrics that should trigger PASS for all evaluable gates."""
    per_pred = {
        rel: {"precision": 0.92, "recall": 0.82, "f1": 0.87, "tp": 20, "fp": 2, "fn": 4, "n": 26}
        for rel in [
            "hasDomain",
            "requiresSkill",
            "assessedBy",
            "atLevel",
            "partOf",
            "prerequisiteOf",
            "relatedTo",
            "governedBy",
        ]
    }
    return {
        "precision": 0.93,
        "recall": 0.80,
        "f1": 0.86,
        "tp": 93,
        "fp": 7,
        "fn": 23,
        "precision_ci_lower": 0.89,
        "kappa_global": 0.85,
        "kappa_per_relation": {rel: 0.82 for rel in per_pred},
        "per_predicate": per_pred,
        "unknown_leakage": 0,
        "regression_green": True,
        "dev_holdout_delta": {"flag": False, "precision_delta": 0.02},
        "per_domain": {
            "food_safety": {"precision": 0.91, "tp": 10, "fp": 1, "n": 11, "below_threshold": False}
        },
        "reject_rate": 0.10,
    }


def _some_fail_metrics() -> dict:
    """Metrics that trigger at least 3 FAIL gates."""
    per_pred = {
        rel: {"precision": 0.80, "recall": 0.60, "f1": 0.69, "tp": 8, "fp": 2, "fn": 5, "n": 15}
        for rel in ["hasDomain", "requiresSkill", "assessedBy", "atLevel", "partOf"]
    }
    return {
        "precision": 0.78,  # G3 FAIL
        "recall": 0.60,  # G4 FAIL
        "f1": 0.68,  # G5 FAIL
        "tp": 78,
        "fp": 22,
        "fn": 52,
        "precision_ci_lower": 0.75,  # G3 CI FAIL
        "kappa_global": 0.70,  # G1 FAIL (< 0.80)
        "kappa_per_relation": {"hasDomain": 0.65},  # G2 FAIL
        "per_predicate": per_pred,
        "unknown_leakage": 3,  # G8 FAIL
        "regression_green": False,  # G9 FAIL
        "dev_holdout_delta": {"flag": True, "precision_delta": 0.08},  # R1 FAIL
        "per_domain": {
            "food_safety": {"precision": 0.75, "tp": 6, "fp": 2, "n": 8, "below_threshold": True}
        },  # R2 FAIL
        "reject_rate": 0.40,  # R3 FAIL
    }


class TestQualityGates:
    def test_all_pass(self):
        metrics = _all_pass_metrics()
        gates = compute_quality_gates(metrics)
        failing = [g for g, v in gates.items() if v["status"] == "FAIL"]
        assert failing == [], f"Expected all gates to pass, but failed: {failing}"

    def test_some_fail(self):
        metrics = _some_fail_metrics()
        gates = compute_quality_gates(metrics)
        failing = [g for g, v in gates.items() if v["status"] == "FAIL"]
        assert len(failing) >= 3, f"Expected >= 3 FAIL gates, got {failing}"

    def test_g1_kappa_global_pass(self):
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "kappa_global": 0.85}
        )
        assert gates["G1_kappa_global"]["status"] == "PASS"

    def test_g1_kappa_global_fail(self):
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "kappa_global": 0.75}
        )
        assert gates["G1_kappa_global"]["status"] == "FAIL"

    def test_g3_precision_fail_low_ci(self):
        """Precision passes but CI lower fails."""
        gates = compute_quality_gates(
            {
                "precision": 0.91,
                "recall": 0.80,
                "f1": 0.85,
                "precision_ci_lower": 0.87,  # below 0.88
            }
        )
        assert gates["G3_precision_global"]["status"] == "FAIL"

    def test_g3_precision_pass(self):
        gates = compute_quality_gates(
            {
                "precision": 0.92,
                "recall": 0.80,
                "f1": 0.86,
                "precision_ci_lower": 0.89,
            }
        )
        assert gates["G3_precision_global"]["status"] == "PASS"

    def test_g4_recall_fail(self):
        gates = compute_quality_gates({"precision": 0.92, "recall": 0.70, "f1": 0.80})
        assert gates["G4_recall_global"]["status"] == "FAIL"

    def test_g5_f1_fail(self):
        gates = compute_quality_gates({"precision": 0.92, "recall": 0.80, "f1": 0.79})
        assert gates["G5_f1_global"]["status"] == "FAIL"

    def test_g6_critical_relations_missing(self):
        """hasDomain has only 3 samples → G6 FAIL."""
        per_pred = {"hasDomain": {"precision": 0.92, "n": 3}}
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "per_predicate": per_pred}
        )
        assert gates["G6_critical_relation_samples"]["status"] == "FAIL"
        assert "hasDomain" in gates["G6_critical_relation_samples"]["missing"]

    def test_g7_per_relation_precision_fail(self):
        """hasDomain n=10 but precision=0.80 → G7 FAIL."""
        per_pred = {
            "hasDomain": {
                "precision": 0.80,
                "n": 10,
                "tp": 8,
                "fp": 2,
                "fn": 1,
                "recall": 0.88,
                "f1": 0.84,
            },
        }
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "per_predicate": per_pred}
        )
        assert gates["G7_per_relation_precision"]["status"] == "FAIL"

    def test_g8_unknown_leakage_fail(self):
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "unknown_leakage": 2}
        )
        assert gates["G8_unknown_leakage"]["status"] == "FAIL"

    def test_r3_reject_rate_fail(self):
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "reject_rate": 0.35}
        )
        assert gates["R3_reject_rate"]["status"] == "FAIL"

    def test_r3_reject_rate_pass(self):
        gates = compute_quality_gates(
            {"precision": 0.92, "recall": 0.80, "f1": 0.86, "reject_rate": 0.20}
        )
        assert gates["R3_reject_rate"]["status"] == "PASS"

    def test_skip_when_not_provided(self):
        """Gates with optional metrics default to SKIP when data not provided."""
        gates = compute_quality_gates({"precision": 0.92, "recall": 0.80, "f1": 0.86})
        assert gates["G1_kappa_global"]["status"] == "SKIP"
        assert gates["G9_regression"]["status"] == "SKIP"
        assert gates["R1_dev_holdout_delta"]["status"] == "SKIP"

    def test_overall_gate_status_all_pass(self):
        gates = {
            "G1": {"status": "PASS"},
            "G2": {"status": "PASS"},
            "G3": {"status": "SKIP"},
        }
        assert _overall_gate_status(gates) == "PASS"

    def test_overall_gate_status_one_fail(self):
        gates = {
            "G1": {"status": "PASS"},
            "G2": {"status": "FAIL"},
        }
        assert _overall_gate_status(gates) == "FAIL"


# ---------------------------------------------------------------------------
# 5. Reject rate
# ---------------------------------------------------------------------------


class TestRejectRate:
    def test_no_rejects(self):
        pm = {"triples_generated": 100, "triples_passed_shacl": 100}
        assert compute_reject_rate(pm) == pytest.approx(0.0)

    def test_10_percent_reject(self):
        pm = {"triples_generated": 100, "triples_passed_shacl": 90}
        assert compute_reject_rate(pm) == pytest.approx(0.10)

    def test_over_threshold_warns(self):
        import warnings

        pm = {"triples_generated": 100, "triples_passed_shacl": 60}
        with warnings.catch_warnings(record=True) as w:
            warnings.simplefilter("always")
            rate = compute_reject_rate(pm)
            assert rate == pytest.approx(0.40)
            assert len(w) == 1
            assert "30%" in str(w[0].message) or "0.3" in str(w[0].message)

    def test_zero_generated(self):
        pm = {"triples_generated": 0, "triples_passed_shacl": 0}
        assert compute_reject_rate(pm) == pytest.approx(0.0)

    def test_aggregates_runs(self):
        """Aggregate across multiple runs."""
        pm = {
            "runs": [
                {"triples_generated": 50, "triples_passed_shacl": 45},
                {"triples_generated": 50, "triples_passed_shacl": 40},
            ]
        }
        rate = compute_reject_rate(pm)
        # (100 - 85) / 100 = 0.15
        assert rate == pytest.approx(0.15)


# ---------------------------------------------------------------------------
# 6. Dev-holdout delta
# ---------------------------------------------------------------------------


class TestDevHoldoutDelta:
    def test_small_delta_no_flag(self):
        dev = {"precision": 0.92, "recall": 0.80, "f1": 0.86}
        hold = {"precision": 0.90, "recall": 0.79, "f1": 0.84}
        result = compute_dev_holdout_delta(dev, hold)
        assert result["flag"] is False
        assert result["precision_delta"] == pytest.approx(0.02, abs=1e-9)

    def test_large_precision_delta_flags(self):
        dev = {"precision": 0.95, "recall": 0.80, "f1": 0.87}
        hold = {"precision": 0.85, "recall": 0.80, "f1": 0.82}
        result = compute_dev_holdout_delta(dev, hold)
        assert result["flag"] is True
        assert result["precision_delta"] == pytest.approx(0.10, abs=1e-9)

    def test_large_recall_delta_flags(self):
        dev = {"precision": 0.92, "recall": 0.85, "f1": 0.88}
        hold = {"precision": 0.92, "recall": 0.75, "f1": 0.83}
        result = compute_dev_holdout_delta(dev, hold)
        assert result["flag"] is True

    def test_exactly_at_threshold_no_flag(self):
        """Exactly 5pp delta should NOT flag (> threshold, not >=)."""
        dev = {"precision": 0.95, "recall": 0.80, "f1": 0.87}
        hold = {"precision": 0.90, "recall": 0.80, "f1": 0.87}
        result = compute_dev_holdout_delta(dev, hold)
        assert result["flag"] is False

    def test_just_over_threshold_flags(self):
        dev = {"precision": 0.9501, "recall": 0.80, "f1": 0.87}
        hold = {"precision": 0.90, "recall": 0.80, "f1": 0.87}
        result = compute_dev_holdout_delta(dev, hold)
        assert result["flag"] is True


# ---------------------------------------------------------------------------
# 7. Triple matching
# ---------------------------------------------------------------------------


class TestMatchTriples:
    def test_exact_match_correct_is_tp(self):
        gs = _make_golden_set([_golden_entry("Sistema HACCP", "hasDomain", "Sicurezza Alimentare")])
        pipeline = [_pipeline_triple("Sistema HACCP", "hasDomain", "Sicurezza Alimentare")]
        m = match_triples(gs, pipeline)
        assert len(m["true_positives"]) == 1
        assert len(m["false_positives"]) == 0
        assert len(m["false_negatives"]) == 0

    def test_exact_match_incorrect_is_fp(self):
        gs = _make_golden_set([_golden_entry("A", "hasDomain", "X", "INCORRECT")])
        pipeline = [_pipeline_triple("A", "hasDomain", "X")]
        m = match_triples(gs, pipeline)
        assert len(m["true_positives"]) == 0
        assert len(m["false_positives"]) == 1

    def test_not_in_golden_is_fp(self):
        gs = _make_golden_set([_golden_entry("A", "hasDomain", "X")])
        pipeline = [_pipeline_triple("ZZZZZ", "hasDomain", "YYYYY")]
        m = match_triples(gs, pipeline)
        assert len(m["false_positives"]) == 1

    def test_unmatched_correct_golden_is_fn(self):
        gs = _make_golden_set([_golden_entry("A", "hasDomain", "X")])
        pipeline = []
        m = match_triples(gs, pipeline)
        assert len(m["false_negatives"]) == 1

    def test_fuzzy_match(self):
        """Case-insensitive + minor token variant should match."""
        gs = _make_golden_set([_golden_entry("Sistema HACCP", "hasDomain", "Sicurezza Alimentare")])
        pipeline = [_pipeline_triple("sistema haccp", "hasDomain", "sicurezza alimentare")]
        m = match_triples(gs, pipeline)
        assert len(m["true_positives"]) == 1

    def test_adjudicated_label_field(self):
        """Golden entries using adjudicated_label are handled."""
        gs = {
            "golden_set": [
                {
                    "subject": "A",
                    "predicate": "partOf",
                    "object": "B",
                    "adjudicated_label": "CORRECT",
                }
            ]
        }
        pipeline = [_pipeline_triple("A", "partOf", "B")]
        m = match_triples(gs, pipeline)
        assert len(m["true_positives"]) == 1

    def test_known_matches_fixture(self):
        matches = _known_matches()
        assert len(matches["true_positives"]) == 5
        assert len(matches["false_positives"]) == 2
        assert len(matches["false_negatives"]) == 3


# ---------------------------------------------------------------------------
# 8. Load helpers (unit-level with temp files)
# ---------------------------------------------------------------------------


class TestLoadHelpers:
    def test_load_golden_set_from_file(self):
        data = {"golden_set": [_golden_entry("A", "hasDomain", "X")], "metadata": {}}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            path = f.name
        loaded = load_golden_set(path)
        assert "golden_set" in loaded
        assert len(loaded["golden_set"]) == 1

    def test_load_pipeline_runs_from_file(self):
        data = {"runs": [{"run_index": 1, "triples_generated": 10}], "metadata": {}}
        with tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", delete=False, encoding="utf-8"
        ) as f:
            json.dump(data, f)
            path = f.name
        loaded = load_pipeline_runs(path)
        assert "runs" in loaded
        assert loaded["runs"][0]["triples_generated"] == 10


# ---------------------------------------------------------------------------
# 9. Per-domain precision
# ---------------------------------------------------------------------------


class TestPerDomain:
    def test_per_domain_above_threshold(self):
        gs = _make_golden_set(
            [
                _golden_entry("A", "hasDomain", "X"),
                _golden_entry("B", "hasDomain", "Y"),
            ]
        )
        pipeline = [
            _pipeline_triple("A", "hasDomain", "X", doc_id="doc1"),
            _pipeline_triple("B", "hasDomain", "Y", doc_id="doc1"),
        ]
        matches = match_triples(gs, pipeline)
        doc_to_domain = {"doc1": "food_safety"}
        result = compute_per_domain(matches, doc_to_domain)
        assert "food_safety" in result
        assert result["food_safety"]["precision"] == pytest.approx(1.0)
        assert result["food_safety"]["below_threshold"] is False

    def test_per_domain_below_threshold(self):
        gs = _make_golden_set(
            [
                _golden_entry("A", "hasDomain", "X"),
            ]
        )
        pipeline = [
            _pipeline_triple("A", "hasDomain", "X", doc_id="doc2"),
            _pipeline_triple("BAD", "hasDomain", "NOTHING", doc_id="doc2"),
            _pipeline_triple("BAD2", "hasDomain", "NOTHING2", doc_id="doc2"),
            _pipeline_triple("BAD3", "hasDomain", "NOTHING3", doc_id="doc2"),
        ]
        matches = match_triples(gs, pipeline)
        doc_to_domain = {"doc2": "manufacturing"}
        result = compute_per_domain(matches, doc_to_domain)
        assert result["manufacturing"]["precision"] == pytest.approx(1 / 4)
        assert result["manufacturing"]["below_threshold"] is True

    def test_per_domain_empty_matches(self):
        matches = {"true_positives": [], "false_positives": [], "false_negatives": []}
        result = compute_per_domain(matches, {})
        assert result == {}


# ---------------------------------------------------------------------------
# 10. Report formatting (smoke)
# ---------------------------------------------------------------------------


class TestFormatGatesReport:
    def test_report_is_string(self):
        metrics = _all_pass_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert isinstance(report, str)
        assert len(report) > 100

    def test_report_contains_headers(self):
        metrics = _all_pass_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert "Quality Gates" in report
        assert "Global Metrics" in report

    def test_report_contains_pass(self):
        metrics = _all_pass_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert "PASS" in report

    def test_report_contains_fail(self):
        metrics = _some_fail_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert "FAIL" in report

    def test_report_overall_pass(self):
        metrics = _all_pass_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert "Overall Status: **PASS**" in report

    def test_report_overall_fail(self):
        metrics = _some_fail_metrics()
        gates = compute_quality_gates(metrics)
        report = format_gates_report(gates, metrics)
        assert "Overall Status: **FAIL**" in report
