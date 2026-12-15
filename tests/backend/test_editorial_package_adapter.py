"""Tests for editorial overrides mapped onto a transient native package."""

import uuid
from copy import deepcopy

import pytest

from backend.models.material import MaterialModule
from backend.services.editorial_package_adapter import build_transient_editorial_package
from vopa.v14.generation.assessment_identity import stable_assessment_question_id
from vopa.v14.models.ckb import GlossaryEntry
from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseClosing,
    CourseModule,
    CourseOpening,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
)


def _make_package() -> CoursePackage:
    module = CourseModule(
        id="mod_1",
        sequence_order=0,
        title="Titolo originale",
        estimated_duration_minutes=12,
        objectives=[
            ModuleObjective(
                id="obj_1", statement="Obiettivo originale", bloom_level=BloomLevel.UNDERSTAND
            )
        ],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    id="beat_1",
                    sequence=0,
                    type=BeatType.TEACH,
                    topic="Tema originale",
                    content_points=[ContentPoint(point="Punto originale")],
                ),
                Beat(
                    id="beat_2",
                    sequence=1,
                    type=BeatType.CHECK,
                    topic="Check originale",
                    question="Domanda originale",
                    expected_answer="Risposta originale",
                ),
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            questions=[
                AssessmentQuestion(
                    id="q_1",
                    question_text="Assessment originale",
                    evaluation={"correct_answer_key_points": ["kp"]},
                )
            ],
        ),
        transition_in="Intro originale",
        transition_out="Transizione originale",
    )
    return CoursePackage(
        metadata=RuntimeMetadata(
            title="Corso Adapter", language="it", estimated_duration_minutes=12, total_modules=1
        ),
        course_opening=CourseOpening(
            hook_content="Hook originale",
            course_overview="Overview originale",
        ),
        course_closing=CourseClosing(
            summary_points=["Sintesi originale"],
            next_steps="Passo originale",
            closing_message="Chiusura originale",
        ),
        glossary=[GlossaryEntry(term="HACCP", definition="Definizione originale", entity_id="g1")],
        modules=[module],
    )


def _document_payload() -> dict:
    return {
        "version": 1,
        "blocks": [
            {"id": "h1", "type": "heading", "level": 2, "text": "Apertura del corso"},
            {"id": "p1", "type": "paragraph", "html": "Hook aggiornato", "outer_tag": "p"},
            {"id": "h2", "type": "heading", "level": 2, "text": "Panoramica"},
            {"id": "p2", "type": "paragraph", "html": "Overview aggiornata", "outer_tag": "p"},
            {"id": "h3", "type": "heading", "level": 2, "text": "Introduzione"},
            {"id": "p3", "type": "paragraph", "html": "Intro aggiornata", "outer_tag": "p"},
            {"id": "h4", "type": "heading", "level": 2, "text": "Obiettivi"},
            {
                "id": "p4",
                "type": "paragraph",
                "html": "<li>Obiettivo aggiornato</li>",
                "outer_tag": "ul",
            },
            {"id": "h5", "type": "heading", "level": 2, "text": "Tema aggiornato"},
            {
                "id": "p5",
                "type": "paragraph",
                "html": "<li>Punto 1</li><li>Punto 2</li>",
                "outer_tag": "ul",
            },
            {"id": "h6", "type": "heading", "level": 2, "text": "Check: Verifica aggiornata"},
            {"id": "c1", "type": "callout", "html": "Qual e il rischio principale?"},
            {
                "id": "p6",
                "type": "paragraph",
                "html": "<em>Risposta attesa:</em> Il rischio principale",
                "outer_tag": "p",
            },
            {"id": "h7", "type": "heading", "level": 2, "text": "Verifica"},
            {
                "id": "p7",
                "type": "paragraph",
                "html": "<li>Domanda finale aggiornata</li>",
                "outer_tag": "ol",
            },
            {"id": "h8", "type": "heading", "level": 2, "text": "Transizione"},
            {"id": "p8", "type": "paragraph", "html": "Bridge aggiornato", "outer_tag": "p"},
            {"id": "h9", "type": "heading", "level": 2, "text": "Chiusura del corso"},
            {
                "id": "p9",
                "type": "paragraph",
                "html": "<li>Riepilogo finale</li>",
                "outer_tag": "ul",
            },
            {
                "id": "p10",
                "type": "paragraph",
                "html": "<strong>Prossimi passi:</strong> Azione successiva",
                "outer_tag": "p",
            },
            {"id": "p11", "type": "paragraph", "html": "Messaggio finale", "outer_tag": "p"},
            {"id": "h10", "type": "heading", "level": 2, "text": "Glossario essenziale"},
            {
                "id": "p12",
                "type": "paragraph",
                "html": "<li><strong>HACCP</strong>: Metodo aggiornato</li>",
                "outer_tag": "ul",
            },
        ],
    }


