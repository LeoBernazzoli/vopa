"""Tests for _split_long_paragraph() utility and chunking improvements."""

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import IngestionPipeline


@pytest.fixture
def pipeline():
    """Pipeline with default chunk settings (target=650, max=800, min=200)."""
    ckb = CompanyKnowledgeBase()
    return IngestionPipeline(ckb=ckb)


class TestSplitLongParagraph:
    """Tests for _split_long_paragraph() method."""

    def test_under_max_passthrough(self, pipeline):
        """Text under chunk_max_chars returns unchanged."""
        text = "Short paragraph that fits easily."
        result = pipeline._split_long_paragraph(text)
        assert result == [text]

    def test_over_max_sentence_split(self, pipeline):
        """Text over max splits at sentence boundaries."""
        # Build text >800 chars with clear sentence boundaries
        sentences = [
            "Prima frase del paragrafo molto lungo. ",
            "Seconda frase che aggiunge contenuto. ",
            "Terza frase con ulteriori dettagli. ",
            "Quarta frase che continua il discorso. ",
        ]
        # Repeat to exceed 800 chars
        text = ""
        while len(text) < 900:
            for s in sentences:
                text += s
                if len(text) > 900:
                    break

        result = pipeline._split_long_paragraph(text)
        assert len(result) >= 2
        for piece in result:
            assert len(piece) <= pipeline.chunk_max_chars

    def test_no_sentence_hard_split(self, pipeline):
        """Text without sentence-ending punctuation splits at word boundary."""
        # Long text with no periods, question marks, or exclamation marks
        words = ["parola"] * 200  # ~1400 chars with spaces
        text = " ".join(words)
        assert len(text) > pipeline.chunk_max_chars

        result = pipeline._split_long_paragraph(text)
        assert len(result) >= 2
        for piece in result:
            assert len(piece) <= pipeline.chunk_max_chars

    def test_single_newline_text(self, pipeline):
        """Text with single newlines (no double newlines) handled correctly."""
        lines = ["Riga " + str(i) + " del documento" for i in range(50)]
        text = "\n".join(lines)
        assert len(text) > pipeline.chunk_max_chars

        result = pipeline._split_long_paragraph(text)
        assert len(result) >= 2
        for piece in result:
            assert len(piece) <= pipeline.chunk_max_chars

    def test_existing_double_newline_unchanged(self, pipeline):
        """The split only applies to individual paragraphs, not to \n\n splitting.

        A short paragraph should pass through unchanged.
        """
        text = "Questo è un paragrafo breve."
        result = pipeline._split_long_paragraph(text)
        assert result == [text]

    def test_all_chunks_under_max(self, pipeline):
        """All output pieces must be <= chunk_max_chars, regardless of input."""
        # Very long paragraph with mixed punctuation
        text = ("Questa è una frase. " * 100).strip()
        assert len(text) > pipeline.chunk_max_chars

        result = pipeline._split_long_paragraph(text)
        for i, piece in enumerate(result):
            assert len(piece) <= pipeline.chunk_max_chars, (
                f"Piece {i} has {len(piece)} chars, max is {pipeline.chunk_max_chars}"
            )

    def test_overlap_preserved_in_chunking(self, pipeline):
        """When _split_long_paragraph is used in chunk_and_index, overlap still works."""
        # Build a document with one very long section (>800 chars)
        long_text = ("Concetto importante della formazione aziendale. " * 30).strip()
        assert len(long_text) > pipeline.chunk_max_chars

        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="abc123"
        )
        parsed = {
            "title": "Test",
            "sections": [{"content": long_text, "heading": "Sezione 1", "page": 1}],
            "raw_text": long_text,
            "page_count": 1,
        }

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        assert len(chunks) >= 2, "Long paragraph should produce multiple chunks"
        for chunk in chunks:
            assert (
                len(chunk.content)
                <= pipeline.chunk_max_chars + pipeline.chunk_overlap_chars * 2 + 10
            )

    def test_empty_paragraphs_ignored(self, pipeline):
        """Empty strings in the input are ignored."""
        result = pipeline._split_long_paragraph("")
        assert result == [] or result == [""]
        # The method returns [""] for empty since len("") <= max
        # But when used in explode loop, empty strings get filtered by strip()


