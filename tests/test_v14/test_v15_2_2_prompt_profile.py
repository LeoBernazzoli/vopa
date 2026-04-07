"""Tests for v15.2.2 prompt profile injection (Step00/Step0 -> entity prompt)."""

import sys
from pathlib import Path

# Add extract.py's directory to path
EXTRACT_DIR = Path(__file__).resolve().parent.parent.parent / "scripts" / "experiments" / "vopa15"
sys.path.insert(0, str(EXTRACT_DIR))

from extract import build_entity_user_prompt  # noqa: E402


def test_prompt_variant_a_stays_minimal():
    section = {"heading": "Introduzione", "content": "Testo base."}
    doc = {"domain": "letteratura"}
    prompt = build_entity_user_prompt(section, doc, "a", profile_config={})
    assert "Sezione:" in prompt
    assert "Testo:" in prompt
    assert "<learning_intent>" not in prompt
    assert "<constraints>" not in prompt


def test_prompt_variant_b_injects_profile_and_context():
    section = {
        "heading": "La lingua volgare",
        "content": "Nel Duecento si diffonde il volgare.",
        "chapter_id": 2,
        "section_id": "2.1",
        "level": 2,
    }
    doc = {
        "document_type": "textbook",
        "domain": "letteratura",
        "sub_domain": "letteratura medievale",
        "language": "it",
        "confidence": 0.93,
    }
    profile = {
        "learning_intent": {
            "course_owner": "HR Learning",
            "audience_role": "nuovi assunti",
            "course_objective": "Comprendere la nascita del volgare",
            "operational_context": "scuola",
            "priorities": ["volgare", "stilnovo", "scuola siciliana"],
        },
        "constraints": {
            "strictness": "balanced",
            "include_types": ["concept", "actor", "source"],
            "exclude_types": ["measure"],
            "must_have_topics": ["lingua volgare"],
            "out_of_scope_topics": ["metadati editoriali"],
        },
    }
    prompt = build_entity_user_prompt(section, doc, "b", profile_config=profile)

    assert "<learning_intent>" in prompt
    assert "<course_objective>Comprendere la nascita del volgare</course_objective>" in prompt
    assert "<priorities>volgare, stilnovo, scuola siciliana</priorities>" in prompt
    assert "<constraints>" in prompt
    assert "<include_types>concept, actor, source</include_types>" in prompt
    assert "<exclude_types>measure</exclude_types>" in prompt
    assert "<must_have_topics>lingua volgare</must_have_topics>" in prompt
    assert "<selection_level>section</selection_level>" in prompt
    assert "<chapter_id>2</chapter_id>" in prompt
    assert "<section_id>2.1</section_id>" in prompt
    assert "<heading>La lingua volgare</heading>" in prompt
    assert "SECTION_TEXT:" in prompt
