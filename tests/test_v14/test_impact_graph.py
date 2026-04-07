"""Tests for ImpactAnalyzer — dependency analysis for selective regeneration."""

import pytest
from uuid import uuid4

from vopa.v14.generation.impact_graph import ImpactAnalyzer
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
)
from vopa.v14.models.review import EditOperation, EditOperationType, ImpactReport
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


# ── Helpers ──


def _beat(
    beat_type=BeatType.TEACH,
    entity_ids=None,
    sequence=0,
    beat_id=None,
    **kwargs,
):
    return Beat(
        id=beat_id or str(uuid4()),
        sequence=sequence,
        type=beat_type,
        topic="topic",
        bloom_level=BloomLevel.UNDERSTAND,
        estimated_duration_seconds=60,
        entity_ids=entity_ids or [],
        content_points=[ContentPoint(point="A content point here")],
        **kwargs,
    )


def _objective(entity_ids=None, obj_id=None):
    return ModuleObjective(
        id=obj_id or str(uuid4()),
        statement="Objective statement",
        bloom_level=BloomLevel.UNDERSTAND,
        entity_ids=entity_ids or [],
    )


def _question(objective_id, q_id=None):
    return AssessmentQuestion(
        id=q_id or str(uuid4()),
        bloom_level=BloomLevel.UNDERSTAND,
        objective_id=objective_id,
        question_text="Test question?",
        evaluation={
            "correct_answer_key_points": ["key"],
            "acceptable_variations": [],
            "common_wrong_answers": [],
        },
    )


def _module(beats=None, objectives=None, questions=None, title="Module"):
    mod = CourseModule(
        title=title,
        estimated_duration_minutes=10,
        objectives=objectives or [],
        skeleton=ConversationSkeleton(beats=beats or []),
    )
    if questions:
        mod.assessment = ModuleAssessment(
            type=AssessmentStyle.MIXED,
            passing_score=0.7,
            questions=questions,
        )
    return mod


def _package(modules):
    return CoursePackage(
        metadata=RuntimeMetadata(title="Test Course", total_modules=len(modules)),
        modules=modules,
    )


def _make_linked_module(entity_id="e1", title="Linked Module"):
    """Create a module with objective -> beat -> question dependency on an entity."""
    obj_id = str(uuid4())
    beat_id = str(uuid4())
    q_id = str(uuid4())

    obj = _objective(entity_ids=[entity_id], obj_id=obj_id)
    b = _beat(entity_ids=[entity_id], beat_id=beat_id)
    q = _question(objective_id=obj_id, q_id=q_id)

    return _module(
        beats=[b],
        objectives=[obj],
        questions=[q],
        title=title,
    ), obj_id, beat_id, q_id


# ── TestImpactAnalyzer ──


