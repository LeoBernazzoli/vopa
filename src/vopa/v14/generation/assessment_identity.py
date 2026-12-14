"""Stable assessment question identity helpers."""

from __future__ import annotations

import hashlib
import re

from vopa.v14.models.runtime import AssessmentQuestion, CourseModule

_WHITESPACE_RE = re.compile(r"\s+")


def stable_assessment_question_id(
    module_id: str,
    question: AssessmentQuestion,
) -> str:
    """Build a deterministic assessment question id from semantic identity."""

    payload = "|".join(
        [
            str(module_id or "").strip(),
            str(question.objective_id or "").strip(),
            str(
                question.bloom_level.value
                if hasattr(question.bloom_level, "value")
                else question.bloom_level or ""
            ).strip(),
            _normalize_text(question.question_text),
        ]
    )
    digest = hashlib.sha1(payload.encode("utf-8")).hexdigest()[:16]
    return f"assess_{digest}"


def assign_stable_assessment_question_ids(module: CourseModule) -> dict[str, str]:
    """Assign stable ids to assessment questions for canonical generation paths."""

    assessment = module.assessment
    questions = list(assessment.questions or []) if assessment else []
    old_to_new: dict[str, str] = {}
    for question in questions:
        old_id = str(question.id or "")
        new_id = stable_assessment_question_id(module.id, question)
        question.id = new_id
        if old_id:
            old_to_new[old_id] = new_id
    return old_to_new


def _normalize_text(value: str) -> str:
    return _WHITESPACE_RE.sub(" ", str(value or "").strip().lower())
