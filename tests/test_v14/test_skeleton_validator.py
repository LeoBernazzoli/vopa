"""Tests for WS1 (quality contract) and WS2 (auto-repair) features.

Covers: SkeletonValidator, SkeletonCritic, SkeletonRepairer.
"""

from uuid import uuid4

from vopa.v14.generation.skeleton_critic import RepairAction, SkeletonCritic
from vopa.v14.generation.skeleton_repairer import SkeletonRepairer
from vopa.v14.generation.skeleton_validator import (
    QualityVerdict,
    SkeletonValidator,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
)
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


def _make_beat(
    type=BeatType.TEACH,
    bloom=BloomLevel.UNDERSTAND,
    entity_ids=None,
    content_points=None,
    duration=60,
    sequence=0,
    **kwargs,
):
    """Create a Beat with sensible defaults."""
    return Beat(
        id=str(uuid4()),
        sequence=sequence,
        type=type,
        topic="Test topic",
        bloom_level=bloom,
        estimated_duration_seconds=duration,
        entity_ids=entity_ids or ["e1"],
        chunk_ids=[],
        content_points=content_points
        if content_points is not None
        else [
            ContentPoint(
                point="Test content",
                source_chunk_id="c1",
                entity_ids=entity_ids or ["e1"],
            )
        ],
        **kwargs,
    )


def _make_objective(entity_ids=None, bloom=BloomLevel.UNDERSTAND, obj_id=None):
    """Create a ModuleObjective."""
    return ModuleObjective(
        id=obj_id or str(uuid4()),
        statement="Test objective",
        bloom_level=bloom,
        entity_ids=entity_ids or ["e1"],
    )


def _make_module(beats=None, objectives=None, questions=None, title="Test Module", duration=10):
    """Create a CourseModule with all required fields."""
    module = CourseModule(
        title=title,
        estimated_duration_minutes=duration,
        objectives=objectives if objectives is not None else [_make_objective()],
        skeleton=ConversationSkeleton(beats=beats if beats is not None else [_make_beat()]),
    )
    if questions:
        module.assessment = ModuleAssessment(
            type=AssessmentStyle.MIXED,
            passing_score=0.7,
            questions=questions,
        )
    return module


def _make_question(objective_id, bloom=BloomLevel.UNDERSTAND):
    """Create an AssessmentQuestion."""
    return AssessmentQuestion(
        bloom_level=bloom,
        objective_id=objective_id,
        question_text="Test question?",
        evaluation={
            "correct_answer_key_points": ["key"],
            "acceptable_variations": [],
            "common_wrong_answers": [],
        },
    )


def _make_package(modules=None):
    """Create a CoursePackage."""
    mods = modules if modules is not None else [_make_module()]
    return CoursePackage(
        metadata=RuntimeMetadata(title="Test Course", total_modules=len(mods)),
        modules=mods,
    )


def _make_good_module(entity_id="e1"):
    """Create a well-formed module with coverage and assessment."""
    obj_id = str(uuid4())
    obj = _make_objective(entity_ids=[entity_id], obj_id=obj_id)
    beats = [
        _make_beat(
            type=BeatType.HOOK, entity_ids=[entity_id], sequence=0, bloom=BloomLevel.REMEMBER
        ),
        _make_beat(
            type=BeatType.TEACH, entity_ids=[entity_id], sequence=1, bloom=BloomLevel.UNDERSTAND
        ),
        _make_beat(
            type=BeatType.EXAMPLE, entity_ids=[entity_id], sequence=2, bloom=BloomLevel.APPLY
        ),
        _make_beat(
            type=BeatType.CHECK,
            entity_ids=[entity_id],
            sequence=3,
            bloom=BloomLevel.APPLY,
            question="Check?",
            expected_answer="Yes",
        ),
        _make_beat(
            type=BeatType.RECAP, entity_ids=[entity_id], sequence=4, bloom=BloomLevel.UNDERSTAND
        ),
    ]
    question = _make_question(obj_id)
    return _make_module(beats=beats, objectives=[obj], questions=[question], title="Good Module")


def _make_good_package():
    """Create a package that should pass validation."""
    return _make_package(modules=[_make_good_module("e1"), _make_good_module("e2")])