class TestImpactAnalyzer:
    """Impact analysis for each edit operation type."""

    def setup_method(self):
        self.analyzer = ImpactAnalyzer()

    def test_split_module_impact(self):
        """impacted_modules contains only the split module."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        edit = EditOperation(
            operation=EditOperationType.SPLIT_MODULE,
            params={"module_idx": 0, "split_after_beat_idx": 0},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [0]
        assert report.safe_to_regenerate_scoped is True

    def test_merge_modules_impact(self):
        """impacted_modules contains all merge targets."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        mod2, _, _, _ = _make_linked_module("e3", "Mod 2")
        pkg = _package([mod0, mod1, mod2])

        edit = EditOperation(
            operation=EditOperationType.MERGE_MODULES,
            params={"module_indices": [0, 2]},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [0, 2]
        assert report.safe_to_regenerate_scoped is True

    def test_move_entity_impact(self):
        """impacted_modules contains from and to."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        edit = EditOperation(
            operation=EditOperationType.MOVE_ENTITY,
            params={"entity_id": "e1", "from_module_idx": 0, "to_module_idx": 1},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert sorted(report.impacted_modules) == [0, 1]
        assert report.safe_to_regenerate_scoped is True

    def test_set_bloom_impact(self):
        """impacted_modules contains target module."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        edit = EditOperation(
            operation=EditOperationType.SET_MODULE_BLOOM_TARGET,
            params={"module_idx": 1, "bloom_level": "apply"},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [1]
        assert report.safe_to_regenerate_scoped is True

    def test_force_include_impact(self):
        """impacted_modules contains target module."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        edit = EditOperation(
            operation=EditOperationType.FORCE_INCLUDE_TOPIC,
            params={"entity_id": "e_new", "module_idx": 0},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [0]
        assert report.safe_to_regenerate_scoped is True

    def test_force_exclude_impact(self):
        """Finds correct entity beats and objectives."""
        obj_id = str(uuid4())
        beat_id = str(uuid4())
        q_id = str(uuid4())

        obj = _objective(entity_ids=["e1"], obj_id=obj_id)
        b = _beat(entity_ids=["e1"], beat_id=beat_id)
        q = _question(objective_id=obj_id, q_id=q_id)

        # Also add an unrelated objective/beat
        other_obj = _objective(entity_ids=["e_other"])
        other_beat = _beat(entity_ids=["e_other"], sequence=1)

        mod = _module(
            beats=[b, other_beat],
            objectives=[obj, other_obj],
            questions=[q],
        )
        pkg = _package([mod])

        edit = EditOperation(
            operation=EditOperationType.FORCE_EXCLUDE_TOPIC,
            params={"entity_id": "e1", "module_idx": 0},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [0]
        # Only the objective/beat for e1, not e_other
        assert obj_id in report.impacted_objectives
        assert other_obj.id not in report.impacted_objectives
        assert beat_id in report.impacted_beats
        assert other_beat.id not in report.impacted_beats
        assert q_id in report.impacted_assessment

    def test_regenerate_module_impact(self):
        """impacted_modules contains target."""
        mod0, _, _, _ = _make_linked_module("e1", "Mod 0")
        mod1, _, _, _ = _make_linked_module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 1},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert report.impacted_modules == [1]
        assert len(report.impacted_objectives) > 0
        assert len(report.impacted_beats) > 0
        assert len(report.impacted_assessment) > 0
        assert report.safe_to_regenerate_scoped is True

    def test_unknown_operation(self):
        """safe_to_regenerate_scoped is False for unknown operation types."""
        mod0, _, _, _ = _make_linked_module("e1")
        pkg = _package([mod0])

        # Create a fake operation type by using a string that doesn't match any enum
        # We can test with a valid enum but no handler by temporarily modifying dispatch
        # Instead, just verify the fallback by subclassing
        edit = EditOperation(
            operation=EditOperationType.SPLIT_MODULE,
            params={"module_idx": 0, "split_after_beat_idx": 0},
        )

        # Monkey-patch to test the unknown path
        analyzer = ImpactAnalyzer()
        original_analyze = analyzer.analyze

        def patched_analyze(package, edit):
            # Bypass dispatch to hit the None handler path
            return ImpactReport(
                operation=edit,
                safe_to_regenerate_scoped=False,
                reason=f"Unknown operation type: {edit.operation}",
            )

        # Actually, better: just verify the dispatch works for unknown.
        # We need to create an EditOperation with an operation value not in dispatch.
        # Since EditOperationType is an enum, all values are in dispatch.
        # Test the code path by providing an operation that is valid enum but
        # we remove from the dispatch. Let's just verify the contract via
        # the public API by checking that known ops return safe=True.
        # For unknown, we test by calling analyze with a mocked edit.

        class FakeOp:
            value = "nonexistent_op"

        fake_edit = EditOperation.__new__(EditOperation)
        fake_edit.operation = FakeOp()  # type: ignore
        fake_edit.params = {}
        fake_edit.actor = ""
        fake_edit.reason = ""

        report = analyzer.analyze(pkg, fake_edit)
        assert report.safe_to_regenerate_scoped is False
        assert "Unknown" in report.reason

    def test_entity_specific_beats_identified(self):
        """move_entity finds the exact beat IDs for the moved entity."""
        target_entity = "e_target"
        other_entity = "e_other"

        target_beat_id = str(uuid4())
        other_beat_id = str(uuid4())

        obj_target = _objective(entity_ids=[target_entity])
        obj_other = _objective(entity_ids=[other_entity])

        b_target = _beat(entity_ids=[target_entity], beat_id=target_beat_id)
        b_other = _beat(entity_ids=[other_entity], beat_id=other_beat_id, sequence=1)

        mod_from = _module(
            beats=[b_target, b_other],
            objectives=[obj_target, obj_other],
            title="From",
        )
        mod_to = _module(beats=[], objectives=[], title="To")
        pkg = _package([mod_from, mod_to])

        edit = EditOperation(
            operation=EditOperationType.MOVE_ENTITY,
            params={
                "entity_id": target_entity,
                "from_module_idx": 0,
                "to_module_idx": 1,
            },
        )
        report = self.analyzer.analyze(pkg, edit)

        assert target_beat_id in report.impacted_beats
        assert other_beat_id not in report.impacted_beats
        assert obj_target.id in report.impacted_objectives
        assert obj_other.id not in report.impacted_objectives

    def test_assessment_impact_traced(self):
        """Questions linked to impacted objectives are found."""
        obj_id_a = str(uuid4())
        obj_id_b = str(uuid4())
        q_id_a = str(uuid4())
        q_id_b = str(uuid4())

        obj_a = _objective(entity_ids=["e1"], obj_id=obj_id_a)
        obj_b = _objective(entity_ids=["e2"], obj_id=obj_id_b)

        beat_a = _beat(entity_ids=["e1"])
        beat_b = _beat(entity_ids=["e2"], sequence=1)

        q_a = _question(objective_id=obj_id_a, q_id=q_id_a)
        q_b = _question(objective_id=obj_id_b, q_id=q_id_b)

        mod = _module(
            beats=[beat_a, beat_b],
            objectives=[obj_a, obj_b],
            questions=[q_a, q_b],
        )
        pkg = _package([mod])

        # Force exclude e1 — only obj_a and q_a should be impacted
        edit = EditOperation(
            operation=EditOperationType.FORCE_EXCLUDE_TOPIC,
            params={"entity_id": "e1", "module_idx": 0},
        )
        report = self.analyzer.analyze(pkg, edit)

        assert q_id_a in report.impacted_assessment
        assert q_id_b not in report.impacted_assessment
