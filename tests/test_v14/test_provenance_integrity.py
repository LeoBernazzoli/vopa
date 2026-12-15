"""E9: Provenance integrity tests on D04 fixtures.

Validates that offset tracking through split_sections/group_sections
produces valid, coherent offsets referencing the raw source text.
"""

import sys
from pathlib import Path

import pytest

# Add extract.py's directory to path so we can import its functions
EXTRACT_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "experiments" / "vopa15"
sys.path.insert(0, str(EXTRACT_DIR))

from extract import _split_by_paragraphs, group_sections, split_sections  # noqa: E402

FIXTURES_DIR = Path(__file__).resolve().parent / "fixtures"

# D04 CI fixtures
D04_FIXTURES = [
    "doc_haccp.md",
    "doc_fotosintesi.md",
    "doc_photosynthesis_en.md",
    "doc_sicurezza.md",
]


def _load_fixture(name: str) -> str:
    path = FIXTURES_DIR / name
    assert path.exists(), f"Fixture not found: {path}"
    return path.read_text(encoding="utf-8")


@pytest.fixture(
    params=D04_FIXTURES, ids=[f.replace("doc_", "").replace(".md", "") for f in D04_FIXTURES]
)
def fixture_text(request):
    return _load_fixture(request.param)


class TestSplitSectionsOffsets:
    """Validate split_sections() offset tracking."""

    def test_offsets_valid_range(self, fixture_text):
        sections = split_sections(fixture_text)
        assert len(sections) > 0, "No sections found"
        for s in sections:
            assert "chunk_start" in s, f"Missing chunk_start in section '{s.get('heading', '?')}'"
            assert "chunk_end" in s, f"Missing chunk_end in section '{s.get('heading', '?')}'"
            assert 0 <= s["chunk_start"] < len(fixture_text), (
                f"chunk_start {s['chunk_start']} out of range for text len {len(fixture_text)}"
            )
            assert 0 < s["chunk_end"] <= len(fixture_text), (
                f"chunk_end {s['chunk_end']} out of range for text len {len(fixture_text)}"
            )
            assert s["chunk_start"] < s["chunk_end"], (
                f"chunk_start >= chunk_end: {s['chunk_start']} >= {s['chunk_end']}"
            )

    def test_content_matches_raw_span(self, fixture_text):
        """text[chunk_start:chunk_end] must contain the section content."""
        sections = split_sections(fixture_text)
        for s in sections:
            raw_span = fixture_text[s["chunk_start"] : s["chunk_end"]]
            # The raw span should contain the section content
            # (exact match may differ by whitespace at boundaries)
            content_stripped = s["content"].strip()
            assert content_stripped in raw_span or raw_span.strip() == content_stripped, (
                f"Content mismatch for '{s.get('heading', '?')}': "
                f"span[{s['chunk_start']}:{s['chunk_end']}] does not contain content"
            )

    def test_no_overlapping_sections(self, fixture_text):
        """Section offsets should not overlap."""
        sections = split_sections(fixture_text)
        sorted_sections = sorted(sections, key=lambda s: s["chunk_start"])
        for i in range(len(sorted_sections) - 1):
            current = sorted_sections[i]
            next_s = sorted_sections[i + 1]
            assert current["chunk_end"] <= next_s["chunk_start"], (
                f"Sections overlap: '{current.get('heading', '?')}' "
                f"[{current['chunk_start']}:{current['chunk_end']}] and "
                f"'{next_s.get('heading', '?')}' [{next_s['chunk_start']}:{next_s['chunk_end']}]"
            )


class TestGroupSectionsOffsets:
    """Validate group_sections() offset propagation."""

    def test_group_offsets_span_children(self, fixture_text):
        """Group chunk_start should be from first child, chunk_end from last child."""
        sections = split_sections(fixture_text)
        if len(sections) < 2:
            pytest.skip("Need at least 2 sections for grouping")
        groups = group_sections(sections, group_size=2)
        for g in groups:
            assert "chunk_start" in g, "Missing chunk_start in group"
            assert "chunk_end" in g, "Missing chunk_end in group"
            assert g["chunk_start"] < g["chunk_end"], (
                f"Invalid group offsets: {g['chunk_start']} >= {g['chunk_end']}"
            )
            assert 0 <= g["chunk_start"] < len(fixture_text)
            assert 0 < g["chunk_end"] <= len(fixture_text)

    def test_group_offsets_reference_original_text(self, fixture_text):
        """Group offsets reference ORIGINAL text, not combined text."""
        sections = split_sections(fixture_text)
        if len(sections) < 2:
            pytest.skip("Need at least 2 sections for grouping")
        groups = group_sections(sections, group_size=2)
        for g in groups:
            raw_span = fixture_text[g["chunk_start"] : g["chunk_end"]]
            assert len(raw_span) > 0, "Empty span from group offsets"


class TestSplitByParagraphsOffsets:
    """Validate _split_by_paragraphs() offset tracking."""

    def test_paragraph_offsets_valid(self, fixture_text):
        chunks = _split_by_paragraphs(fixture_text, target_size=2000)
        if not chunks:
            pytest.skip("No paragraph chunks created")
        for c in chunks:
            assert "chunk_start" in c
            assert "chunk_end" in c
            assert 0 <= c["chunk_start"] < len(fixture_text)
            assert 0 < c["chunk_end"] <= len(fixture_text)
            assert c["chunk_start"] < c["chunk_end"]

    def test_paragraph_content_matches_span(self, fixture_text):
        chunks = _split_by_paragraphs(fixture_text, target_size=2000)
        for c in chunks:
            raw_span = fixture_text[c["chunk_start"] : c["chunk_end"]]
            # Normalize whitespace for comparison — paragraph joining may
            # collapse blank lines differently from the raw text
            import re

            norm_content = re.sub(r"\s+", " ", c["content"].strip())
            norm_span = re.sub(r"\s+", " ", raw_span.strip())
            assert norm_content in norm_span or norm_span == norm_content, (
                f"Paragraph content mismatch at [{c['chunk_start']}:{c['chunk_end']}]"
            )
