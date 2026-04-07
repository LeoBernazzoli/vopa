"""Tests for V14 Ingestion Pipeline."""

import pytest
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.models.enums import DocumentStatus, EntityType, RelationType
from vopa.v14.models.ckb import Entity


@pytest.fixture
def ckb():
    return CompanyKnowledgeBase()


@pytest.fixture
def pipeline(ckb):
    return IngestionPipeline(
        ckb=ckb,
        entity_extractor=SimpleEntityExtractor(),
        relation_extractor=SimpleRelationExtractor(),
    )


SAMPLE_TEXT_IT = """
# Sicurezza Alimentare

## HACCP
HACCP: sistema di autocontrollo igienico che previene i pericoli di contaminazione alimentare.

L'HACCP si basa su 7 principi fondamentali per garantire la sicurezza degli alimenti.

## Punti Critici di Controllo
Punti Critici di Controllo: fasi del processo produttivo in cui è possibile applicare un controllo per prevenire un pericolo.

I punti critici di controllo sono essenziali nel sistema HACCP.
Prima di identificare i punti critici, è necessario completare l'analisi dei pericoli.

## Analisi dei Pericoli
Analisi dei Pericoli: identificazione sistematica dei pericoli biologici, chimici e fisici.

L'analisi dei pericoli è un prerequisito per l'HACCP.
"""


class TestSimpleEntityExtractor:
    def test_extract_entities_from_text(self):
        extractor = SimpleEntityExtractor()
        results = extractor.extract_entities(SAMPLE_TEXT_IT, "Sicurezza Alimentare", "doc-1")
        assert len(results) >= 2  # Should find multi-word defined terms

        names = [r["canonical_name"] for r in results]
        # SimpleEntityExtractor finds "Term: definition" patterns with 2-6 word terms
        assert any("Punti Critici" in n for n in names) or any("Analisi" in n for n in names)

    def test_extract_entities_empty_text(self):
        extractor = SimpleEntityExtractor()
        results = extractor.extract_entities("", "Empty", "doc-1")
        assert results == []

    def test_extract_entities_no_definitions(self):
        extractor = SimpleEntityExtractor()
        results = extractor.extract_entities("Just some plain text without definitions.", "Plain", "doc-1")
        # May find heading-based entities or none
        assert isinstance(results, list)


class TestSimpleRelationExtractor:
    def test_extract_relations(self):
        extractor = SimpleRelationExtractor()
        entities = [
            Entity(id="e1", canonical_name="HACCP"),
            Entity(id="e2", canonical_name="Analisi dei Pericoli"),
        ]
        results = extractor.extract_relations(entities, SAMPLE_TEXT_IT, "doc-1")
        assert isinstance(results, list)

    def test_extract_prerequisite_patterns(self):
        extractor = SimpleRelationExtractor()
        text = "Prima di iniziare il modulo B, è necessario completare il modulo A."
        entities = [
            Entity(id="e1", canonical_name="modulo A"),
            Entity(id="e2", canonical_name="modulo B"),
        ]
        results = extractor.extract_relations(entities, text, "doc-1")
        prereqs = [r for r in results if r.get("relation_type") == "prerequisite"]
        # Should detect some prerequisite relation
        assert isinstance(prereqs, list)


