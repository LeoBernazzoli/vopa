"""Unit tests for all V15.2 changes (G1.1-G2.12)."""

import json
import sys
from pathlib import Path

# Add extract.py's directory to path
EXTRACT_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "experiments" / "vopa15"
sys.path.insert(0, str(EXTRACT_DIR))

from extract import (  # noqa: E402
    _attach_relation_contract_fields,
    _dedup_provenances,
    _dedup_relations_prefer_evidence,
    _guess_input_mode,
    _heading_score,
    _is_index_like_line,
    _is_probable_toc_page,
    _mode_conf_threshold,
    _repair_prerequisite_cycles,
    _split_local_global_entities,
    _type_aware_orphan_entities,
    adaptive_call_timeout,
    adaptive_pipeline_timeout,
    assign_entity_ids,
    compute_coverage_gap,
    compute_entity_id,
    consolidate_entities,
    enrich_role_style_relations,
    load_checkpoint,
    save_checkpoint,
    structural_extraction,
)


class TestEntityId:
    """G2.1: entity_id deterministic hash (D09)."""

    def test_determinism(self):
        """Same name+type always produces same ID."""
        id1 = compute_entity_id("Fotosintesi Clorofilliana", "concept")
        id2 = compute_entity_id("Fotosintesi Clorofilliana", "concept")
        assert id1 == id2

    def test_case_insensitive(self):
        """entity_id is case-insensitive on name."""
        id_lower = compute_entity_id("fotosintesi", "concept")
        id_upper = compute_entity_id("FOTOSINTESI", "concept")
        id_mixed = compute_entity_id("Fotosintesi", "concept")
        assert id_lower == id_upper == id_mixed

    def test_strip_whitespace(self):
        """Leading/trailing whitespace is stripped."""
        id_clean = compute_entity_id("HACCP", "term")
        id_padded = compute_entity_id("  HACCP  ", "term")
        assert id_clean == id_padded

    def test_different_types_differ(self):
        """Same name with different types produces different IDs."""
        id_concept = compute_entity_id("HACCP", "concept")
        id_term = compute_entity_id("HACCP", "term")
        assert id_concept != id_term

    def test_length_16(self):
        """entity_id is exactly 16 hex chars."""
        eid = compute_entity_id("Test Entity", "concept")
        assert len(eid) == 16
        assert all(c in "0123456789abcdef" for c in eid)


class TestProvenanceDedup:
    """G2.5: Provenance dedup and D02 cap at 20."""

    def test_dedup_by_key(self):
        provs = [
            {"chunk_start": 0, "chunk_end": 100, "model": "qwen", "strategy": "per-section"},
            {"chunk_start": 0, "chunk_end": 100, "model": "qwen", "strategy": "per-section"},
            {"chunk_start": 0, "chunk_end": 100, "model": "deepseek", "strategy": "per-section"},
        ]
        result = _dedup_provenances(provs)
        assert len(result) == 2  # one qwen + one deepseek

    def test_cap_at_20(self):
        provs = [
            {"chunk_start": i, "chunk_end": i + 10, "model": f"m{i}", "strategy": "s"}
            for i in range(30)
        ]
        result = _dedup_provenances(provs)
        assert len(result) == 20

    def test_empty_input(self):
        assert _dedup_provenances([]) == []


