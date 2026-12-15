"""Unit tests for v15.2.1 structure/dedup upgrades."""

import sys
from pathlib import Path

# Add extract.py's directory to path
EXTRACT_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "experiments" / "vopa15"
sys.path.insert(0, str(EXTRACT_DIR))

from extract import (  # noqa: E402
    _build_hierarchical_relation_batches,
    _evidence_alignment_filter,
    _phrase_fallback_relations,
    _prune_weak_related_to,
    _relation_quality_metrics,
    attach_definition_spans,
    cap_entities,
    compute_dynamic_alpha_doc,
    filter_verbose_names,
    normalize_entity_type,
    normalize_entity_types_inplace,
    similarity_resolver_v2,
)


class TestDynamicAlphaDoc:
    def test_alpha_range(self):
        parser_meta = {
            "outline_confidence": 0.8,
            "page_typing": [{"confidence": 0.9}, {"confidence": 0.8}],
        }
        sections = [
            {"heading": "Capitolo 1"},
            {"heading": "Sezione 1.1"},
            {"heading": "Sezione 1.2"},
        ]
        alpha = compute_dynamic_alpha_doc(parser_meta, sections)
        assert 0.10 <= alpha <= 0.45

    def test_alpha_higher_with_better_structure(self):
        strong_meta = {
            "outline_confidence": 0.92,
            "page_typing": [{"confidence": 0.90}],
        }
        weak_meta = {
            "outline_confidence": 0.20,
            "page_typing": [{"confidence": 0.40}],
        }
        strong_sections = [{"heading": "H1"}, {"heading": "H2"}, {"heading": "H3"}]
        weak_sections = [{"heading": ""}, {"heading": ""}, {"heading": ""}]
        assert compute_dynamic_alpha_doc(strong_meta, strong_sections) > compute_dynamic_alpha_doc(
            weak_meta, weak_sections
        )

    def test_cap_entities_uses_alpha_doc(self):
        entities = [
            {
                "name": "Nodo Semantico",
                "type": "concept",
                "confidence": 0.7,
                "vote_count": 5,
                "structural_signal": 0.1,
            },
            {
                "name": "Nodo Strutturale",
                "type": "concept",
                "confidence": 0.7,
                "vote_count": 5,
                "structural_signal": 0.95,
            },
        ]
        ranked_high_alpha = cap_entities(list(entities), text_length=100, alpha_doc=0.45)
        assert ranked_high_alpha[0]["name"] == "Nodo Strutturale"


class TestTaxonomyL1:
    def test_normalize_entity_type_maps_legacy(self):
        assert normalize_entity_type("procedure") == "process"
        assert normalize_entity_type("role") == "actor"
        assert normalize_entity_type("tool") == "artifact"
        assert normalize_entity_type("policy") == "norm"
        assert normalize_entity_type("metric") == "measure"
        assert normalize_entity_type("reference") == "source"

    def test_normalize_entity_types_inplace_sets_l1(self):
        entities = [
            {"name": "RSPP", "type": "role"},
            {"name": "HACCP", "type": "procedure"},
            {"name": "ISO 9001", "type": "policy"},
        ]
        normalize_entity_types_inplace(entities)
        assert [e["type"] for e in entities] == ["actor", "process", "norm"]
        assert all("legacy_type" in e for e in entities)