class TestDotsOCRChunking:
    """Tests for dots.ocr zone-aware chunking."""

    def test_small_main_content_cells_merged(self, pipeline):
        """Small MAIN_CONTENT sections merge up to chunk_target_chars."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr1"
        )
        sections = [
            {
                "content": "Prima sezione breve.",
                "heading": "Intro",
                "page": 1,
                "_zone": "main_content",
            },
            {
                "content": "Seconda sezione breve.",
                "heading": "Intro",
                "page": 1,
                "_zone": "main_content",
            },
            {
                "content": "Terza sezione breve.",
                "heading": "Intro",
                "page": 1,
                "_zone": "main_content",
            },
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 1}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        # All 3 short sections should merge into 1 chunk
        assert len(chunks) == 1
        assert "Prima sezione" in chunks[0].content
        assert "Terza sezione" in chunks[0].content

    def test_large_main_content_split(self, pipeline):
        """Large MAIN_CONTENT sections split via _split_long_paragraph()."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr2"
        )
        long_text = ("Contenuto molto lungo della sezione. " * 40).strip()
        assert len(long_text) > pipeline.chunk_max_chars

        sections = [
            {"content": long_text, "heading": "Grande", "page": 1, "_zone": "main_content"},
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 1}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        assert len(chunks) >= 2
        for chunk in chunks:
            assert len(chunk.content) <= pipeline.chunk_max_chars + 50  # small tolerance

    def test_heading_propagation(self, pipeline):
        """Section-header heading propagates to subsequent chunks."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr3"
        )
        sections = [
            {"content": "Titolo Sezione", "heading": "", "page": 1, "_zone": "heading"},
            {
                "content": "Contenuto dopo il titolo.",
                "heading": "Titolo Sezione",
                "page": 1,
                "_zone": "main_content",
            },
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 1}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        assert len(chunks) == 1
        assert chunks[0].section_title == "Titolo Sezione"

    def test_footnote_attached_as_context(self, pipeline):
        """Footnote sections are appended to the last chunk."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr4"
        )
        sections = [
            {
                "content": "Contenuto principale della pagina.",
                "heading": "Sezione",
                "page": 1,
                "_zone": "main_content",
            },
            {
                "content": "Nota: riferimento bibliografico.",
                "heading": "",
                "page": 1,
                "_zone": "footnote",
            },
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 1}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        assert len(chunks) == 1
        assert "[note]" in chunks[0].content
        assert "riferimento bibliografico" in chunks[0].content

    def test_zone_filtering_only_main_content(self, pipeline):
        """Only MAIN_CONTENT zones produce chunks (skip zones are filtered)."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr5"
        )
        sections = [
            {"content": "Contenuto reale.", "heading": "", "page": 1, "_zone": "main_content"},
            {"content": "Header di pagina", "heading": "", "page": 1, "_zone": "skip"},
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 1}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        assert len(chunks) == 1
        assert "Header di pagina" not in chunks[0].content

    def test_all_chunk_sizes_within_bounds(self, pipeline):
        """All dots.ocr chunks are within size bounds."""
        doc = pipeline.ckb.register_document(
            filename="test.txt", title="Test", content_hash="dotsocr6"
        )
        # Mix of small and large sections
        sections = [
            {"content": "Breve.", "heading": "S1", "page": 1, "_zone": "main_content"},
            {
                "content": ("Lungo contenuto. " * 60).strip(),
                "heading": "S2",
                "page": 1,
                "_zone": "main_content",
            },
            {"content": "Ancora breve.", "heading": "S3", "page": 2, "_zone": "main_content"},
        ]
        parsed = {"title": "Test", "sections": sections, "raw_text": "", "page_count": 2}

        chunks = pipeline._stage_chunk_and_index(parsed, [], doc)
        for chunk in chunks:
            # Main content (excluding footnote annotations) should be bounded
            main_content = chunk.content.split("[note]")[0].strip()
            assert len(main_content) <= pipeline.chunk_max_chars + 50
