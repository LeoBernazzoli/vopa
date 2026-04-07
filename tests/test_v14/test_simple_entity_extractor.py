from vopa.v14.ingestion.pipeline import SimpleEntityExtractor


def test_simple_entity_extractor_uses_section_heading():
    extractor = SimpleEntityExtractor()
    entities = extractor.extract_entities(
        text="Questo paragrafo descrive i concetti principali.",
        section="Deep Learning",
        document_id="doc-1",
    )

    names = {e["canonical_name"] for e in entities}
    assert "Deep Learning" in names


def test_simple_entity_extractor_extracts_definitional_sentence():
    extractor = SimpleEntityExtractor()
    entities = extractor.extract_entities(
        text="Machine learning is a subset of artificial intelligence used for predictions.",
        section="Introduzione",
        document_id="doc-1",
    )

    names = {e["canonical_name"].lower() for e in entities}
    assert "machine learning" in names


def test_simple_entity_extractor_deduplicates_heading_and_definition():
    extractor = SimpleEntityExtractor()
    entities = extractor.extract_entities(
        text="Machine Learning is a practical field for classification tasks.",
        section="Machine Learning",
        document_id="doc-1",
    )

    names = [e["canonical_name"].lower() for e in entities]
    assert names.count("machine learning") == 1