def _without_section(document: dict, heading_text: str) -> dict:
    payload = deepcopy(document)
    blocks = list(payload["blocks"])
    filtered: list[dict] = []
    skip = False
    target = heading_text.strip().lower()
    for block in blocks:
        is_heading = block.get("type") == "heading" and int(block.get("level", 2) or 2) <= 2
        if is_heading:
            current_heading = str(block.get("text") or "").strip().lower()
            if current_heading == target:
                skip = True
                continue
            skip = False
        if not skip:
            filtered.append(block)
    payload["blocks"] = filtered
    return payload


def _single_beat_package() -> CoursePackage:
    package = _make_package()
    module = package.modules[0]
    module.skeleton.beats = [
        Beat(
            id="beat_single",
            sequence=0,
            type=BeatType.TEACH,
            topic="Tema singolo",
            content_points=[ContentPoint(point="Punto singolo originale")],
        )
    ]
    return package


def _two_module_package() -> CoursePackage:
    package = _make_package()
    second_module = deepcopy(package.modules[0])
    second_module.id = "mod_2"
    second_module.sequence_order = 1
    second_module.title = "Titolo secondo modulo"
    second_module.skeleton.beats[0].id = "beat_3"
    second_module.skeleton.beats[1].id = "beat_4"
    second_module.assessment.questions[0].id = "q_2"
    package.modules.append(second_module)
    package.metadata.total_modules = 2
    return package


def _two_teach_package() -> CoursePackage:
    package = _make_package()
    module = package.modules[0]
    module.skeleton.beats = [
        Beat(
            id="beat_a",
            sequence=0,
            type=BeatType.TEACH,
            topic="Tema A",
            content_points=[ContentPoint(point="Punto A originale")],
        ),
        Beat(
            id="beat_b",
            sequence=1,
            type=BeatType.TEACH,
            topic="Tema B",
            content_points=[ContentPoint(point="Punto B originale")],
        ),
    ]
    module.assessment.questions = []
    return package


def _legacy_assessment_package() -> CoursePackage:
    package = _make_package()
    package.modules[0].assessment.questions[0].id = str(uuid.uuid4())
    return package


def _legacy_duplicate_assessment_package() -> CoursePackage:
    package = _make_package()
    module = package.modules[0]
    module.assessment.questions = [
        AssessmentQuestion(
            id=str(uuid.uuid4()),
            question_text="Assessment duplicato",
            objective_id="obj_1",
            bloom_level=BloomLevel.UNDERSTAND,
            evaluation={"correct_answer_key_points": ["kp"]},
        ),
        AssessmentQuestion(
            id=str(uuid.uuid4()),
            question_text="Assessment duplicato",
            objective_id="obj_1",
            bloom_level=BloomLevel.UNDERSTAND,
            evaluation={"correct_answer_key_points": ["kp"]},
        ),
    ]
    return package