# ── Class 1: TestHardConstraints ──


class TestHardConstraints:
    """Validate structural hard constraints on a CoursePackage."""

    def test_valid_package_has_no_critical_violations(self):
        pkg = _make_good_package()
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        critical = [v for v in result.violations if v.severity == "critical"]
        assert critical == [], f"Unexpected critical violations: {critical}"

    def test_empty_modules_is_critical(self):
        pkg = _make_package(modules=[])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "critical"]
        assert "EMPTY_MODULES" in codes

    def test_missing_title_is_error(self):
        module = _make_module(title="")
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "error"]
        assert "MISSING_TITLE" in codes

    def test_missing_objectives_is_error(self):
        module = _make_module(objectives=[])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "error"]
        assert "MISSING_OBJECTIVES" in codes

    def test_empty_beats_is_critical(self):
        module = _make_module(beats=[])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "critical"]
        assert "EMPTY_BEATS" in codes

    def test_no_teach_beat_is_error(self):
        beats = [
            _make_beat(type=BeatType.HOOK, sequence=0),
            _make_beat(type=BeatType.RECAP, sequence=1),
        ]
        module = _make_module(beats=beats)
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "error"]
        assert "NO_TEACH_BEAT" in codes

    def test_excessive_teach_size_is_warning(self):
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1", "e2", "e3", "e4", "e5"],
        )
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "warning"]
        assert "EXCESSIVE_TEACH_SIZE" in codes

    def test_empty_content_points_is_warning(self):
        beat = _make_beat(type=BeatType.TEACH, content_points=[])
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "warning"]
        assert "EMPTY_CONTENT_POINTS" in codes

    def test_zero_duration_is_warning(self):
        beat = _make_beat(duration=0)
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "warning"]
        assert "ZERO_DURATION" in codes

    def test_excessive_module_duration_is_warning(self):
        module = _make_module(duration=90)
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        codes = [v.code for v in result.violations if v.severity == "warning"]
        assert "EXCESSIVE_MODULE_DURATION" in codes


# ── Class 2: TestAlignment ──


