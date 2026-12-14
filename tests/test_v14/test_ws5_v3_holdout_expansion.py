"""Tests for V3 holdout expansion — 15 holdout docs, performedBy + relatedTo coverage."""

import json
import os

EVAL_DIR = os.path.join(os.path.dirname(__file__), "..", "..", "evaluation")


def _load_json(filename):
    path = os.path.join(EVAL_DIR, filename)
    with open(path) as f:
        return json.load(f)


# Split manifest tests
class TestSplitManifest:
    def test_manifest_has_15_holdout_docs(self):
        manifest = _load_json("ws5_v3_split_manifest.json")
        assert len(manifest["holdout_documents"]) >= 15

    def test_manifest_has_15_dev_docs(self):
        manifest = _load_json("ws5_v3_split_manifest.json")
        assert len(manifest["dev_documents"]) == 15

    def test_manifest_includes_new_docs(self):
        manifest = _load_json("ws5_v3_split_manifest.json")
        new_docs = [f"doc_{i}" for i in range(23, 31)]
        holdout = " ".join(manifest["holdout_documents"])
        for doc_prefix in new_docs:
            assert doc_prefix in holdout, f"{doc_prefix} missing from holdout"


# Golden set performedBy tests
class TestGoldenSetPerformedBy:
    def test_performedby_total_entries_gte_20(self):
        gs = _load_json("ws5_v3_golden_set.json")
        pby = [e for e in gs["golden_set"] if e["predicate"] == "performedBy"]
        assert len(pby) >= 20

    def test_performedby_correct_entries_gte_15(self):
        gs = _load_json("ws5_v3_golden_set.json")
        pby_correct = [
            e
            for e in gs["golden_set"]
            if e["predicate"] == "performedBy" and e["label"] == "CORRECT"
        ]
        assert len(pby_correct) >= 15

    def test_performedby_has_new_doc_entries(self):
        gs = _load_json("ws5_v3_golden_set.json")
        new_doc_ids = {f"doc_{i}" for i in range(23, 31)}
        pby_new = [
            e
            for e in gs["golden_set"]
            if e["predicate"] == "performedBy"
            and any(d in (e.get("document_id") or "") for d in new_doc_ids)
        ]
        assert len(pby_new) >= 8, f"Only {len(pby_new)} performedBy entries for new docs"


# Golden set relatedTo tests
class TestGoldenSetRelatedTo:
    def test_relatedto_total_entries_gte_20(self):
        gs = _load_json("ws5_v3_golden_set.json")
        rto = [e for e in gs["golden_set"] if e["predicate"] == "relatedTo"]
        assert len(rto) >= 20

    def test_relatedto_correct_entries_gte_15(self):
        gs = _load_json("ws5_v3_golden_set.json")
        rto_correct = [
            e for e in gs["golden_set"] if e["predicate"] == "relatedTo" and e["label"] == "CORRECT"
        ]
        assert len(rto_correct) >= 15

    def test_relatedto_has_new_doc_entries(self):
        gs = _load_json("ws5_v3_golden_set.json")
        new_doc_ids = {f"doc_{i}" for i in range(23, 31)}
        rto_new = [
            e
            for e in gs["golden_set"]
            if e["predicate"] == "relatedTo"
            and any(d in (e.get("document_id") or "") for d in new_doc_ids)
        ]
        assert len(rto_new) >= 8, f"Only {len(rto_new)} relatedTo entries for new docs"


# Compute gates structure tests
class TestComputeGates:
    def test_golden_set_total_gte_400(self):
        gs = _load_json("ws5_v3_golden_set.json")
        assert gs["total_examples"] >= 400

    def test_golden_set_version_v3(self):
        gs = _load_json("ws5_v3_golden_set.json")
        assert gs["version"] == "v3"

    def test_golden_set_has_per_predicate_counts(self):
        gs = _load_json("ws5_v3_golden_set.json")
        assert "performedBy" in gs["per_predicate"]
        assert "relatedTo" in gs["per_predicate"]
        assert gs["per_predicate"]["performedBy"] >= 20
        assert gs["per_predicate"]["relatedTo"] >= 20