class TestSimilarityResolverV2:
    def test_merges_unicode_apostrophe_variants(self):
        entities = [
            {
                "name": "Langue d'oil",
                "type": "term",
                "aliases": [],
                "confidence": 0.8,
                "vote_count": 2,
                "_provenances": [
                    {"chunk_start": 10, "chunk_end": 30, "chapter_id": 1, "section_id": "1"}
                ],
            },
            {
                "name": "Langue d’oil",
                "type": "term",
                "aliases": [],
                "confidence": 0.9,
                "vote_count": 3,
                "_provenances": [
                    {"chunk_start": 40, "chunk_end": 70, "chapter_id": 1, "section_id": "1"}
                ],
            },
        ]
        merged, events, review, counts = similarity_resolver_v2(entities)
        assert len(merged) == 1
        assert counts["merge"] >= 1
        assert len(events) >= 1
        assert review == []

    def test_review_state_for_near_match(self):
        entities = [
            {
                "name": "Sistema HACCP",
                "type": "concept",
                "aliases": [],
                "confidence": 0.7,
                "vote_count": 3,
                "_provenances": [
                    {"chunk_start": 0, "chunk_end": 100, "chapter_id": 1, "section_id": "1"}
                ],
            },
            {
                "name": "Sistemi HACCP",
                "type": "concept",
                "aliases": [],
                "confidence": 0.71,
                "vote_count": 3,
                "_provenances": [
                    {"chunk_start": 120, "chunk_end": 200, "chapter_id": 2, "section_id": "2"}
                ],
            },
        ]
        merged, events, review, counts = similarity_resolver_v2(entities)
        assert len(merged) in {1, 2}
        assert counts["review"] >= 1 or len(review) >= 1

    def test_modal_merge_stilnovo_variants(self):
        entities = [
            {
                "name": "Stil novo",
                "type": "concept",
                "aliases": [],
                "definition": "Corrente poetica del Duecento.",
                "confidence": 0.9,
                "vote_count": 4,
                "_provenances": [
                    {"chunk_start": 0, "chunk_end": 120, "chapter_id": 1, "section_id": "1"}
                ],
            },
            {
                "name": "manifesto della nuova linea stilnovistica",
                "type": "concept",
                "aliases": [],
                "definition": "Manifesto della linea poetica dello Stilnovo.",
                "confidence": 0.9,
                "vote_count": 1,
                "_provenances": [
                    {"chunk_start": 130, "chunk_end": 260, "chapter_id": 1, "section_id": "1"}
                ],
            },
        ]
        merged, events, review, counts = similarity_resolver_v2(
            entities,
            input_mode="pdf",
            parser_meta={"outline_confidence": 0.9, "heading_coverage": 80.0},
        )
        assert len(merged) in {1, 2}
        assert counts["profile_input_mode"] == "pdf"
        assert "profile_merge_threshold" in counts
        assert "profile_review_threshold" in counts


class TestHierarchicalRelationBatches:
    def test_builds_section_chapter_cross_batches(self):
        entities = [
            {
                "name": "Chiesa",
                "type": "concept",
                "vote_count": 4,
                "confidence": 0.9,
                "structural_signal": 0.9,
                "_provenances": [
                    {"chunk_start": 0, "chunk_end": 100, "chapter_id": 1, "section_id": "1"}
                ],
            },
            {
                "name": "Tempo della Chiesa",
                "type": "concept",
                "vote_count": 3,
                "confidence": 0.8,
                "structural_signal": 0.8,
                "_provenances": [
                    {"chunk_start": 120, "chunk_end": 220, "chapter_id": 1, "section_id": "1"}
                ],
            },
            {
                "name": "Mercanti",
                "type": "role",
                "vote_count": 3,
                "confidence": 0.8,
                "structural_signal": 0.75,
                "_provenances": [
                    {"chunk_start": 300, "chunk_end": 380, "chapter_id": 2, "section_id": "3"}
                ],
            },
            {
                "name": "Mercatura",
                "type": "concept",
                "vote_count": 2,
                "confidence": 0.75,
                "structural_signal": 0.7,
                "_provenances": [
                    {"chunk_start": 400, "chunk_end": 520, "chapter_id": 2, "section_id": "4"}
                ],
            },
        ]
        batches = _build_hierarchical_relation_batches(entities)
        assert "section" in batches and "chapter" in batches and "cross" in batches
        assert isinstance(batches["section"], list)
        assert isinstance(batches["chapter"], list)
        assert isinstance(batches["cross"], list)
        assert len(batches["section"]) >= 1


class TestVerboseNameFilter:
    def test_filters_sentence_like_long_concept(self):
        entities = [
            {
                "name": "piano di controllo basato sulla verifica periodica dei punti critici",
                "type": "concept",
                "confidence": 0.90,
                "vote_count": 4,
            }
        ]
        filtered = filter_verbose_names(entities)
        assert filtered == []

    def test_keeps_regular_short_name(self):
        entities = [
            {
                "name": "scuola comunale",
                "type": "concept",
                "confidence": 0.90,
                "vote_count": 5,
            }
        ]
        filtered = filter_verbose_names(entities)
        assert len(filtered) == 1