class TestAlignment:
    """Validate objective-beat-assessment alignment matrix."""

    def test_fully_covered_objectives(self):
        obj = _make_objective(entity_ids=["e1"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        uncovered = [e for e in result.alignment.entries if not e.covered_by_beat_ids]
        assert len(uncovered) == 0

    def test_uncovered_objective_detected(self):
        obj = _make_objective(entity_ids=["e5"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        uncovered = [e for e in result.alignment.entries if not e.covered_by_beat_ids]
        assert len(uncovered) >= 1

    def test_assessed_objectives(self):
        obj_id = str(uuid4())
        obj = _make_objective(entity_ids=["e1"], obj_id=obj_id)
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        question = _make_question(obj_id)
        module = _make_module(beats=[beat], objectives=[obj], questions=[question])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        unassessed = [e for e in result.alignment.entries if not e.assessed_by_question_ids]
        assert len(unassessed) == 0

    def test_unassessed_objective_detected(self):
        obj_id = str(uuid4())
        obj = _make_objective(entity_ids=["e1"], obj_id=obj_id)
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        # No questions at all
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        unassessed = [e for e in result.alignment.entries if not e.assessed_by_question_ids]
        assert len(unassessed) >= 1

    def test_orphan_beat_entities_detected(self):
        obj = _make_objective(entity_ids=["e1"])
        beats = [
            _make_beat(type=BeatType.TEACH, entity_ids=["e1"], sequence=0),
            _make_beat(type=BeatType.TEACH, entity_ids=["e9"], sequence=1),
        ]
        module = _make_module(beats=beats, objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        assert "e9" in result.alignment.orphan_beat_entity_ids

    def test_no_assessment_is_handled(self):
        obj = _make_objective(entity_ids=["e1"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        # Ensure no questions
        module.assessment = ModuleAssessment(
            type=AssessmentStyle.MIXED, passing_score=0.7, questions=None
        )
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        unassessed = [e for e in result.alignment.entries if not e.assessed_by_question_ids]
        assert len(unassessed) >= 1

    def test_multiple_beats_cover_same_objective(self):
        obj = _make_objective(entity_ids=["e1"])
        beats = [
            _make_beat(type=BeatType.TEACH, entity_ids=["e1"], sequence=0),
            _make_beat(type=BeatType.TEACH, entity_ids=["e1"], sequence=1),
        ]
        module = _make_module(beats=beats, objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        covered = [e for e in result.alignment.entries if e.covered_by_beat_ids]
        assert len(covered) >= 1
        # At least one entry should have multiple covering beats
        for entry in result.alignment.entries:
            if entry.covered_by_beat_ids:
                assert len(entry.covered_by_beat_ids) >= 2

    def test_example_beats_count_for_coverage(self):
        obj = _make_objective(entity_ids=["e1"])
        beat = _make_beat(type=BeatType.EXAMPLE, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.alignment is not None
        covered = [e for e in result.alignment.entries if e.covered_by_beat_ids]
        assert len(covered) >= 1


# ── Class 3: TestQualityScore ──


class TestQualityScore:
    """Validate quality scoring dimensions."""

    def test_perfect_package_scores_high(self):
        pkg = _make_good_package()
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.total >= 70

    def test_coverage_zero_when_no_overlap(self):
        obj = _make_objective(entity_ids=["e99"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.coverage == 0

    def test_full_coverage_scores_20(self):
        obj = _make_objective(entity_ids=["e1"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.coverage == 20

    def test_coherence_penalizes_bloom_regression(self):
        beats = [
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.APPLY, sequence=0),
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.REMEMBER, sequence=1),
        ]
        module = _make_module(beats=beats)
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.coherence < 20

    def test_diversity_rewards_distinct_patterns(self):
        m1 = _make_module(
            beats=[
                _make_beat(type=BeatType.TEACH, sequence=0),
                _make_beat(type=BeatType.CHECK, sequence=1, question="Q?", expected_answer="A"),
            ],
            title="Module 1",
        )
        m2 = _make_module(
            beats=[
                _make_beat(type=BeatType.HOOK, sequence=0),
                _make_beat(type=BeatType.TEACH, sequence=1),
                _make_beat(type=BeatType.EXAMPLE, sequence=2),
            ],
            title="Module 2",
        )
        m3 = _make_module(
            beats=[
                _make_beat(type=BeatType.TEACH, sequence=0),
                _make_beat(
                    type=BeatType.PRACTICE, sequence=1, scenario="S", task="T", success_criteria="C"
                ),
                _make_beat(type=BeatType.RECAP, sequence=2),
            ],
            title="Module 3",
        )
        pkg = _make_package(modules=[m1, m2, m3])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        diverse_score = result.score.diversity

        # Now compare with identical patterns
        m_same1 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="Same 1")
        m_same2 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="Same 2")
        m_same3 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="Same 3")
        pkg_same = _make_package(modules=[m_same1, m_same2, m_same3])
        result_same = validator.validate(pkg_same)
        assert result_same.score is not None
        assert diverse_score > result_same.score.diversity

    def test_diversity_penalizes_identical_patterns(self):
        m1 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="M1")
        m2 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="M2")
        m3 = _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title="M3")
        pkg = _make_package(modules=[m1, m2, m3])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.diversity < 15

    def test_grounding_measures_source_chunk_ids(self):
        # Grounded content points
        grounded_cp = ContentPoint(
            point="Grounded content", source_chunk_id="c1", entity_ids=["e1"]
        )
        beat_grounded = _make_beat(type=BeatType.TEACH, content_points=[grounded_cp])
        module_grounded = _make_module(beats=[beat_grounded])
        pkg_grounded = _make_package(modules=[module_grounded])

        # Ungrounded content points
        ungrounded_cp = ContentPoint(
            point="Ungrounded content", source_chunk_id="", entity_ids=["e1"]
        )
        beat_ungrounded = _make_beat(type=BeatType.TEACH, content_points=[ungrounded_cp])
        module_ungrounded = _make_module(beats=[beat_ungrounded])
        pkg_ungrounded = _make_package(modules=[module_ungrounded])

        validator = SkeletonValidator()
        result_g = validator.validate(pkg_grounded)
        result_u = validator.validate(pkg_ungrounded)
        assert result_g.score is not None
        assert result_u.score is not None
        assert result_g.score.grounding > result_u.score.grounding

    def test_progression_rewards_bloom_increase_across_modules(self):
        m1 = _make_module(
            beats=[_make_beat(type=BeatType.TEACH, bloom=BloomLevel.REMEMBER, sequence=0)],
            title="M1",
        )
        m2 = _make_module(
            beats=[_make_beat(type=BeatType.TEACH, bloom=BloomLevel.UNDERSTAND, sequence=0)],
            title="M2",
        )
        m3 = _make_module(
            beats=[_make_beat(type=BeatType.TEACH, bloom=BloomLevel.APPLY, sequence=0)],
            title="M3",
        )
        pkg = _make_package(modules=[m1, m2, m3])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        assert result.score.progression >= 15


# ── Class 4: TestVerdict ──


class TestVerdict:
    """Validate verdict logic based on score and violations."""

    def test_pass_verdict_for_good_package(self):
        pkg = _make_good_package()
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.verdict == QualityVerdict.PASS

    def test_fail_verdict_for_critical_violation(self):
        pkg = _make_package(modules=[])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.verdict == QualityVerdict.FAIL

    def test_fail_verdict_for_low_score(self):
        # Module with many issues to produce low score
        obj = _make_objective(entity_ids=["e99"])
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1"],
            content_points=[],
            duration=0,
        )
        module = _make_module(beats=[beat], objectives=[obj], title="Bad Module")
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.score is not None
        if result.score.total < 40:
            assert result.verdict == QualityVerdict.FAIL

    def test_repair_verdict_for_error_violation_with_decent_score(self):
        # Module with missing title (error) but otherwise decent → REPAIR
        obj = _make_objective(entity_ids=["e1"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj], title="")
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.verdict == QualityVerdict.REPAIR

    def test_repair_verdict_for_error_violations(self):
        # Good score but has error violations (missing title)
        module = _make_good_module("e1")
        module.title = ""
        pkg = _make_package(modules=[module])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        error_codes = [v.code for v in result.violations if v.severity == "error"]
        assert "MISSING_TITLE" in error_codes
        assert result.verdict in (QualityVerdict.REPAIR, QualityVerdict.FAIL)


# ── Class 5: TestCritic ──


class TestCritic:
    """Validate critic produces appropriate repair actions from validation results."""

    def test_orphan_objective_produces_add_beat_action(self):
        obj = _make_objective(entity_ids=["e5"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        action_types = [a.action for a in critique_res.actions]
        assert "add_beat" in action_types

    def test_excessive_teach_produces_split_action(self):
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1", "e2", "e3", "e4", "e5"])
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        action_types = [a.action for a in critique_res.actions]
        assert "split_beat" in action_types

    def test_low_coherence_produces_swap_bloom(self):
        beats = [
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.APPLY, sequence=0),
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.REMEMBER, sequence=1),
        ]
        module = _make_module(beats=beats)
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        action_types = [a.action for a in critique_res.actions]
        # Coherence issue should produce swap_bloom or reorder action
        assert "swap_bloom" in action_types or "reorder_beats" in action_types

    def test_low_diversity_produces_mutate_pattern(self):
        modules = [
            _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title=f"M{i}")
            for i in range(4)
        ]
        pkg = _make_package(modules=modules)

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        action_types = [a.action for a in critique_res.actions]
        assert "mutate_pattern" in action_types

    def test_actions_sorted_by_priority(self):
        # Build a package with multiple issues
        obj = _make_objective(entity_ids=["e5"])
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1", "e2", "e3", "e4", "e5"],
            content_points=[],
            duration=0,
        )
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        if len(critique_res.actions) >= 2:
            priorities = [a.priority for a in critique_res.actions]
            assert priorities == sorted(priorities)

    def test_no_actions_for_clean_result(self):
        pkg = _make_good_package()
        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        assert len(critique_res.actions) == 0


# ── Class 6: TestRepairer ──


class TestRepairer:
    """Validate repairer applies repair actions correctly."""

    def test_add_beat_inserts_teach_beat(self):
        obj = _make_objective(entity_ids=["e5"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj])
        pkg = _make_package(modules=[module])

        action = RepairAction(
            code="ORPHAN_OBJECTIVE",
            action="add_beat",
            module_idx=0,
            params={"entity_ids": ["e5"], "beat_type": "teach"},
            priority=1,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        teach_entities = []
        for b in repaired.modules[0].skeleton.beats:
            if b.type == BeatType.TEACH:
                teach_entities.extend(b.entity_ids)
        assert "e5" in teach_entities

    def test_add_beat_placed_before_recap(self):
        beats = [
            _make_beat(type=BeatType.TEACH, entity_ids=["e1"], sequence=0),
            _make_beat(type=BeatType.RECAP, entity_ids=["e1"], sequence=1),
        ]
        module = _make_module(beats=beats)
        pkg = _make_package(modules=[module])

        action = RepairAction(
            code="ORPHAN_OBJECTIVE",
            action="add_beat",
            module_idx=0,
            params={"entity_ids": ["e5"], "beat_type": "teach"},
            priority=1,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        beat_types = [b.type for b in repaired.modules[0].skeleton.beats]
        # RECAP should still be last
        assert beat_types[-1] == BeatType.RECAP

    def test_split_beat_creates_multiple_beats(self):
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1", "e2", "e3", "e4", "e5", "e6"],
            sequence=0,
        )
        beat_id = beat.id
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])

        action = RepairAction(
            code="EXCESSIVE_TEACH_SIZE",
            action="split_beat",
            module_idx=0,
            params={"beat_id": beat_id, "max_size": 3},
            priority=2,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        teach_beats = [b for b in repaired.modules[0].skeleton.beats if b.type == BeatType.TEACH]
        assert len(teach_beats) >= 2

    def test_split_beat_updates_sequences(self):
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1", "e2", "e3", "e4", "e5", "e6"],
            sequence=0,
        )
        beat_id = beat.id
        module = _make_module(beats=[beat])
        pkg = _make_package(modules=[module])

        action = RepairAction(
            code="EXCESSIVE_TEACH_SIZE",
            action="split_beat",
            module_idx=0,
            params={"beat_id": beat_id, "max_size": 3},
            priority=2,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        sequences = [b.sequence for b in repaired.modules[0].skeleton.beats]
        assert sequences == list(range(len(sequences)))

    def test_swap_bloom_fixes_regression(self):
        beats = [
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.APPLY, sequence=0),
            _make_beat(type=BeatType.TEACH, bloom=BloomLevel.REMEMBER, sequence=1),
        ]
        module = _make_module(beats=beats)
        pkg = _make_package(modules=[module])

        action = RepairAction(
            code="BLOOM_REGRESSION",
            action="swap_bloom",
            module_idx=0,
            params={"module_idx": 0, "beat_indices": [(1, "apply")]},
            priority=3,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        second_beat = repaired.modules[0].skeleton.beats[1]
        assert second_beat.bloom_level == BloomLevel.APPLY

    def test_mutate_pattern_changes_beats(self):
        modules = [
            _make_module(beats=[_make_beat(type=BeatType.TEACH, sequence=0)], title=f"M{i}")
            for i in range(3)
        ]
        pkg = _make_package(modules=modules)

        action = RepairAction(
            code="LOW_DIVERSITY",
            action="mutate_pattern",
            module_idx=1,
            params={"module_idx": 1, "mutation": "bump_teach_bloom"},
            priority=4,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        # Either beat types or bloom levels should have changed in module 1
        original_types = [b.type for b in pkg.modules[1].skeleton.beats]
        repaired_types = [b.type for b in repaired.modules[1].skeleton.beats]
        original_blooms = [b.bloom_level for b in pkg.modules[1].skeleton.beats]
        repaired_blooms = [b.bloom_level for b in repaired.modules[1].skeleton.beats]
        changed = (
            (original_types != repaired_types)
            or (original_blooms != repaired_blooms)
            or (len(repaired.modules[1].skeleton.beats) != len(pkg.modules[1].skeleton.beats))
        )
        assert changed

    def test_invalid_module_idx_skipped(self):
        pkg = _make_good_package()

        action = RepairAction(
            code="TEST",
            action="add_beat",
            module_idx=99,
            params={"entity_ids": ["e1"], "beat_type": "teach"},
            priority=1,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        skipped = [entry for entry in log if not entry.applied]
        assert len(skipped) >= 1

    def test_repair_returns_deepcopy(self):
        pkg = _make_good_package()
        original_modules = len(pkg.modules)
        original_beats = len(pkg.modules[0].skeleton.beats)

        action = RepairAction(
            code="ORPHAN_OBJECTIVE",
            action="add_beat",
            module_idx=0,
            params={"entity_ids": ["e_new"], "beat_type": "teach"},
            priority=1,
        )

        repairer = SkeletonRepairer()
        repaired, log = repairer.repair(pkg, [action])
        # Original should be unchanged
        assert len(pkg.modules) == original_modules
        assert len(pkg.modules[0].skeleton.beats) == original_beats


# ── Class 7: TestRepairLoop ──


class TestRepairLoop:
    """Integration tests for the validate → critique → repair loop."""

    def test_single_pass_no_repair_needed(self):
        pkg = _make_good_package()
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        assert result.verdict == QualityVerdict.PASS

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)
        assert len(critique_res.actions) == 0

    def test_repair_improves_score(self):
        # Package with uncovered objective
        obj1 = _make_objective(entity_ids=["e1"])
        obj2 = _make_objective(entity_ids=["e5"])
        beat = _make_beat(type=BeatType.TEACH, entity_ids=["e1"])
        module = _make_module(beats=[beat], objectives=[obj1, obj2])
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result_before = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result_before, pkg)

        if critique_res.actions:
            repairer = SkeletonRepairer()
            repaired, log = repairer.repair(pkg, critique_res.actions)
            result_after = validator.validate(repaired)
            assert result_after.score.total >= result_before.score.total

    def test_full_repair_loop_flow(self):
        # Build a package with several fixable issues including an error (missing title)
        obj1 = _make_objective(entity_ids=["e1"])
        obj2 = _make_objective(entity_ids=["e5"])
        beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1", "e2", "e3", "e4", "e5"],
            sequence=0,
        )
        module = _make_module(beats=[beat], objectives=[obj1, obj2], title="")
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        critic = SkeletonCritic()
        repairer = SkeletonRepairer()

        # Iteration 1 — should be REPAIR due to error violation (MISSING_TITLE)
        result = validator.validate(pkg)
        assert result.verdict != QualityVerdict.PASS

        critique_res = critic.critique(result, pkg)
        assert len(critique_res.actions) > 0

        repaired, log = repairer.repair(pkg, critique_res.actions)

        # Iteration 2 - validate repaired (score should improve or stay same)
        result2 = validator.validate(repaired)
        assert result2.score.total >= result.score.total

    def test_repair_preserves_good_content(self):
        obj_id = str(uuid4())
        obj = _make_objective(entity_ids=["e1"], obj_id=obj_id)
        good_beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e1"],
            sequence=0,
            content_points=[
                ContentPoint(
                    point="Important grounded content", source_chunk_id="c1", entity_ids=["e1"]
                )
            ],
        )
        # Add a second uncovered objective to trigger repair
        obj2 = _make_objective(entity_ids=["e5"])
        question = _make_question(obj_id)
        module = _make_module(
            beats=[good_beat],
            objectives=[obj, obj2],
            questions=[question],
        )
        pkg = _make_package(modules=[module])

        validator = SkeletonValidator()
        result = validator.validate(pkg)

        critic = SkeletonCritic()
        critique_res = critic.critique(result, pkg)

        if critique_res.actions:
            repairer = SkeletonRepairer()
            repaired, log = repairer.repair(pkg, critique_res.actions)
            # The original good beat should still exist with its content
            original_beat_ids = {b.id for b in pkg.modules[0].skeleton.beats}
            repaired_beat_ids = {b.id for b in repaired.modules[0].skeleton.beats}
            assert original_beat_ids.issubset(repaired_beat_ids)