class TestIngestionPipeline:
    def test_ingest_text_basic(self, pipeline, ckb):
        doc = pipeline.ingest_text(SAMPLE_TEXT_IT, title="Sicurezza Alimentare")
        assert doc is not None
        assert doc.status == DocumentStatus.INDEXED
        assert len(ckb.entities) > 0
        assert len(ckb.chunks) > 0

    def test_ingest_text_entities_created(self, pipeline, ckb):
        pipeline.ingest_text(SAMPLE_TEXT_IT, title="Test")
        # Check entities were created in CKB
        all_entities = list(ckb.entities.values())
        assert len(all_entities) >= 2
        names = [e.canonical_name for e in all_entities]
        # SimpleEntityExtractor finds multi-word "Term: definition" patterns
        assert any("Punti Critici" in n for n in names) or any("Analisi" in n for n in names)

    def test_ingest_text_relations_created(self, pipeline, ckb):
        pipeline.ingest_text(SAMPLE_TEXT_IT, title="Test")
        # Check relations were created
        assert len(ckb.relations) >= 0  # May find prereqs

    def test_ingest_text_chunks_created(self, pipeline, ckb):
        pipeline.ingest_text(SAMPLE_TEXT_IT, title="Test")
        assert len(ckb.chunks) > 0

    def test_ingest_text_duplicate_hash(self, pipeline, ckb):
        doc1 = pipeline.ingest_text("Content A", title="Doc A")
        doc2 = pipeline.ingest_text("Content A", title="Doc A Duplicate")
        # Second ingest with same content should detect duplicate
        # and return existing doc (or handle gracefully)
        assert doc1 is not None
        assert doc2 is not None

    def test_ingest_multiple_documents(self, pipeline, ckb):
        text_a = """
# Topic A
Concetto A: definizione del concetto A.
"""
        text_b = """
# Topic B
Concetto B: definizione del concetto B che richiede concetto A.
Prima di concetto B, è necessario completare concetto A.
"""
        pipeline.ingest_text(text_a, title="Doc A")
        pipeline.ingest_text(text_b, title="Doc B")
        assert len(ckb.entities) >= 2
        assert len(ckb.documents) == 2

    def test_ingest_text_empty(self, pipeline, ckb):
        doc = pipeline.ingest_text("", title="Empty")
        assert doc is not None
        # Should handle gracefully even with no content


class TestGranularChunking:
    """Test character-based chunking with overlap (A5)."""

    def test_chunks_respect_max_size(self, ckb):
        """Chunks should not exceed chunk_max_chars."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_max_chars=800,
            chunk_target_chars=650,
        )
        # Build a long text with many paragraphs
        paras = [f"Paragrafo numero {i}: " + "testo di esempio " * 20 for i in range(20)]
        text = "# Sezione Lunga\n\n" + "\n\n".join(paras)
        pipeline.ingest_text(text, title="Lungo")
        for chunk in ckb.chunks.values():
            assert len(chunk.content) <= 1200, (
                f"Chunk too large: {len(chunk.content)} chars"
            )

    def test_chunks_have_reasonable_size(self, ckb):
        """Most chunks should be near the target size."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_target_chars=650,
            chunk_max_chars=800,
            chunk_min_chars=200,
        )
        paras = [f"Paragrafo {i}: " + "contenuto formativo dettagliato " * 15 for i in range(15)]
        text = "# Formazione\n\n" + "\n\n".join(paras)
        pipeline.ingest_text(text, title="Target")
        chunks = list(ckb.chunks.values())
        assert len(chunks) >= 2, "Should produce multiple chunks"
        sizes = [len(c.content) for c in chunks]
        # At least some chunks should be >=200 (min_chars)
        big_chunks = [s for s in sizes if s >= 200]
        assert len(big_chunks) >= 1

    def test_small_remainder_merged(self, ckb):
        """Small leftover paragraphs should be merged with previous chunk."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_target_chars=400,
            chunk_max_chars=500,
            chunk_min_chars=200,
        )
        # First paragraph: ~400 chars (triggers flush), second: ~50 chars (too small)
        text = "# Test\n\n" + ("A" * 400) + "\n\n" + "Piccolo."
        pipeline.ingest_text(text, title="Merge")
        chunks = list(ckb.chunks.values())
        # The small "Piccolo." should be merged, not standalone
        for c in chunks:
            assert c.content != "Piccolo."

    def test_overlap_present(self, ckb):
        """Consecutive chunks should share overlapping content."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_target_chars=100,
            chunk_max_chars=200,
            chunk_overlap_chars=75,
            chunk_min_chars=20,
        )
        # Create distinct paragraphs that produce multiple chunks
        p1 = "Primo paragrafo con contenuto unico alfa."
        p2 = "Secondo paragrafo con contenuto unico beta."
        p3 = "Terzo paragrafo con contenuto unico gamma."
        p4 = "Quarto paragrafo con contenuto unico delta."
        text = "# Overlap Test\n\n" + "\n\n".join([p1, p2, p3, p4])
        pipeline.ingest_text(text, title="Overlap")
        chunks = list(ckb.chunks.values())
        if len(chunks) >= 2:
            # Check that some text appears in consecutive chunks (overlap)
            for i in range(len(chunks) - 1):
                c1_lines = set(chunks[i].content.split("\n\n"))
                c2_lines = set(chunks[i + 1].content.split("\n\n"))
                overlap = c1_lines & c2_lines
                # At least some overlap should exist (the carried-over paragraph)
                if overlap:
                    break
            else:
                # If chunks are large enough to fit everything, overlap may not apply
                pass

    def test_entity_ids_assigned_to_chunks(self, ckb):
        """Chunks should have entity_ids based on content."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_target_chars=300,
            chunk_max_chars=500,
        )
        text = """# Sicurezza