class TestCoverageGap:
    """G2.7: Coverage gap policy (D01)."""

    def test_full_coverage(self):
        text = "A" * 1000
        entities = [{"provenance": [{"chunk_start": 0, "chunk_end": 1000}]}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "ok"
        assert result["gap_pct"] == 0.0
        assert result["coverage_pct"] == 100.0

    def test_no_coverage(self):
        text = "A" * 100
        entities = [{"provenance": []}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "hard_fail"
        assert result["gap_pct"] == 100.0

    def test_warning_threshold(self):
        """5-10% gap = warning."""
        text = "A" * 100
        # Cover 93 chars → 7% gap
        entities = [{"provenance": [{"chunk_start": 0, "chunk_end": 93}]}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "warning"

    def test_soft_fail_threshold(self):
        """10-15% gap = soft_fail."""
        text = "A" * 100
        # Cover 88 chars → 12% gap
        entities = [{"provenance": [{"chunk_start": 0, "chunk_end": 88}]}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "soft_fail"

    def test_hard_fail_threshold(self):
        """>=15% gap = hard_fail."""
        text = "A" * 100
        # Cover 80 chars → 20% gap
        entities = [{"provenance": [{"chunk_start": 0, "chunk_end": 80}]}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "hard_fail"

    def test_empty_text(self):
        result = compute_coverage_gap("", [])
        assert result["status"] == "ok"

    def test_overlapping_provenance(self):
        """Overlapping spans should not double-count."""
        text = "A" * 100
        entities = [
            {
                "provenance": [
                    {"chunk_start": 0, "chunk_end": 60},
                    {"chunk_start": 40, "chunk_end": 100},
                ]
            }
        ]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "ok"
        assert result["coverage_pct"] == 100.0

    def test_uses_internal_provenances_key(self):
        """Should also work with _provenances key (pre-rename)."""
        text = "A" * 100
        entities = [{"_provenances": [{"chunk_start": 0, "chunk_end": 100}]}]
        result = compute_coverage_gap(text, entities)
        assert result["status"] == "ok"


class TestAdaptiveTimeout:
    """G2.8: Adaptive timeout formula (D13)."""

    def test_small_text_floor(self):
        """Very small text gets minimum 15 minutes."""
        assert adaptive_pipeline_timeout(1000) == 15.0

    def test_large_text_ceiling(self):
        """Very large text capped at 90 minutes."""
        assert adaptive_pipeline_timeout(1_000_000) == 90.0

    def test_mid_range(self):
        """60k chars → 10 minutes, but floor at 15."""
        result = adaptive_pipeline_timeout(60000)
        assert result == 15.0  # 60000/6000 = 10, but floor is 15

    def test_exact_boundary(self):
        """90k chars → 15 minutes exactly."""
        assert adaptive_pipeline_timeout(90000) == 15.0

    def test_above_floor(self):
        """180k chars → 30 minutes."""
        assert adaptive_pipeline_timeout(180000) == 30.0

    def test_call_timeout_small(self):
        """Small section gets minimum 30 seconds."""
        assert adaptive_call_timeout(100) == 30.0

    def test_call_timeout_large(self):
        """Large section capped at 180 seconds."""
        assert adaptive_call_timeout(100000) == 180.0


class TestStep0ModeThreshold:
    """D05: Step 0 confidence thresholds per input mode."""

    def test_pdf_threshold(self):
        assert _mode_conf_threshold("pdf") == 0.75

    def test_md_threshold(self):
        assert _mode_conf_threshold("md") == 0.70

    def test_pptx_threshold(self):
        assert _mode_conf_threshold("pptx") == 0.65

    def test_audio_threshold(self):
        assert _mode_conf_threshold("audio") == 0.60

    def test_unknown_mode_default(self):
        assert _mode_conf_threshold("weird") == 0.70


class TestInputModeGuess:
    """Step 0 mode detection from file extension."""

    def test_guess_text_modes(self):
        assert _guess_input_mode(Path("doc.pdf")) == "pdf"
        assert _guess_input_mode(Path("doc.md")) == "md"
        assert _guess_input_mode(Path("doc.pptx")) == "pptx"

    def test_guess_media_modes(self):
        assert _guess_input_mode(Path("lecture.mp3")) == "audio"
        assert _guess_input_mode(Path("lesson.mp4")) == "video"

    def test_guess_unknown(self):
        assert _guess_input_mode(Path("doc.bin")) == "unknown"


class TestStructureSignals:
    """PDF structure signal heuristics (TOC/heading)."""

    def test_index_like_line(self):
        assert _is_index_like_line("1.2 Accesso al sistema .......... 12")
        assert _is_index_like_line("Indice")
        assert not _is_index_like_line("Il sistema garantisce tracciabilità completa.")

    def test_probable_toc_page(self):
        page_lines = [
            "Indice",
            "1 Introduzione .......... 3",
            "1.1 Accesso .......... 5",
            "2 Configurazione .......... 9",
        ]
        assert _is_probable_toc_page(page_lines)
        assert not _is_probable_toc_page(["Paragrafo normale", "Altro testo descrittivo"])

    def test_heading_score_prefers_large_bold_numbered(self):
        line = {"text": "2.1 Nuovi generi", "size": 18.0, "bold": True, "color": 123}
        score = _heading_score(line, body_font=11.0, dominant_color=0)
        assert score >= 2.0


class TestCheckpointRoundtrip:
    """G2.6: Checkpoint save + load roundtrip."""

    def test_save_and_load(self, tmp_path, monkeypatch):
        """Checkpoint data survives save→load cycle."""
        monkeypatch.setattr("extract.CHECKPOINT_DIR", tmp_path)
        data = {"merged": [{"name": "Test", "type": "concept"}], "count": 42}
        save_checkpoint("test_tag", "step2_merge", data)
        loaded = load_checkpoint("test_tag", "step2_merge")
        assert loaded is not None
        assert loaded["merged"] == data["merged"]
        assert loaded["count"] == 42

    def test_load_missing_returns_none(self, tmp_path, monkeypatch):
        monkeypatch.setattr("extract.CHECKPOINT_DIR", tmp_path)
        assert load_checkpoint("nonexistent", "step0") is None

    def test_schema_version(self, tmp_path, monkeypatch):
        """Checkpoint file includes schema_version."""
        monkeypatch.setattr("extract.CHECKPOINT_DIR", tmp_path)
        save_checkpoint("test_tag", "step0", {"x": 1})
        cp_file = tmp_path / "cp_test_tag_step0.json"
        assert cp_file.exists()
        cp = json.loads(cp_file.read_text())
        assert cp["schema_version"] == "1.0"


class TestVoteCountSum:
    """G1.2 regression: vote_count should SUM, not MAX."""

    def test_vote_count_sum_in_consolidation(self):
        """When consolidating, vote counts should be summed."""
        # Use names with ratio >= 0.70 so consolidation actually merges them
        # "Analisi HACCP" (14) / "Analisi HACCP base" (18) = 0.78
        entities = [
            {
                "name": "Analisi HACCP base",
                "type": "concept",
                "definition": "Full analysis",
                "aliases": [],
                "confidence": 0.9,
                "vote_count": 5,
                "_provenances": [],
            },
            {
                "name": "Analisi HACCP",
                "type": "concept",
                "definition": "Analysis",
                "aliases": [],
                "confidence": 0.8,
                "vote_count": 3,
                "_provenances": [],
            },
        ]
        result = consolidate_entities(entities)
        # Should merge into one entity with vote_count = 5 + 3 = 8
        assert len(result) == 1
        assert result[0]["vote_count"] == 8


class TestMorphStemDisabled:
    """G1.1 regression: morph stem OFF by default."""

    def test_use_morph_stem_default(self):
        from extract import USE_MORPH_STEM

        assert USE_MORPH_STEM is False


class TestIsARelationType:
    """G2.9: IS_A relation type in enum."""

    def test_is_a_in_enum(self):
        from vopa.v14.models.enums import RelationType

        assert hasattr(RelationType, "IS_A")
        assert RelationType.IS_A.value == "is_a"

    def test_serialization_roundtrip(self):
        from vopa.v14.models.enums import RelationType

        rt = RelationType.IS_A
        assert RelationType(rt.value) == rt


class TestStructuralSupplementContract:
    """Regression: structural entities must respect output contract fields."""

    def test_structural_entities_have_vote_and_provenance(self):
        text = "Primo Termine – Secondo Termine – Terzo Termine\n"
        entities = structural_extraction(text)
        assert len(entities) == 3
        for e in entities:
            assert e.get("vote_count") == 1
            provs = e.get("_provenances", [])
            assert isinstance(provs, list) and len(provs) == 1
            prov = provs[0]
            assert prov["model"] == "structural"
            assert prov["strategy"] == "structural"
            assert isinstance(prov["chunk_start"], int)
            assert isinstance(prov["chunk_end"], int)
            assert prov["chunk_start"] < prov["chunk_end"]


class TestAssignEntityIds:
    """Regression: entities added late in pipeline still get entity_id."""

    def test_assigns_missing_ids(self):
        entities = [
            {"name": "Fotosintesi", "type": "concept"},
            {"name": "Clorofilla", "type": "term"},
        ]
        assign_entity_ids(entities)
        for e in entities:
            assert "entity_id" in e
            assert isinstance(e["entity_id"], str)
            assert len(e["entity_id"]) == 16

    def test_reassigns_duplicate_existing_ids(self):
        entities = [
            {"name": "Fotosintesi", "type": "concept", "entity_id": "aaaaaaaaaaaaaaaa"},
            {"name": "Clorofilla", "type": "term", "entity_id": "aaaaaaaaaaaaaaaa"},
        ]
        assign_entity_ids(entities)
        ids = [e["entity_id"] for e in entities]
        assert len(set(ids)) == 2


class TestRoleStyleRelationEnrichment:
    """Regression: isolated authors should gain contextual style links."""

    def test_adds_role_style_link_on_provenance_overlap(self):
        entities = [
            {
                "name": "Dante Alighieri",
                "type": "role",
                "definition": "Poeta italiano.",
                "_provenances": [{"chunk_start": 100, "chunk_end": 220}],
            },
            {
                "name": "Dolce Stil Novo",
                "type": "concept",
                "definition": "Corrente poetica del Duecento.",
                "vote_count": 10,
                "confidence": 0.9,
                "_provenances": [{"chunk_start": 150, "chunk_end": 260}],
            },
        ]
        enriched = enrich_role_style_relations(entities, relations=[])
        assert len(enriched) == 1
        r = enriched[0]
        assert r["source_name"] == "Dante Alighieri"
        assert r["target_name"] == "Dolce Stil Novo"
        assert r["relation_type"] == "related_to"

    def test_does_not_add_link_without_overlap(self):
        entities = [
            {
                "name": "Dante Alighieri",
                "type": "role",
                "definition": "Poeta italiano.",
                "_provenances": [{"chunk_start": 0, "chunk_end": 50}],
            },
            {
                "name": "Dolce Stil Novo",
                "type": "concept",
                "definition": "Corrente poetica del Duecento.",
                "vote_count": 10,
                "confidence": 0.9,
                "_provenances": [{"chunk_start": 500, "chunk_end": 560}],
            },
        ]
        enriched = enrich_role_style_relations(entities, relations=[])
        assert enriched == []


class TestRelationScopeFilter:
    """Step 3 scope filter: LOCAL vs GLOBAL based on provenance strategies."""

    def test_global_only_strategies_mark_global(self):
        entities = [
            {
                "name": "Nodo G",
                "type": "concept",
                "_provenances": [
                    {"strategy": "group-5", "chunk_start": 0, "chunk_end": 100},
                    {"strategy": "whole-text", "chunk_start": 0, "chunk_end": 1000},
                ],
            }
        ]
        local, global_only = _split_local_global_entities(entities)
        assert len(local) == 0
        assert len(global_only) == 1

    def test_per_section_marks_local(self):
        entities = [
            {
                "name": "Nodo L",
                "type": "concept",
                "_provenances": [{"strategy": "per-section", "chunk_start": 10, "chunk_end": 80}],
            }
        ]
        local, global_only = _split_local_global_entities(entities)
        assert len(local) == 1
        assert len(global_only) == 0


class TestRelationDedupPriority:
    """Step 5 merge policy: text-grounded relations win on duplicates."""

    def test_prefers_text_evidence_over_higher_confidence_without_evidence(self):
        rels = [
            {
                "source_name": "A",
                "target_name": "B",
                "relation_type": "related_to",
                "confidence": 0.95,
                "has_text_evidence": False,
                "source_step": "step_4a_spine",
            },
            {
                "source_name": "A",
                "target_name": "B",
                "relation_type": "related_to",
                "confidence": 0.70,
                "has_text_evidence": True,
                "source_step": "step_3_local",
            },
        ]
        out = _dedup_relations_prefer_evidence(rels)
        assert len(out) == 1
        assert out[0]["source_step"] == "step_3_local"


class TestTypeAwareOrphans:
    """Step 4.B must evaluate orphan status by relation type."""

    def test_related_to_only_is_orphan(self):
        entities = [{"name": "A"}, {"name": "B"}, {"name": "C"}]
        relations = [
            {"source_name": "A", "target_name": "B", "relation_type": "related_to"},
            {"source_name": "A", "target_name": "C", "relation_type": "related_to"},
        ]
        out = _type_aware_orphan_entities(entities, relations)
        names = {e["name"] for e in out}
        assert "A" in names

    def test_strong_structural_links_not_orphan(self):
        entities = [{"name": "A"}, {"name": "B"}, {"name": "C"}, {"name": "D"}]
        relations = [
            {"source_name": "A", "target_name": "B", "relation_type": "part_of"},
            {"source_name": "A", "target_name": "C", "relation_type": "part_of"},
            {"source_name": "A", "target_name": "D", "relation_type": "is_a"},
        ]
        out = _type_aware_orphan_entities(entities, relations)
        names = {e["name"] for e in out}
        assert "A" not in names


class TestRelationContractFields:
    """Final relations should carry entity IDs and doc metadata."""

    def test_attach_contract_fields(self):
        entities = [
            {"name": "Fotosintesi", "entity_id": "aaaaaaaaaaaaaaaa"},
            {"name": "ATP", "entity_id": "bbbbbbbbbbbbbbbb"},
        ]
        rels = [
            {
                "source_name": "Fotosintesi",
                "target_name": "ATP",
                "relation_type": "uses",
                "source_step": "step_3_local",
            }
        ]
        out = _attach_relation_contract_fields(rels, entities, doc_id="doc.md")
        assert len(out) == 1
        r = out[0]
        assert r["source_entity_id"] == "aaaaaaaaaaaaaaaa"
        assert r["target_entity_id"] == "bbbbbbbbbbbbbbbb"
        assert r["source_doc_id"] == "doc.md"
        assert isinstance(r["id"], str) and len(r["id"]) == 16


class TestPrerequisiteDagRepair:
    """Step 5 DAG checker should break prerequisite cycles."""

    def test_breaks_simple_cycle(self):
        rels = [
            {
                "source_name": "A",
                "target_name": "B",
                "relation_type": "prerequisite",
                "confidence": 0.9,
                "has_text_evidence": True,
                "source_step": "step_3_local",
            },
            {
                "source_name": "B",
                "target_name": "A",
                "relation_type": "prerequisite",
                "confidence": 0.5,
                "has_text_evidence": False,
                "source_step": "step_4a_spine",
            },
        ]
        out = _repair_prerequisite_cycles(rels)
        # One edge removed, cycle resolved.
        assert len(out) == 1
