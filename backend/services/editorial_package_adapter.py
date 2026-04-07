"""Map editor-side module overrides onto a transient native CoursePackage."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass, field
from html import unescape
import re
from typing import Any

from backend.models.material import MaterialModule
from backend.services.document_converter import html_to_document_json
from backend.services.editor_projection_merge import overlay_ops_require_projection_render
from vopa.v14.generation.assessment_identity import stable_assessment_question_id
from vopa.v14.models.ckb import GlossaryEntry
from vopa.v14.models.enums import BeatType
from vopa.v14.models.runtime import Beat, ContentPoint, CoursePackage


_HEADING_NORMALIZER = re.compile(r"\s+")
_MARKDOWN_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*(.+?)\s*$")
_BEAT_HEADING_PREFIX_RE = re.compile(
    r"^(introduzione|esempio|check|esercitazione|riepilogo|collegamento)\s*[:\-–—]\s*(.*?)\s*$",
    re.IGNORECASE,
)
_UUID_RE = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$",
    re.IGNORECASE,
)


@dataclass
class ModuleEditorialFallback:
    document_json: dict[str, Any] | None = None
    speaker_notes_md: str | None = None
    notes_md: str | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass
class ModuleEditorialMapping:
    native_patches_applied: list[str] = field(default_factory=list)
    render_only_fallback_reasons: list[str] = field(default_factory=list)


@dataclass
class TransientEditorialPackage:
    package: CoursePackage
    render_only_fallbacks: dict[str, ModuleEditorialFallback] = field(default_factory=dict)
    module_mapping: dict[str, ModuleEditorialMapping] = field(default_factory=dict)
    reason_counts: dict[str, int] = field(default_factory=dict)
    modules_by_reason: dict[str, list[str]] = field(default_factory=dict)


@dataclass
class _DocumentSection:
    heading: str
    blocks: list[dict[str, Any]]


@dataclass
class _DocumentStructure:
    sections: list[_DocumentSection] = field(default_factory=list)
    body_only_blocks: list[dict[str, Any]] | None = None
    reasons: list[str] = field(default_factory=list)


@dataclass
class _ParsedBeatSection:
    beat_type: BeatType
    topic: str
    blocks: list[dict[str, Any]]


@dataclass
class _SpeakerNotesSection:
    heading: str | None
    body: str


@dataclass
class _SpeakerNotesAssignment:
    target_kind: str
    target_id: str
    body: str


def build_transient_editorial_package(
    package: CoursePackage,
    modules: list[MaterialModule],
) -> TransientEditorialPackage:
    """Apply editor projection deltas onto a transient package for export/preview."""
    patched_package = deepcopy(package)
    by_canonical = {
        module.canonical_module_id: module
        for module in modules
        if module.canonical_module_id
    }
    by_order = {module.order_index: module for module in modules}
    render_only_fallbacks: dict[str, ModuleEditorialFallback] = {}
    module_mapping: dict[str, ModuleEditorialMapping] = {}

    for index, package_module in enumerate(patched_package.modules):
        module_row = (
            by_canonical.get(package_module.id)
            or by_order.get(package_module.sequence_order)
            or by_order.get(index)
        )
        if module_row is None:
            continue

        mapping = ModuleEditorialMapping()
        module_mapping[package_module.id] = mapping

        row_title = (module_row.title or "").strip()
        if row_title and row_title != (package_module.title or "").strip():
            package_module.title = row_title
            mapping.native_patches_applied.append("title")

        speaker_notes = ((module_row.speaker_notes_md or module_row.notes_md) or "").strip()
        if speaker_notes:
            speaker_note_reasons = _apply_module_speaker_notes_to_package(
                package_module,
                speaker_notes_md=speaker_notes,
                mapping=mapping,
            )
            if speaker_note_reasons:
                _register_render_only_fallback(
                    render_only_fallbacks,
                    module_id=package_module.id,
                    speaker_notes_md=speaker_notes or None,
                    notes_md=(module_row.notes_md or "").strip() or None,
                    reasons=speaker_note_reasons,
                )
                for reason in speaker_note_reasons:
                    _append_unique(mapping.render_only_fallback_reasons, reason)

        if not overlay_ops_require_projection_render(module_row.overlay_ops_json):
            continue

        document = _resolve_module_document(module_row)
        if document is None:
            _register_render_only_fallback(
                render_only_fallbacks,
                module_id=package_module.id,
                speaker_notes_md=speaker_notes or None,
                notes_md=(module_row.notes_md or "").strip() or None,
                reasons=["missing_document_projection"],
            )
            _append_unique(mapping.render_only_fallback_reasons, "missing_document_projection")
            continue

        reasons = _apply_projection_document_to_package(
            patched_package,
            package_module_index=index,
            document=document,
            mapping=mapping,
        )
        if reasons:
            _register_render_only_fallback(
                render_only_fallbacks,
                module_id=package_module.id,
                document_json=document,
                speaker_notes_md=speaker_notes or None,
                notes_md=(module_row.notes_md or "").strip() or None,
                reasons=reasons,
            )
            for reason in reasons:
                _append_unique(mapping.render_only_fallback_reasons, reason)

    return TransientEditorialPackage(
        package=patched_package,
        render_only_fallbacks=render_only_fallbacks,
        module_mapping=module_mapping,
        reason_counts=_build_reason_counts(module_mapping),
        modules_by_reason=_build_modules_by_reason(module_mapping),
    )


def _apply_projection_document_to_package(
    package: CoursePackage,
    *,
    package_module_index: int,
    document: dict[str, Any],
    mapping: ModuleEditorialMapping,
) -> list[str]:
    module = package.modules[package_module_index]
    document_structure = _split_document_sections(document, module=module)
    if document_structure.reasons:
        return document_structure.reasons
    if document_structure.body_only_blocks is not None:
        body_only_reason = _apply_body_only_document_to_module(
            module,
            blocks=document_structure.body_only_blocks,
            mapping=mapping,
        )
        return [body_only_reason] if body_only_reason else []

    sections = document_structure.sections
    is_first = package_module_index == 0
    is_last = package_module_index == len(package.modules) - 1

    expected_beats = list(module.skeleton.beats or [])
    parsed_beat_sections: list[_ParsedBeatSection] = []
    opening_seen = False
    overview_seen = False
    intro_seen = False
    objectives_seen = False
    assessment_seen = False
    transition_seen = False
    closing_seen = False
    glossary_seen = False

    for section in sections:
        section_type = _classify_section(section.heading)

        if section_type == "course_opening":
            if not is_first:
                return ["course_opening_not_allowed_here"]
            package.course_opening.hook_content = _section_text(section.blocks)
            opening_seen = True
            _append_unique(mapping.native_patches_applied, "course_opening")
            continue

        if section_type == "course_overview":
            if not is_first:
                return ["course_overview_not_allowed_here"]
            package.course_opening.course_overview = _section_text(section.blocks)
            overview_seen = True
            _append_unique(mapping.native_patches_applied, "course_overview")
            continue

        if section_type == "module_intro":
            module.transition_in = _section_text(section.blocks) or None
            intro_seen = True
            _append_unique(mapping.native_patches_applied, "intro")
            continue

        if section_type == "objectives":
            parsed_objectives = _parse_objectives(section.blocks)
            if len(parsed_objectives) != len(module.objectives):
                return ["objectives_count_mismatch"]
            for idx, objective_text in enumerate(parsed_objectives):
                module.objectives[idx].statement = objective_text
            objectives_seen = True
            _append_unique(mapping.native_patches_applied, "objectives")
            continue

        if section_type == "assessment":
            parsed_questions = _parse_assessment_questions(section.blocks)
            existing_questions = list(module.assessment.questions or [])
            if len(parsed_questions) != len(existing_questions):
                return ["assessment_count_mismatch"]
            for idx, question_text in enumerate(parsed_questions):
                existing_questions[idx].question_text = question_text
            module.assessment.questions = existing_questions or None
            assessment_seen = True
            _append_unique(mapping.native_patches_applied, "assessment_text")
            continue

        if section_type == "module_transition":
            module.transition_out = _section_text(section.blocks) or None
            transition_seen = True
            _append_unique(mapping.native_patches_applied, "transition")
            continue

        if section_type == "course_closing":
            if not is_last:
                return ["course_closing_not_allowed_here"]
            summary_points, next_steps, closing_message = _parse_course_closing(section.blocks)
            package.course_closing.summary_points = summary_points
            package.course_closing.next_steps = next_steps
            package.course_closing.closing_message = closing_message
            closing_seen = True
            _append_unique(mapping.native_patches_applied, "course_closing")
            continue

        if section_type == "glossary":
            if not is_last:
                return ["glossary_not_allowed_here"]
            glossary, glossary_reason = _parse_glossary_entries(package.glossary, section.blocks)
            if glossary_reason is not None:
                return [glossary_reason]
            package.glossary = glossary
            glossary_seen = True
            _append_unique(mapping.native_patches_applied, "glossary")
            continue

        beat_section, beat_reason = _parse_beat_section(section)
        if beat_section is None:
            return [beat_reason or "unsupported_section"]
        parsed_beat_sections.append(beat_section)

    if is_first and not opening_seen and package.course_opening.hook_content:
        package.course_opening.hook_content = ""
        _append_unique(mapping.native_patches_applied, "course_opening")
    if is_first and not overview_seen and package.course_opening.course_overview:
        package.course_opening.course_overview = ""
        _append_unique(mapping.native_patches_applied, "course_overview")
    if not intro_seen and module.transition_in:
        module.transition_in = None
        _append_unique(mapping.native_patches_applied, "intro")
    if not transition_seen and module.transition_out:
        module.transition_out = None
        _append_unique(mapping.native_patches_applied, "transition")
    if is_last and not closing_seen and any(
        [
            package.course_closing.summary_points,
            package.course_closing.next_steps,
            package.course_closing.closing_message,
        ]
    ):
        package.course_closing.summary_points = []
        package.course_closing.next_steps = None
        package.course_closing.closing_message = ""
        _append_unique(mapping.native_patches_applied, "course_closing")
    if is_last and not glossary_seen and package.glossary:
        package.glossary = []
        _append_unique(mapping.native_patches_applied, "glossary")

    patched_beats, beat_reason = _apply_sparse_beat_section_patches(
        expected_beats,
        parsed_beat_sections,
    )
    if beat_reason is not None:
        return [beat_reason]
    if patched_beats is not None:
        module.skeleton.beats = patched_beats
        if parsed_beat_sections:
            _append_unique(mapping.native_patches_applied, "beat_body")

    return []


def _patch_beat_from_section(original: Beat, section: _ParsedBeatSection) -> Beat:
    beat = deepcopy(original)
    beat.topic = section.topic

    if section.beat_type in {
        BeatType.HOOK,
        BeatType.TEACH,
        BeatType.EXAMPLE,
        BeatType.RECAP,
        BeatType.BRIDGE,
    }:
        points = _section_points(section.blocks)
        preserved = list(original.content_points or [])
        beat.content_points = [
            ContentPoint(
                point=point,
                source_chunk_id=(
                    preserved[idx].source_chunk_id
                    if idx < len(preserved)
                    else ""
                ),
                entity_ids=(
                    list(preserved[idx].entity_ids or [])
                    if idx < len(preserved)
                    else []
                ),
            )
            for idx, point in enumerate(points)
        ]
        return beat

    if section.beat_type == BeatType.CHECK:
        question, expected = _parse_check_payload(section.blocks)
        beat.question = question
        beat.expected_answer = expected
        return beat

    if section.beat_type == BeatType.PRACTICE:
        scenario, task, success_criteria = _parse_practice_payload(section.blocks)
        beat.scenario = scenario
        beat.task = task
        beat.success_criteria = success_criteria
        return beat

    return beat


def _apply_module_speaker_notes_to_package(
    module,
    *,
    speaker_notes_md: str,
    mapping: ModuleEditorialMapping,
) -> list[str]:
    assignments, reasons = _resolve_speaker_notes_assignments(module, speaker_notes_md)
    if reasons:
        return reasons

    module.intro_speaker_notes_md = None
    for beat in (module.skeleton.beats if module.skeleton else []):
        beat.speaker_notes_md = None
    for question in (
        module.assessment.questions
        if module.assessment and module.assessment.questions
        else []
    ):
        question.speaker_notes_md = None

    if not assignments:
        return []

    beat_by_id = {
        str(beat.id): beat
        for beat in (module.skeleton.beats if module.skeleton else [])
    }
    question_by_id = {
        str(question.id): question
        for question in (
            module.assessment.questions
            if module.assessment and module.assessment.questions
            else []
        )
    }

    for assignment in assignments:
        if assignment.target_kind == "intro":
            module.intro_speaker_notes_md = _merge_markdown_sections(
                module.intro_speaker_notes_md,
                assignment.body,
            )
            continue
        if assignment.target_kind == "beat":
            beat = beat_by_id.get(assignment.target_id)
            if beat is not None:
                beat.speaker_notes_md = _merge_markdown_sections(
                    beat.speaker_notes_md,
                    assignment.body,
                )
            continue
        question = question_by_id.get(assignment.target_id)
        if question is not None:
            question.speaker_notes_md = _merge_markdown_sections(
                question.speaker_notes_md,
                assignment.body,
            )

    _append_unique(mapping.native_patches_applied, "speaker_notes")
    return []


def _resolve_speaker_notes_assignments(
    module,
    speaker_notes_md: str,
) -> tuple[list[_SpeakerNotesAssignment], list[str]]:
    sections, parse_reasons = _split_speaker_notes_sections(speaker_notes_md)
    if parse_reasons:
        return [], parse_reasons
    if not sections:
        return [], []

    if len(sections) == 1 and sections[0].heading is None:
        body = sections[0].body.strip()
        if not body:
            return [], []
        return [_SpeakerNotesAssignment("intro", "__module_intro__", body)], []

    assignments: list[_SpeakerNotesAssignment] = []
    reasons: list[str] = []
    for section in sections:
        assignment, reason = _resolve_speaker_notes_section_target(module, section)
        if reason:
            _append_unique(reasons, reason)
            continue
        if assignment is not None:
            assignments.append(assignment)
    if reasons:
        return [], reasons
    return assignments, []


def _resolve_speaker_notes_section_target(
    module,
    section: _SpeakerNotesSection,
) -> tuple[_SpeakerNotesAssignment | None, str | None]:
    heading = (section.heading or "").strip()
    body = section.body.strip()
    if not heading or not body:
        return None, "speaker_notes_unmapped"

    normalized = _normalize_heading(heading)
    if normalized == "introduzione":
        return _SpeakerNotesAssignment("intro", "__module_intro__", body), None

    if normalized.startswith("beat:"):
        token = heading.split(":", 1)[1].strip()
        if not token:
            return None, "speaker_notes_missing_target"
        return _resolve_prefixed_beat_speaker_notes_target(module, token, body)

    if normalized.startswith("assessment:"):
        token = heading.split(":", 1)[1].strip()
        if not token:
            return None, "speaker_notes_missing_target"
        return _resolve_prefixed_assessment_speaker_notes_target(module, token, body)

    candidate_beats = [
        beat for beat in (module.skeleton.beats if module.skeleton else [])
        if _normalize_heading(beat.topic or "") == normalized
    ]
    candidate_questions = [
        question for question in (module.assessment.questions if module.assessment and module.assessment.questions else [])
        if _normalize_heading(question.question_text or "") == normalized
    ]
    total_matches = len(candidate_beats) + len(candidate_questions)
    if total_matches == 1:
        if candidate_beats:
            return _SpeakerNotesAssignment("beat", str(candidate_beats[0].id), body), None
        return _SpeakerNotesAssignment("assessment", str(candidate_questions[0].id), body), None
    if total_matches > 1:
        return None, "speaker_notes_ambiguous_target"
    return None, "speaker_notes_unmapped"


def _resolve_prefixed_beat_speaker_notes_target(
    module,
    token: str,
    body: str,
) -> tuple[_SpeakerNotesAssignment | None, str | None]:
    beats = list(module.skeleton.beats or []) if module.skeleton else []
    exact_matches = [beat for beat in beats if str(beat.id) == token]
    if len(exact_matches) == 1:
        return _SpeakerNotesAssignment("beat", str(exact_matches[0].id), body), None
    if len(exact_matches) > 1:
        return None, "speaker_notes_ambiguous_target"

    normalized_token = _normalize_heading(token)
    topic_matches = [
        beat
        for beat in beats
        if _normalize_heading(beat.topic or "") == normalized_token
    ]
    if len(topic_matches) == 1:
        return _SpeakerNotesAssignment("beat", str(topic_matches[0].id), body), None
    if len(topic_matches) > 1:
        return None, "speaker_notes_ambiguous_target"
    return None, "speaker_notes_missing_target"


def _resolve_prefixed_assessment_speaker_notes_target(
    module,
    token: str,
    body: str,
) -> tuple[_SpeakerNotesAssignment | None, str | None]:
    questions = list(module.assessment.questions or []) if module.assessment else []
    exact_matches = [question for question in questions if str(question.id) == token]
    if len(exact_matches) == 1:
        return _SpeakerNotesAssignment("assessment", str(exact_matches[0].id), body), None
    if len(exact_matches) > 1:
        return None, "speaker_notes_ambiguous_target"
    if not _has_legacy_assessment_ids(module):
        return None, "speaker_notes_missing_target"

    matched_question_id, alias_reason = _resolve_legacy_assessment_question_id_alias(module, token)
    if matched_question_id:
        return _SpeakerNotesAssignment("assessment", matched_question_id, body), None
    if alias_reason:
        return None, alias_reason
    return None, "speaker_notes_missing_target"


def _resolve_legacy_assessment_question_id_alias(
    module,
    token: str,
) -> tuple[str | None, str | None]:
    questions = list(module.assessment.questions or []) if module.assessment else []
    if not questions:
        return None, None

    alias_map: dict[str, list[str]] = {}
    try:
        for question in questions:
            alias = stable_assessment_question_id(module.id, question)
            alias_map.setdefault(alias, []).append(str(question.id))
    except Exception:
        return None, "legacy_assessment_ids_unstable"

    matches = alias_map.get(token)
    if not matches:
        return None, None
    if len(matches) != 1:
        return None, "legacy_assessment_ids_unstable"
    return matches[0], None


def _split_speaker_notes_sections(
    speaker_notes_md: str,
) -> tuple[list[_SpeakerNotesSection], list[str]]:
    text = str(speaker_notes_md or "").strip()
    if not text:
        return [], []

    sections: list[_SpeakerNotesSection] = []
    current_heading: str | None = None
    current_lines: list[str] = []
    saw_heading = False

    for raw_line in text.splitlines():
        match = _MARKDOWN_HEADING_RE.match(raw_line)
        if match:
            saw_heading = True
            if current_heading is None and current_lines:
                return [], ["speaker_notes_unmapped"]
            if current_heading is not None:
                body = "\n".join(current_lines).strip()
                if not body:
                    return [], ["speaker_notes_missing_target"]
                sections.append(_SpeakerNotesSection(heading=current_heading, body=body))
            current_heading = match.group(1).strip()
            current_lines = []
            continue
        current_lines.append(raw_line)

    if not saw_heading:
        return [_SpeakerNotesSection(heading=None, body=text)], []
    if current_heading is None:
        return [], ["speaker_notes_unmapped"]

    body = "\n".join(current_lines).strip()
    if not body:
        return [], ["speaker_notes_missing_target"]
    sections.append(_SpeakerNotesSection(heading=current_heading, body=body))
    return sections, []


def _merge_markdown_sections(existing: str | None, new_text: str) -> str:
    existing_text = (existing or "").strip()
    incoming = (new_text or "").strip()
    if not existing_text:
        return incoming
    if not incoming:
        return existing_text
    return f"{existing_text}\n\n{incoming}"


def _has_legacy_assessment_ids(module) -> bool:
    questions = list(module.assessment.questions or []) if module.assessment else []
    if not questions:
        return False
    return all(_UUID_RE.match(str(question.id or "")) for question in questions)


def _register_render_only_fallback(
    fallbacks: dict[str, ModuleEditorialFallback],
    *,
    module_id: str,
    document_json: dict[str, Any] | None = None,
    speaker_notes_md: str | None = None,
    notes_md: str | None = None,
    reasons: list[str] | None = None,
) -> None:
    fallback = fallbacks.get(module_id) or ModuleEditorialFallback()
    if document_json is not None:
        fallback.document_json = document_json
    if speaker_notes_md is not None:
        fallback.speaker_notes_md = speaker_notes_md
    if notes_md is not None:
        fallback.notes_md = notes_md
    for reason in reasons or []:
        _append_unique(fallback.reasons, reason)
    fallbacks[module_id] = fallback


def _resolve_module_document(module: MaterialModule) -> dict[str, Any] | None:
    if module.content_json:
        return module.content_json
    if module.base_content_json:
        return module.base_content_json
    if module.content_html:
        return html_to_document_json(module.content_html)
    return None


def _split_document_sections(
    document: dict[str, Any],
    *,
    module=None,
) -> _DocumentStructure:
    blocks = [dict(block) for block in list((document or {}).get("blocks") or [])]
    if not blocks:
        return _DocumentStructure()

    heading_positions = [
        idx
        for idx, block in enumerate(blocks)
        if _is_document_section_heading(block)
    ]

    if not heading_positions:
        if module is not None and _can_apply_body_only_patch(module):
            return _DocumentStructure(body_only_blocks=blocks)
        return _DocumentStructure(reasons=["document_without_sections"])

    preamble_blocks = blocks[: heading_positions[0]]
    if preamble_blocks:
        if not _supports_passive_preamble(preamble_blocks):
            return _DocumentStructure(reasons=["preamble_blocks_not_supported"])
        blocks = blocks[heading_positions[0] :]

    current_heading: str | None = None
    current_blocks: list[dict[str, Any]] = []
    sections: list[_DocumentSection] = []

    for block in blocks:
        if _is_document_section_heading(block):
            if current_heading is not None:
                sections.append(_DocumentSection(heading=current_heading, blocks=current_blocks))
            current_heading = _clean_text(str(block.get("text") or ""))
            current_blocks = []
            continue

        current_blocks.append(dict(block))

    if current_heading is None:
        if current_blocks and module is not None and _can_apply_body_only_patch(module):
            return _DocumentStructure(body_only_blocks=current_blocks)
        if current_blocks:
            return _DocumentStructure(reasons=["document_without_sections"])
        return _DocumentStructure()

    if preamble_blocks:
        current_first_blocks = list(preamble_blocks)
        if sections:
            sections[0].blocks = current_first_blocks + sections[0].blocks
        else:
            current_blocks = current_first_blocks + current_blocks
    sections.append(_DocumentSection(heading=current_heading, blocks=current_blocks))
    return _DocumentStructure(sections=sections)


def _is_document_section_heading(block: dict[str, Any]) -> bool:
    return str(block.get("type") or "").strip() == "heading" and int(block.get("level", 2) or 2) <= 2


def _supports_passive_preamble(blocks: list[dict[str, Any]]) -> bool:
    if not blocks:
        return False
    compatible_types = {"paragraph", "callout", "figure"}
    return all(str(block.get("type") or "").strip() in compatible_types for block in blocks)


def _can_apply_body_only_patch(module) -> bool:
    beats = list(module.skeleton.beats or []) if module.skeleton else []
    if len(beats) != 1:
        return False
    return _normalize_beat_type(beats[0].type) in {
        BeatType.HOOK,
        BeatType.TEACH,
        BeatType.EXAMPLE,
        BeatType.RECAP,
        BeatType.BRIDGE,
    }


def _apply_body_only_document_to_module(
    module,
    *,
    blocks: list[dict[str, Any]],
    mapping: ModuleEditorialMapping,
) -> str | None:
    if not _can_apply_body_only_patch(module):
        return "document_without_sections"
    beats = list(module.skeleton.beats or []) if module.skeleton else []
    if len(beats) != 1:
        return "document_without_sections"

    original = beats[0]
    body_only_section = _ParsedBeatSection(
        beat_type=_normalize_beat_type(original.type),
        topic=(original.topic or ""),
        blocks=[dict(block) for block in blocks],
    )
    module.skeleton.beats = [_patch_beat_from_section(original, body_only_section)]
    _append_unique(mapping.native_patches_applied, "beat_body")
    return None


def _apply_sparse_beat_section_patches(
    expected_beats: list[Beat],
    parsed_sections: list[_ParsedBeatSection],
) -> tuple[list[Beat] | None, str | None]:
    if not expected_beats:
        if parsed_sections:
            return None, "beat_count_mismatch"
        return [], None

    patched_beats = [deepcopy(beat) for beat in expected_beats]
    if not parsed_sections:
        return patched_beats, None

    search_start = 0
    for section in parsed_sections:
        match_index, reason = _match_sparse_beat_section(
            expected_beats,
            section,
            start_index=search_start,
        )
        if match_index is None:
            return None, reason or "beat_count_mismatch"
        patched_beats[match_index] = _patch_beat_from_section(
            expected_beats[match_index],
            section,
        )
        search_start = match_index + 1

    return patched_beats, None


def _match_sparse_beat_section(
    expected_beats: list[Beat],
    section: _ParsedBeatSection,
    *,
    start_index: int,
) -> tuple[int | None, str | None]:
    remaining_indices = [
        idx
        for idx in range(start_index, len(expected_beats))
        if _normalize_beat_type(expected_beats[idx].type) == section.beat_type
    ]
    if not remaining_indices:
        return None, "beat_type_mismatch"

    target_topic = _normalize_heading(section.topic or "")
    if target_topic:
        exact_topic_matches = [
            idx
            for idx in remaining_indices
            if _normalize_heading(expected_beats[idx].topic or "") == target_topic
        ]
        if len(exact_topic_matches) == 1:
            return exact_topic_matches[0], None
        if len(exact_topic_matches) > 1:
            return None, "beat_count_mismatch"

    if len(remaining_indices) == 1:
        return remaining_indices[0], None
    return None, "beat_count_mismatch"


def _build_reason_counts(
    module_mapping: dict[str, ModuleEditorialMapping],
) -> dict[str, int]:
    reason_counts: dict[str, int] = {}
    for mapping in module_mapping.values():
        for reason in mapping.render_only_fallback_reasons:
            reason_counts[reason] = reason_counts.get(reason, 0) + 1
    return dict(sorted(reason_counts.items()))


def _build_modules_by_reason(
    module_mapping: dict[str, ModuleEditorialMapping],
) -> dict[str, list[str]]:
    modules_by_reason: dict[str, list[str]] = {}
    for module_id, mapping in module_mapping.items():
        for reason in mapping.render_only_fallback_reasons:
            modules_by_reason.setdefault(reason, []).append(module_id)
    return dict(sorted(modules_by_reason.items()))


def _classify_section(heading: str) -> str:
    normalized = _normalize_heading(heading)
    if normalized == "apertura del corso":
        return "course_opening"
    if normalized == "panoramica":
        return "course_overview"
    if normalized == "introduzione":
        return "module_intro"
    if normalized == "obiettivi":
        return "objectives"
    if normalized == "verifica":
        return "assessment"
    if normalized == "transizione":
        return "module_transition"
    if normalized == "chiusura del corso":
        return "course_closing"
    if normalized == "glossario essenziale":
        return "glossary"
    return "beat"


def _parse_beat_section(section: _DocumentSection) -> tuple[_ParsedBeatSection | None, str | None]:
    heading = _clean_text(section.heading)
    normalized = _normalize_heading(heading)
    typed_match = _parse_typed_beat_heading(heading)
    if typed_match is not None:
        beat_type, topic = typed_match
        return _ParsedBeatSection(
            beat_type=beat_type,
            topic=topic,
            blocks=section.blocks,
        ), None
    if normalized in {
        "apertura del corso",
        "panoramica",
        "introduzione",
        "obiettivi",
        "verifica",
        "transizione",
        "chiusura del corso",
        "glossario essenziale",
    }:
        return None, "reserved_section_name_conflict"
    return _ParsedBeatSection(
        beat_type=BeatType.TEACH,
        topic=heading,
        blocks=section.blocks,
    ), None


def _parse_objectives(blocks: list[dict[str, Any]]) -> list[str]:
    list_points = _section_list_points(blocks)
    if list_points:
        return list_points
    objectives = [item for item in _section_points(blocks) if item]
    return objectives


def _parse_assessment_questions(blocks: list[dict[str, Any]]) -> list[str]:
    items = _section_list_points(blocks) or _section_points(blocks)
    questions: list[str] = []
    for item in items:
        match = re.match(r"^\d+\.\s*(.+)$", item)
        questions.append((match.group(1) if match else item).strip())
    return [question for question in questions if question]


def _parse_check_payload(blocks: list[dict[str, Any]]) -> tuple[str | None, str | None]:
    question: str | None = None
    expected: str | None = None

    for block in blocks:
        block_type = str(block.get("type") or "").strip()
        if block_type == "callout":
            text = _clean_text(str(block.get("html") or ""))
            if text:
                question = text
            continue

        for line in _block_lines(block):
            if line.lower().startswith("risposta attesa:"):
                expected = line.split(":", 1)[1].strip()
            elif question is None:
                question = line

    return question, expected


def _parse_practice_payload(
    blocks: list[dict[str, Any]],
) -> tuple[str | None, str | None, str | None]:
    scenario: str | None = None
    task: str | None = None
    success_criteria: str | None = None

    for block in blocks:
        for line in _block_lines(block):
            lower = line.lower()
            if lower.startswith("scenario:"):
                scenario = line.split(":", 1)[1].strip()
                continue
            if lower.startswith("compito:"):
                task = line.split(":", 1)[1].strip()
                continue
            if lower.startswith("criteri di successo:"):
                success_criteria = line.split(":", 1)[1].strip()
                continue

    return scenario, task, success_criteria


def _parse_course_closing(
    blocks: list[dict[str, Any]],
) -> tuple[list[str], str | None, str]:
    summary_points: list[str] = []
    next_steps: str | None = None
    closing_message_lines: list[str] = []

    for block in blocks:
        if str(block.get("type") or "").strip() != "paragraph":
            continue
        outer_tag = str(block.get("outer_tag") or "p").lower()
        if outer_tag in {"ul", "ol"}:
            summary_points.extend(_block_points(block))
            continue
        for line in _block_lines(block):
            if line.lower().startswith("prossimi passi:"):
                next_steps = line.split(":", 1)[1].strip() or None
                continue
            closing_message_lines.append(line)

    closing_message = "\n".join(line for line in closing_message_lines if line).strip()
    return summary_points, next_steps, closing_message


def _parse_glossary_entries(
    existing_glossary: list[GlossaryEntry],
    blocks: list[dict[str, Any]],
) -> tuple[list[GlossaryEntry], str | None]:
    entries: list[GlossaryEntry] = []
    existing_by_term = {
        (entry.term or "").strip().lower(): entry
        for entry in (existing_glossary or [])
        if (entry.term or "").strip()
    }

    for index, item in enumerate(_section_points(blocks)):
        match = re.match(r"^\*{0,2}([^:*]+?)\*{0,2}:\s*(.+)$", item)
        if match is None:
            return [], "glossary_item_parse_failed"
        term = match.group(1).strip()
        definition = match.group(2).strip()
        preserved = existing_by_term.get(term.lower())
        if preserved is None and index < len(existing_glossary):
            preserved = existing_glossary[index]
        entries.append(
            GlossaryEntry(
                term=term,
                definition=definition,
                entity_id=(preserved.entity_id if preserved is not None else ""),
                related_terms=(
                    list(preserved.related_terms or [])
                    if preserved is not None
                    else []
                ),
                usage_example=(preserved.usage_example if preserved is not None else None),
            )
        )

    return entries, None


def _section_text(blocks: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for block in blocks:
        lines.extend(_block_lines(block))
    return "\n".join(line for line in lines if line).strip()


def _section_points(blocks: list[dict[str, Any]]) -> list[str]:
    points: list[str] = []
    for block in blocks:
        points.extend(_block_points(block))
    return [point for point in points if point]


def _section_list_points(blocks: list[dict[str, Any]]) -> list[str]:
    points: list[str] = []
    for block in blocks:
        if str(block.get("type") or "").strip() != "paragraph":
            continue
        outer_tag = str(block.get("outer_tag") or "p").lower()
        if outer_tag not in {"ul", "ol"}:
            continue
        points.extend(_extract_list_items(str(block.get("html") or "")))
    return [point for point in points if point]


def _block_points(block: dict[str, Any]) -> list[str]:
    block_type = str(block.get("type") or "").strip()
    if block_type == "heading":
        if int(block.get("level", 2) or 2) > 2:
            text = _clean_text(str(block.get("text") or ""))
            return [text] if text else []
        return []
    if block_type == "paragraph":
        outer_tag = str(block.get("outer_tag") or "p").lower()
        html = str(block.get("html") or "")
        if outer_tag in {"ul", "ol"}:
            return _extract_list_items(html)
        text = _clean_text(html)
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        return [_strip_leading_marker(line) for line in lines]
    if block_type == "callout":
        text = _clean_text(str(block.get("html") or ""))
        return [text] if text else []
    if block_type == "figure":
        return []
    return []


def _block_lines(block: dict[str, Any]) -> list[str]:
    block_type = str(block.get("type") or "").strip()
    if block_type == "figure":
        return []
    return _block_points(block)


def _normalize_beat_type(value: Any) -> BeatType:
    try:
        return value if isinstance(value, BeatType) else BeatType(str(value))
    except Exception:
        return BeatType.TEACH


def _normalize_heading(value: str) -> str:
    return _HEADING_NORMALIZER.sub(" ", (value or "").strip().lower())


def _topic_after_prefix(heading: str) -> str:
    return heading.split(":", 1)[1].strip() if ":" in heading else heading.strip()


def _parse_typed_beat_heading(heading: str) -> tuple[BeatType, str] | None:
    cleaned = _clean_text(heading)
    match = _BEAT_HEADING_PREFIX_RE.match(cleaned)
    if match is None:
        return None

    label = _normalize_heading(match.group(1))
    topic = (match.group(2) or "").strip()
    label_to_type = {
        "introduzione": BeatType.HOOK,
        "esempio": BeatType.EXAMPLE,
        "check": BeatType.CHECK,
        "esercitazione": BeatType.PRACTICE,
        "riepilogo": BeatType.RECAP,
        "collegamento": BeatType.BRIDGE,
    }
    beat_type = label_to_type.get(label)
    if beat_type is None:
        return None
    return beat_type, topic


def _extract_list_items(html: str) -> list[str]:
    items = re.findall(r"(?is)<li[^>]*>(.*?)</li>", html or "")
    cleaned = [_clean_text(item) for item in items]
    return [item for item in cleaned if item]


def _clean_text(value: str) -> str:
    text = re.sub(r"(?i)<br\\s*/?>", "\n", value or "")
    text = re.sub(r"(?is)<[^>]+>", "", text)
    text = unescape(text)
    text = re.sub(r"[ \t]+", " ", text)
    lines = [line.strip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line).strip()


def _strip_leading_marker(line: str) -> str:
    numbered = re.match(r"^\d+\.\s*(.+)$", line)
    if numbered:
        return numbered.group(1).strip()
    return line.lstrip("-* ").strip()


def _append_unique(target: list[str], value: str) -> None:
    if value not in target:
        target.append(value)