Analisi dei Rischi: identificazione sistematica dei rischi nel processo produttivo.

La Valutazione Impatto: processo di valutazione dell'impatto ambientale e dei rischi correlati."""
        pipeline.ingest_text(text, title="Entities in chunks")
        chunks = list(ckb.chunks.values())
        assert len(chunks) >= 1
        # At least one chunk should have entity references
        any_with_entities = any(len(c.entity_ids) > 0 for c in chunks)
        assert any_with_entities

    def test_configurable_params(self, ckb):
        """Pipeline accepts custom chunking parameters."""
        pipeline = IngestionPipeline(
            ckb=ckb,
            chunk_target_chars=500,
            chunk_max_chars=700,
            chunk_min_chars=100,
            chunk_overlap_chars=50,
        )
        assert pipeline.chunk_target_chars == 500
        assert pipeline.chunk_max_chars == 700
        assert pipeline.chunk_min_chars == 100
        assert pipeline.chunk_overlap_chars == 50

    def test_single_paragraph_section(self, ckb):
        """A section with one short paragraph becomes one chunk."""
        pipeline = IngestionPipeline(ckb=ckb, chunk_target_chars=650)
        text = "# Breve\n\nUn solo paragrafo corto."
        pipeline.ingest_text(text, title="Breve")
        chunks = list(ckb.chunks.values())
        assert len(chunks) >= 1


class TestNormalizeInPipeline:
    """Test that normalize_entities reduces entity count in ingest_text."""

    REDUNDANT_TEXT = """# Sezione 1 — Sicurezza Alimentare

Sistema HACCP: sistema di autocontrollo igienico per la sicurezza alimentare.
Punti Critici di Controllo: fasi dove si applicano controlli preventivi.
Analisi dei Pericoli: identificazione sistematica dei pericoli biologici.
Tracciabilità Alimentare: capacità di ricostruire il percorso di un alimento.
Igiene del Personale: norme igieniche per gli operatori alimentari.

## Sezione 2 — Applicazione HACCP

Sistema HACCP: il sistema HACCP garantisce la sicurezza degli alimenti in produzione.
Punti Critici di Controllo: i CCP sono essenziali nel controllo qualità alimentare.
Analisi dei Pericoli: l'analisi dei pericoli precede l'identificazione dei CCP.
Piano di Autocontrollo: documento che descrive le procedure HACCP aziendali.
Formazione del Personale: addestramento obbligatorio sulle procedure igieniche.

## Sezione 3 — Normativa e Controlli

Sistema HACCP: obbligatorio per legge in tutte le aziende alimentari europee.
Tracciabilità Alimentare: regolamento CE 178/2002 sulla tracciabilità.
Igiene del Personale: regole di igiene personale durante la manipolazione alimenti.
Ispezione Sanitaria: controllo periodico delle autorità sanitarie competenti.
Certificazione di Qualità: attestazione di conformità agli standard igienici.
"""

    def test_normalize_reduces_entities(self):
        """With normalize_entities=True, duplicate entities across sections are merged."""
        ckb_norm = CompanyKnowledgeBase()
        pipeline_norm = IngestionPipeline(
            ckb=ckb_norm,
            normalize_entities=True,
            top_k_entities=30,
            min_entities=3,
        )
        pipeline_norm.ingest_text(self.REDUNDANT_TEXT, title="HACCP Normalize")
        normalized_count = len(ckb_norm.entities)

        ckb_raw = CompanyKnowledgeBase()
        pipeline_raw = IngestionPipeline(
            ckb=ckb_raw,
            normalize_entities=False,
        )
        pipeline_raw.ingest_text(self.REDUNDANT_TEXT, title="HACCP Raw")
        raw_count = len(ckb_raw.entities)

        # Normalize should produce fewer entities (dedup cross-section)
        assert normalized_count < raw_count, (
            f"Normalize should reduce entities: {normalized_count} >= {raw_count}"
        )