def test_build_transient_editorial_package_patches_native_fields() -> None:
    package = _make_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo aggiornato",
        content_json=_document_payload(),
        overlay_ops_json=[{"op": "replace_document", "document_json": _document_payload()}],
        speaker_notes_md="Cue relatore aggiornato",
    )

    result = build_transient_editorial_package(package, [module])
    patched = result.package
    patched_module = patched.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched.course_opening.hook_content == "Hook aggiornato"
    assert patched.course_opening.course_overview == "Overview aggiornata"
    assert patched_module.title == "Titolo aggiornato"
    assert patched_module.transition_in == "Intro aggiornata"
    assert patched_module.objectives[0].statement == "Obiettivo aggiornato"
    assert patched_module.skeleton.beats[0].topic == "Tema aggiornato"
    assert [point.point for point in patched_module.skeleton.beats[0].content_points] == [
        "Punto 1",
        "Punto 2",
    ]
    assert patched_module.skeleton.beats[1].topic == "Verifica aggiornata"
    assert patched_module.skeleton.beats[1].question == "Qual e il rischio principale?"
    assert patched_module.skeleton.beats[1].expected_answer == "Il rischio principale"
    assert patched_module.assessment.questions[0].question_text == "Domanda finale aggiornata"
    assert patched_module.transition_out == "Bridge aggiornato"
    assert patched.course_closing.summary_points == ["Riepilogo finale"]
    assert patched.course_closing.next_steps == "Azione successiva"
    assert patched.course_closing.closing_message == "Messaggio finale"
    assert patched.glossary[0].term == "HACCP"
    assert patched.glossary[0].definition == "Metodo aggiornato"
    assert patched_module.intro_speaker_notes_md == "Cue relatore aggiornato"
    assert patched.generation_metadata.get("editorial_export") is None
    assert set(result.module_mapping["mod_1"].native_patches_applied) >= {
        "title",
        "speaker_notes",
        "intro",
        "objectives",
        "beat_body",
        "assessment_text",
        "course_opening",
        "course_overview",
        "course_closing",
        "glossary",
    }
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []


def test_build_transient_editorial_package_maps_structured_speaker_notes_natively() -> None:
    package = _make_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        speaker_notes_md=(
            "# Introduzione\n"
            "Cue intro\n\n"
            "## Beat: beat_1\n"
            "Cue beat\n\n"
            "## Assessment: q_1\n"
            "Cue assessment"
        ),
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.intro_speaker_notes_md == "Cue intro"
    assert patched_module.skeleton.beats[0].speaker_notes_md == "Cue beat"
    assert patched_module.assessment.questions[0].speaker_notes_md == "Cue assessment"
    assert "speaker_notes" in result.module_mapping["mod_1"].native_patches_applied
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []


def test_build_transient_editorial_package_maps_prefixed_beat_topic_speaker_notes_natively() -> (
    None
):
    package = _two_teach_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        speaker_notes_md="## Beat: Tema B\nCue beat topic",
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.skeleton.beats[0].speaker_notes_md is None
    assert patched_module.skeleton.beats[1].speaker_notes_md == "Cue beat topic"
    assert "speaker_notes" in result.module_mapping["mod_1"].native_patches_applied
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []


def test_build_transient_editorial_package_keeps_fallback_for_ambiguous_prefixed_beat_topic() -> (
    None
):
    package = _two_teach_package()
    module = package.modules[0]
    module.skeleton.beats[0].topic = "Tema duplicato"
    module.skeleton.beats[1].topic = "Tema duplicato"
    speaker_notes_md = "## Beat: Tema duplicato\nCue ambiguo"
    row = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        speaker_notes_md=speaker_notes_md,
    )

    result = build_transient_editorial_package(package, [row])
    patched_module = result.package.modules[0]

    assert patched_module.skeleton.beats[0].speaker_notes_md is None
    assert patched_module.skeleton.beats[1].speaker_notes_md is None
    assert result.render_only_fallbacks["mod_1"].speaker_notes_md == speaker_notes_md
    assert result.render_only_fallbacks["mod_1"].reasons == ["speaker_notes_ambiguous_target"]
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == [
        "speaker_notes_ambiguous_target"
    ]
    assert result.reason_counts == {"speaker_notes_ambiguous_target": 1}
    assert result.modules_by_reason == {"speaker_notes_ambiguous_target": ["mod_1"]}


def test_build_transient_editorial_package_keeps_non_prefixed_semantic_speaker_note_resolution() -> (
    None
):
    package = _make_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        speaker_notes_md="## Tema originale\nCue beat semantico",
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.skeleton.beats[0].speaker_notes_md == "Cue beat semantico"
    assert "speaker_notes" in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_maps_legacy_assessment_stable_id_alias_natively() -> (
    None
):
    package = _legacy_assessment_package()
    question = package.modules[0].assessment.questions[0]
    stable_id = stable_assessment_question_id(package.modules[0].id, question)
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        speaker_notes_md=f"## Assessment: {stable_id}\nCue assessment legacy",
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.assessment.questions[0].id == question.id
    assert patched_module.assessment.questions[0].speaker_notes_md == "Cue assessment legacy"
    assert "speaker_notes" in result.module_mapping["mod_1"].native_patches_applied
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []


def test_build_transient_editorial_package_keeps_missing_target_for_unknown_legacy_assessment_stable_id() -> (
    None
):
    package = _legacy_assessment_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        speaker_notes_md="## Assessment: assess_missing\nCue assessment mancante",
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks["mod_1"].reasons == ["speaker_notes_missing_target"]
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == [
        "speaker_notes_missing_target"
    ]
    assert result.reason_counts == {"speaker_notes_missing_target": 1}
    assert result.modules_by_reason == {"speaker_notes_missing_target": ["mod_1"]}


def test_build_transient_editorial_package_keeps_module_atomic_when_legacy_assessment_alias_is_not_deterministic() -> (
    None
):
    package = _legacy_duplicate_assessment_package()
    stable_id = stable_assessment_question_id(
        package.modules[0].id,
        package.modules[0].assessment.questions[0],
    )
    speaker_notes_md = (
        f"# Introduzione\nCue intro valida\n\n## Assessment: {stable_id}\nCue assessment ambiguo"
    )
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        speaker_notes_md=speaker_notes_md,
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert patched_module.intro_speaker_notes_md is None
    assert all(
        question.speaker_notes_md is None for question in patched_module.assessment.questions
    )
    assert result.render_only_fallbacks["mod_1"].speaker_notes_md == speaker_notes_md
    assert result.render_only_fallbacks["mod_1"].reasons == ["legacy_assessment_ids_unstable"]
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == [
        "legacy_assessment_ids_unstable"
    ]
    assert result.reason_counts == {"legacy_assessment_ids_unstable": 1}
    assert result.modules_by_reason == {"legacy_assessment_ids_unstable": ["mod_1"]}
    assert "speaker_notes" not in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_applies_sparse_beat_patch_and_preserves_unedited_beats() -> (
    None
):
    package = _make_package()
    sparse_document = {
        "version": 1,
        "blocks": [
            {"id": "h1", "type": "heading", "level": 2, "text": "Introduzione"},
            {"id": "p1", "type": "paragraph", "html": "Intro libera", "outer_tag": "p"},
            {"id": "h2", "type": "heading", "level": 2, "text": "Check - Verifica aggiornata"},
            {"id": "c1", "type": "callout", "html": "Nuova domanda"},
            {
                "id": "p2",
                "type": "paragraph",
                "html": "<em>Risposta attesa:</em> Nuova risposta",
                "outer_tag": "p",
            },
        ],
    }
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo divergente",
        content_json=sparse_document,
        overlay_ops_json=[{"op": "replace_document", "document_json": sparse_document}],
        speaker_notes_md="Cue divergente",
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.title == "Titolo divergente"
    assert patched_module.intro_speaker_notes_md == "Cue divergente"
    assert patched_module.transition_in == "Intro libera"
    assert patched_module.skeleton.beats[0].topic == "Tema originale"
    assert patched_module.skeleton.beats[0].content_points[0].point == "Punto originale"
    assert patched_module.skeleton.beats[1].topic == "Verifica aggiornata"
    assert patched_module.skeleton.beats[1].question == "Nuova domanda"
    assert patched_module.skeleton.beats[1].expected_answer == "Nuova risposta"
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []
    assert "beat_body" in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_marks_render_only_when_speaker_notes_target_is_missing() -> (
    None
):
    package = _make_package()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        speaker_notes_md="## Beat: beat_missing\nCue non mappabile",
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert patched_module.intro_speaker_notes_md is None
    assert patched_module.skeleton.beats[0].speaker_notes_md is None
    assert patched_module.assessment.questions[0].speaker_notes_md is None
    assert (
        result.render_only_fallbacks["mod_1"].speaker_notes_md
        == "## Beat: beat_missing\nCue non mappabile"
    )
    assert result.render_only_fallbacks["mod_1"].reasons == ["speaker_notes_missing_target"]
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == [
        "speaker_notes_missing_target"
    ]
    assert result.reason_counts == {"speaker_notes_missing_target": 1}
    assert result.modules_by_reason == {"speaker_notes_missing_target": ["mod_1"]}