# ── Class 8: TestQualityGateHardening ──


class TestQualityGateHardening:
    """V19.2 Phase 1.1: Quality gate hardening tests."""

    def test_repair_with_unfixable_violation_blocks_flow(self):
        """MISSING_OBJECTIVES is classified as blocking (unfixable)."""
        mod = _make_module(
            title="Test",
            objectives=[],
            beats=[
                _make_beat(type=BeatType.TEACH, entity_ids=["e1"]),
            ],
        )
        pkg = _make_package(modules=[mod])
        validator = SkeletonValidator()
        result = validator.validate(pkg)
        classified = SkeletonValidator.classify_violations(result.violations)
        assert any(v.code == "MISSING_OBJECTIVES" for v in classified["blocking"])

    def test_repair_with_no_applicable_actions_returns_unfixable(self):
        """Critic reports MISSING_OBJECTIVES as unfixable."""
        from vopa.v14.generation.skeleton_critic import SkeletonCritic

        mod = _make_module(
            title="Test",
            objectives=[],
            beats=[
                _make_beat(type=BeatType.TEACH, entity_ids=["e1"]),
            ],
        )
        pkg = _make_package(modules=[mod])
        result = SkeletonValidator().validate(pkg)
        critic = SkeletonCritic()
        critique_result = critic.critique(result, pkg)
        assert "MISSING_OBJECTIVES" in critique_result.unfixable_codes
        assert len(critique_result.unfixable_reasons) > 0

    def test_fail_verdict_always_blocks(self):
        """FAIL verdict with critical violations is always blocking."""
        pkg = _make_package(modules=[])
        result = SkeletonValidator().validate(pkg)
        assert result.verdict == QualityVerdict.FAIL
        classified = SkeletonValidator.classify_violations(result.violations)
        assert len(classified["blocking"]) > 0
        assert any(v.code == "EMPTY_MODULES" for v in classified["blocking"])

    def test_pass_after_effective_repair_allows_flow(self):
        """Clean PASS package has no blocking violations."""
        pkg = _make_good_package()
        result = SkeletonValidator().validate(pkg)
        assert result.verdict == QualityVerdict.PASS
        classified = SkeletonValidator.classify_violations(result.violations)
        assert len(classified["blocking"]) == 0

    def test_placeholder_content_detected(self):
        """Validator detects placeholder content from auto-repair."""

        mod = _make_good_module()
        # Add a beat with placeholder content
        placeholder_beat = _make_beat(
            type=BeatType.TEACH,
            entity_ids=["e_placeholder"],
            content_points=[
                ContentPoint(
                    point="Content about e_placeholder",
                    source_chunk_id="",
                    entity_ids=["e_placeholder"],
                )
            ],
        )
        mod.skeleton.beats.append(placeholder_beat)
        pkg = _make_package(modules=[mod])
        result = SkeletonValidator().validate(pkg)
        placeholder_violations = [v for v in result.violations if v.code == "PLACEHOLDER_CONTENT"]
        assert len(placeholder_violations) >= 1

    def test_generation_metadata_contains_quality_gate_contract(self):
        """Quality gate metadata has all required fields."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
        from vopa.v14.generation.pipeline import CourseGenerationPipeline

        # Build a minimal CKB + good package, run quality gate directly
        pkg = _make_good_package()
        ckb = CompanyKnowledgeBase()
        pipeline = CourseGenerationPipeline(ckb)
        result = pipeline._quality_gate(pkg)

        assert "quality_gate" in result.generation_metadata
        gate = result.generation_metadata["quality_gate"]
        assert "initial_score" in gate
        assert "final_score" in gate
        assert "initial_verdict" in gate
        assert "final_verdict" in gate
        assert "repair_iterations" in gate
        assert "actions_proposed" in gate
        assert "actions_applied" in gate
        assert "blocking_reasons" in gate
        assert "requires_human_review" in gate
        assert gate["requires_human_review"] is False

    def test_backward_compat_metadata_optional(self):
        """Old packages without quality_gate metadata still work."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
        from vopa.v14.generation.pipeline import CourseGenerationPipeline

        # Simulate old package without quality_gate
        pkg = _make_good_package()
        pkg.generation_metadata = {}
        # Verify it can be serialized and deserialized
        data = pkg.to_dict()
        restored = CoursePackage.from_dict(data)
        assert (
            restored.generation_metadata == {} or "quality_gate" not in restored.generation_metadata
        )

        # Now run through quality gate
        ckb = CompanyKnowledgeBase()
        pipeline = CourseGenerationPipeline(ckb)
        result = pipeline._quality_gate(restored)
        assert "quality_gate" in result.generation_metadata
