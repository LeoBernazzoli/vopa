"""Tests for stable assessment question identity."""

from vopa.v14.generation.assessment_identity import assign_stable_assessment_question_ids
from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel
from vopa.v14.models.runtime import (
    AssessmentQuestion,
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
)


def _make_module() -> CourseModule:
    return CourseModule(
        id="mod_assessment",
        title="Modulo test",
        objectives=[
            ModuleObjective(id="obj_1", statement="Obiettivo 1", bloom_level=BloomLevel.UNDERSTAND),
            ModuleObjective(id="obj_2", statement="Obiettivo 2", bloom_level=BloomLevel.APPLY),
        ],
        skeleton=ConversationSkeleton(
            beats=[
                Beat(
                    id="beat_1",
                    sequence=0,
                    type=BeatType.TEACH,
                    topic="Tema",
                    content_points=[ContentPoint(point="Punto")],
                )
            ]
        ),
        assessment=ModuleAssessment(
            type=AssessmentStyle.QUIZ,
            questions=[
                AssessmentQuestion(
                    objective_id="obj_1",
                    bloom_level=BloomLevel.UNDERSTAND,
                    question_text="Qual è il primo controllo?",
                ),
                AssessmentQuestion(
                    objective_id="obj_2",
                    bloom_level=BloomLevel.APPLY,
                    question_text="Come applichi la checklist?",
                ),
            ],
        ),
    )


def test_assign_stable_assessment_question_ids_is_order_independent() -> None:
    module = _make_module()

    assign_stable_assessment_question_ids(module)
    first_mapping = {
        question.question_text: question.id
        for question in module.assessment.questions
    }

    module.assessment.questions = list(reversed(module.assessment.questions))
    assign_stable_assessment_question_ids(module)
    second_mapping = {
        question.question_text: question.id
        for question in module.assessment.questions
    }

    assert second_mapping == first_mapping


def test_course_package_roundtrip_preserves_existing_assessment_ids() -> None:
    raw = {
        "id": "pkg_legacy",
        "metadata": {
            "title": "Corso legacy",
            "language": "it",
            "estimated_duration_minutes": 10,
            "total_modules": 1,
            "difficulty": "base",
        },
        "modules": [
            {
                "id": "mod_legacy",
                "sequence_order": 0,
                "title": "Modulo legacy",
                "estimated_duration_minutes": 10,
                "skeleton": {
                    "beats": [
                        {
                            "id": "beat_legacy",
                            "sequence": 0,
                            "type": "teach",
                            "topic": "Tema legacy",
                            "content_points": [{"point": "Punto legacy"}],
                            "speaker_notes_md": "Cue beat",
                        }
                    ]
                },
                "assessment": {
                    "type": "quiz",
                    "passing_score": 0.7,
                    "questions": [
                        {
                            "id": "legacy-question-id",
                            "objective_id": "obj_legacy",
                            "question_text": "Domanda legacy",
                            "evaluation": {},
                            "speaker_notes_md": "Cue question",
                        }
                    ],
                },
                "intro_speaker_notes_md": "Cue intro",
            }
        ],
    }

    package = CoursePackage.from_dict(raw)
    serialized = package.to_dict()

    assert package.modules[0].intro_speaker_notes_md == "Cue intro"
    assert package.modules[0].skeleton.beats[0].speaker_notes_md == "Cue beat"
    assert package.modules[0].assessment.questions[0].id == "legacy-question-id"
    assert package.modules[0].assessment.questions[0].speaker_notes_md == "Cue question"
    assert serialized["modules"][0]["assessment"]["questions"][0]["id"] == "legacy-question-id"