def test_build_transient_editorial_package_reports_fallbacks_only_for_affected_modules() -> None:
    package = _two_module_package()
    clean_module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo primo modulo",
    )
    fallback_module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_2",
        order_index=1,
        title="Titolo secondo modulo",
        speaker_notes_md="## Beat: beat_missing\nCue non mappabile",
    )

    result = build_transient_editorial_package(package, [clean_module, fallback_module])

    assert result.reason_counts == {"speaker_notes_missing_target": 1}
    assert result.modules_by_reason == {"speaker_notes_missing_target": ["mod_2"]}
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == []
    assert result.module_mapping["mod_2"].render_only_fallback_reasons == [
        "speaker_notes_missing_target"
    ]


def test_build_transient_editorial_package_preserves_objectives_when_section_is_omitted() -> None:
    package = _make_package()
    document = _without_section(_document_payload(), "Obiettivi")
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.objectives[0].statement == "Obiettivo originale"
    assert "objectives" not in result.module_mapping["mod_1"].native_patches_applied
    assert (
        "missing_objectives_section"
        not in result.module_mapping["mod_1"].render_only_fallback_reasons
    )


def test_build_transient_editorial_package_preserves_assessment_when_section_is_omitted() -> None:
    package = _make_package()
    document = _without_section(_document_payload(), "Verifica")
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])
    patched_module = result.package.modules[0]

    assert result.render_only_fallbacks == {}
    assert patched_module.assessment.questions[0].question_text == "Assessment originale"
    assert "assessment_text" not in result.module_mapping["mod_1"].native_patches_applied
    assert (
        "missing_assessment_section"
        not in result.module_mapping["mod_1"].render_only_fallback_reasons
    )


def test_build_transient_editorial_package_recovers_objectives_wrapper_shape_without_fallback() -> (
    None
):
    package = _make_package()
    document = _document_payload()
    for index, block in enumerate(document["blocks"]):
        if block.get("type") == "heading" and block.get("text") == "Obiettivi":
            document["blocks"][index + 1 : index + 2] = [
                {
                    "id": "wrap_obj",
                    "type": "paragraph",
                    "html": "Obiettivi del modulo",
                    "outer_tag": "p",
                },
                {
                    "id": "obj_list",
                    "type": "paragraph",
                    "html": "<li>Obiettivo aggiornato</li>",
                    "outer_tag": "ul",
                },
            ]
            break

    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks == {}
    assert result.package.modules[0].objectives[0].statement == "Obiettivo aggiornato"
    assert "objectives" in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_recovers_assessment_wrapper_shape_without_fallback() -> (
    None
):
    package = _make_package()
    document = _document_payload()
    for index, block in enumerate(document["blocks"]):
        if block.get("type") == "heading" and block.get("text") == "Verifica":
            document["blocks"][index + 1 : index + 2] = [
                {
                    "id": "wrap_assessment",
                    "type": "paragraph",
                    "html": "Domande finali",
                    "outer_tag": "p",
                },
                {
                    "id": "assessment_list",
                    "type": "paragraph",
                    "html": "<li>Domanda finale aggiornata</li>",
                    "outer_tag": "ol",
                },
            ]
            break

    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks == {}
    assert (
        result.package.modules[0].assessment.questions[0].question_text
        == "Domanda finale aggiornata"
    )
    assert "assessment_text" in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_absorbs_compatible_preamble_blocks() -> None:
    package = _make_package()
    document = _document_payload()
    document["blocks"] = [
        {"id": "pre1", "type": "paragraph", "html": "Premessa editoriale", "outer_tag": "p"},
        {"id": "pre2", "type": "callout", "html": "Nota iniziale"},
        *document["blocks"],
    ]
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks == {}
    assert (
        result.package.course_opening.hook_content
        == "Premessa editoriale\nNota iniziale\nHook aggiornato"
    )
    assert (
        "preamble_blocks_not_supported"
        not in result.module_mapping["mod_1"].render_only_fallback_reasons
    )


def test_build_transient_editorial_package_maps_body_only_document_for_single_beat_module() -> None:
    package = _single_beat_package()
    document = {
        "version": 1,
        "blocks": [
            {"id": "p1", "type": "paragraph", "html": "Corpo editoriale", "outer_tag": "p"},
            {
                "id": "p2",
                "type": "paragraph",
                "html": "<li>Punto A</li><li>Punto B</li>",
                "outer_tag": "ul",
            },
        ],
    }
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])
    patched_beat = result.package.modules[0].skeleton.beats[0]

    assert result.render_only_fallbacks == {}
    assert patched_beat.topic == "Tema singolo"
    assert [point.point for point in patched_beat.content_points] == [
        "Corpo editoriale",
        "Punto A",
        "Punto B",
    ]
    assert "beat_body" in result.module_mapping["mod_1"].native_patches_applied