class TestRelationQualityMetrics:
    def test_relation_quality_metrics_connected_and_isolated(self):
        entities = [
            {"name": "A"},
            {"name": "B"},
            {"name": "C"},
        ]
        relations = [
            {"source_name": "A", "target_name": "B", "relation_type": "related_to"},
        ]
        m = _relation_quality_metrics(entities, relations)
        assert m["connected_nodes"] == 2
        assert m["isolated_nodes"] == 1
        assert 0.0 <= m["connected_nodes_ratio"] <= 1.0

    def test_phrase_fallback_connects_lingua_volgare(self):
        entities = [
            {
                "name": "Stil novo",
                "type": "concept",
                "confidence": 0.95,
                "vote_count": 4,
                "structural_signal": 0.95,
                "aliases": ["Stilnovo"],
            },
            {
                "name": "lingua volgare",
                "type": "concept",
                "confidence": 0.90,
                "vote_count": 1,
                "structural_signal": 0.95,
                "aliases": [],
            },
        ]
        text = (
            "Verso la fine del Duecento lo Stil novo cambia il modo di fare poesia: "
            "si serve della lingua volgare per cantare l'amore con immagini nuove."
        )
        rels = _phrase_fallback_relations(entities, [], text)
        assert any(
            r["source_name"] == "Stil novo"
            and r["target_name"] == "lingua volgare"
            and r["relation_type"] == "uses"
            for r in rels
        )

    def test_evidence_alignment_filter_drops_unaligned_local_evidence(self):
        text = "Dante parla dello Stilnovo e della poesia d'amore."
        relations = [
            {
                "source_name": "Dante",
                "target_name": "Stilnovo",
                "relation_type": "related_to",
                "source_step": "step_3a_intra_section",
                "has_text_evidence": True,
                "evidence_text": "testo che non esiste nel documento originale",
            },
            {
                "source_name": "Dante",
                "target_name": "poesia d'amore",
                "relation_type": "related_to",
                "source_step": "step_3a_intra_section",
                "has_text_evidence": True,
                "evidence_text": "Dante parla dello Stilnovo e della poesia d'amore",
            },
        ]
        kept, stats = _evidence_alignment_filter(relations, text)
        assert len(kept) == 1
        assert stats["checked"] == 2
        assert stats["dropped"] == 1

    def test_prune_weak_related_to_on_dense_nodes(self):
        relations = [
            {
                "source_name": "A",
                "target_name": "B",
                "relation_type": "related_to",
                "confidence": 0.5,
            },
            {"source_name": "A", "target_name": "C", "relation_type": "is_a", "confidence": 0.9},
            {"source_name": "A", "target_name": "D", "relation_type": "part_of", "confidence": 0.9},
            {"source_name": "X", "target_name": "B", "relation_type": "is_a", "confidence": 0.9},
            {"source_name": "Y", "target_name": "B", "relation_type": "part_of", "confidence": 0.9},
        ]
        kept, dropped = _prune_weak_related_to(relations)
        assert dropped == 1
        assert len(kept) == len(relations) - 1

    def test_can_keep_strong_reference_even_if_long(self):
        entities = [
            {
                "name": "Regolamento operativo aziendale per la gestione dei flussi e delle revisioni documentali",
                "type": "source",
                "confidence": 0.99,
                "vote_count": 18,
            }
        ]
        filtered = filter_verbose_names(entities)
        assert len(filtered) == 1

    def test_attach_definition_spans_uses_provenance(self):
        text = "Nel capitolo la fotosintesi clorofilliana converte energia luminosa in energia chimica."
        entities = [
            {
                "name": "fotosintesi clorofilliana",
                "type": "concept",
                "_provenances": [
                    {
                        "chunk_start": 0,
                        "chunk_end": len(text),
                        "page": 12,
                        "chapter_id": 2,
                        "section_id": "2.1",
                    }
                ],
            }
        ]
        changed = attach_definition_spans(entities, text)
        assert changed == 1
        span = entities[0].get("definition_span")
        assert span is not None
        assert span["start"] < span["end"]
        assert "fotosintesi" in span["excerpt"].lower()