def test_build_transient_editorial_package_keeps_fallback_for_non_univocal_body_only_document() -> (
    None
):
    package = _make_package()
    document = {
        "version": 1,
        "blocks": [
            {"id": "p1", "type": "paragraph", "html": "Corpo senza sezioni", "outer_tag": "p"},
        ],
    }
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        title="Titolo originale",
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks["mod_1"].reasons == ["document_without_sections"]
    assert result.module_mapping["mod_1"].render_only_fallback_reasons == [
        "document_without_sections"
    ]


def test_build_transient_editorial_package_matches_sparse_teach_section_by_unique_topic() -> None:
    package = _two_teach_package()
    document = {
        "version": 1,
        "blocks": [
            {"id": "h1", "type": "heading", "level": 2, "text": "Tema B"},
            {
                "id": "p1",
                "type": "paragraph",
                "html": "<li>Punto B aggiornato</li>",
                "outer_tag": "ul",
            },
        ],
    }
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])
    patched_beats = result.package.modules[0].skeleton.beats

    assert result.render_only_fallbacks == {}
    assert [point.point for point in patched_beats[0].content_points] == ["Punto A originale"]
    assert [point.point for point in patched_beats[1].content_points] == ["Punto B aggiornato"]


@pytest.mark.parametrize(
    ("case_name", "package_factory", "document", "expected_reason"),
    [
        (
            "ambiguous_sparse_teach",
            _two_teach_package,
            {
                "version": 1,
                "blocks": [
                    {"id": "h1", "type": "heading", "level": 2, "text": "Tema aggiornato"},
                    {
                        "id": "p1",
                        "type": "paragraph",
                        "html": "Contenuto ambiguo",
                        "outer_tag": "p",
                    },
                ],
            },
            "beat_count_mismatch",
        ),
        (
            "missing_practice_target",
            _make_package,
            {
                "version": 1,
                "blocks": [
                    {
                        "id": "h1",
                        "type": "heading",
                        "level": 2,
                        "text": "Esercitazione — Nuova pratica",
                    },
                    {"id": "p1", "type": "paragraph", "html": "Scenario: X", "outer_tag": "p"},
                    {"id": "p2", "type": "paragraph", "html": "Compito: Y", "outer_tag": "p"},
                ],
            },
            "beat_type_mismatch",
        ),
        (
            "real_objectives_cardinality_change",
            _make_package,
            {
                "version": 1,
                "blocks": [
                    {"id": "h1", "type": "heading", "level": 2, "text": "Obiettivi"},
                    {
                        "id": "p1",
                        "type": "paragraph",
                        "html": "<li>Obiettivo 1</li><li>Obiettivo 2</li>",
                        "outer_tag": "ul",
                    },
                ],
            },
            "objectives_count_mismatch",
        ),
        (
            "real_assessment_cardinality_change",
            _make_package,
            {
                "version": 1,
                "blocks": [
                    {"id": "h1", "type": "heading", "level": 2, "text": "Verifica"},
                    {
                        "id": "p1",
                        "type": "paragraph",
                        "html": "<li>Domanda 1</li><li>Domanda 2</li>",
                        "outer_tag": "ol",
                    },
                ],
            },
            "assessment_count_mismatch",
        ),
    ],
)
def test_build_transient_editorial_package_keeps_explicit_fallback_for_real_shape_mismatches(
    case_name: str,
    package_factory,
    document: dict,
    expected_reason: str,
) -> None:
    package = package_factory()
    module = MaterialModule(
        material_id=uuid.uuid4(),
        canonical_module_id="mod_1",
        order_index=0,
        content_json=document,
        overlay_ops_json=[{"op": "replace_document", "document_json": document}],
    )

    result = build_transient_editorial_package(package, [module])

    assert result.render_only_fallbacks["mod_1"].reasons == [expected_reason], case_name
    assert result.reason_counts == {expected_reason: 1}, case_name
    assert result.modules_by_reason == {expected_reason: ["mod_1"]}, case_name
