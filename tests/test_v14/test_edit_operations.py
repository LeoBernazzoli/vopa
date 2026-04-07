"""Tests for WP0 (Shared Contracts) + WP1 (WS3 Structured Edits).

Covers: EditOperation validation, ReviewStateMachine, EditOperationApplier, AuditTrail.
"""

import pytest
from uuid import uuid4

from vopa.v14.models.review import (
    AuditEntry,
    EditOperation,
    EditOperationType,
    ImpactReport,
    LEGAL_TRANSITIONS,
    ReviewState,
)
from vopa.v14.models.runtime import (
    Beat,
    ContentPoint,
    ConversationSkeleton,
    CourseModule,
    CoursePackage,
    ModuleAssessment,
    ModuleObjective,
    RuntimeMetadata,
)
from vopa.v14.models.enums import BeatType, BloomLevel, AssessmentStyle
from vopa.v14.generation.review_state_machine import (
    ApprovalLockError,
    IllegalTransitionError,
    ReviewStateMachine,
)
from vopa.v14.generation.edit_operations import EditError, EditOperationApplier


# ── Helpers ──


def _make_beat(
    type=BeatType.TEACH,
    bloom=BloomLevel.UNDERSTAND,
    entity_ids=None,
    duration=60,
    sequence=0,
    **kwargs,
):
    return Beat(
        id=str(uuid4()),
        sequence=sequence,
        type=type,
        topic="Test topic",
        bloom_level=bloom,
        estimated_duration_seconds=duration,
        entity_ids=entity_ids or ["e1"],
        chunk_ids=[],
        content_points=[
            ContentPoint(
                point="Test content point",
                source_chunk_id="c1",
                entity_ids=entity_ids or ["e1"],
            )
        ],
        **kwargs,
    )


def _make_objective(entity_ids=None, bloom=BloomLevel.UNDERSTAND, obj_id=None):
    return ModuleObjective(
        id=obj_id or str(uuid4()),
        statement="Test objective",
        bloom_level=bloom,
        entity_ids=entity_ids or ["e1"],
    )


def _make_module(title="Module A", entity_ids=None, beat_count=4):
    """Build a module with TEACH beats + a CHECK + a RECAP at the end."""
    eids = entity_ids or ["e1", "e2"]
    beats = []
    for i in range(beat_count - 2):
        eid = eids[i % len(eids)]
        beats.append(_make_beat(
            type=BeatType.TEACH,
            entity_ids=[eid],
            sequence=i,
        ))
    beats.append(_make_beat(type=BeatType.CHECK, entity_ids=eids[:1], sequence=beat_count - 2))
    beats.append(_make_beat(type=BeatType.RECAP, entity_ids=eids, sequence=beat_count - 1))

    objs = [_make_objective(entity_ids=[eid]) for eid in eids]

    return CourseModule(
        id=str(uuid4()),
        title=title,
        objectives=objs,
        skeleton=ConversationSkeleton(beats=beats),
        estimated_duration_minutes=5,
    )


def _make_package(module_count=2):
    """Build a minimal CoursePackage with N modules."""
    modules = []
    for i in range(module_count):
        eids = [f"e{i*2+1}", f"e{i*2+2}"]
        modules.append(_make_module(title=f"Module {i}", entity_ids=eids, beat_count=4))
    return CoursePackage(
        modules=modules,
        metadata=RuntimeMetadata(title="Test Course", total_modules=module_count),
    )


# ── TestEditOperationValidation ──


class TestEditOperationValidation:
    """Validate params for each EditOperationType."""

    def test_split_module_missing_params(self):
        edit = EditOperation(operation=EditOperationType.SPLIT_MODULE, params={})
        errors = edit.validate()
        assert "split_module requires 'module_idx'" in errors
        assert "split_module requires 'split_after_beat_idx'" in errors

    def test_merge_modules_missing_params(self):
        edit = EditOperation(operation=EditOperationType.MERGE_MODULES, params={})
        errors = edit.validate()
        assert "merge_modules requires 'module_indices'" in errors

    def test_merge_modules_too_few_indices(self):
        edit = EditOperation(
            operation=EditOperationType.MERGE_MODULES,
            params={"module_indices": [0]},
        )
        errors = edit.validate()
        assert "merge_modules requires at least 2 module indices" in errors

    def test_move_entity_missing_params(self):
        edit = EditOperation(operation=EditOperationType.MOVE_ENTITY, params={})
        errors = edit.validate()
        assert "move_entity requires 'entity_id'" in errors
        assert "move_entity requires 'from_module_idx'" in errors
        assert "move_entity requires 'to_module_idx'" in errors

    def test_set_bloom_missing_params(self):
        edit = EditOperation(operation=EditOperationType.SET_MODULE_BLOOM_TARGET, params={})
        errors = edit.validate()
        assert "set_module_bloom_target requires 'module_idx'" in errors
        assert "set_module_bloom_target requires 'bloom_level'" in errors

    def test_force_exclude_missing_params(self):
        edit = EditOperation(operation=EditOperationType.FORCE_EXCLUDE_TOPIC, params={})
        errors = edit.validate()
        assert "force_exclude_topic requires 'entity_id'" in errors
        assert "force_exclude_topic requires 'module_idx'" in errors

    def test_valid_params_pass(self):
        edit = EditOperation(
            operation=EditOperationType.SPLIT_MODULE,
            params={"module_idx": 0, "split_after_beat_idx": 1},
        )
        assert edit.validate() == []

        edit2 = EditOperation(
            operation=EditOperationType.MERGE_MODULES,
            params={"module_indices": [0, 1]},
        )
        assert edit2.validate() == []

        edit3 = EditOperation(
            operation=EditOperationType.FORCE_INCLUDE_TOPIC,
            params={"entity_id": "e99"},
        )
        assert edit3.validate() == []

    def test_regenerate_module_beats_subset_requires_target_indices(self):
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0, "regeneration_scope": "beats_subset"},
        )
        errors = edit.validate()
        assert "regenerate_module with beats_subset requires 'target_beat_indices'" in errors

    def test_replace_beat_visual_asset_requires_beat_and_asset(self):
        edit = EditOperation(
            operation=EditOperationType.REPLACE_BEAT_VISUAL_ASSET,
            params={"module_idx": 0},
        )
        errors = edit.validate()
        assert "replace_beat_visual_asset requires 'beat_id'" in errors
        assert "replace_beat_visual_asset requires 'document_image_asset_id'" in errors


# ── TestReviewStateMachine ──


class TestReviewStateMachine:
    """Test the ReviewStateMachine lifecycle."""

    def test_initial_state_is_draft(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        assert sm.state == ReviewState.DRAFT

    def test_submit_for_review(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        assert sm.state == ReviewState.REVIEW_READY

    def test_approve(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        sm.approve(actor="reviewer")
        assert sm.state == ReviewState.APPROVED

    def test_unlock(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        sm.approve(actor="reviewer")
        sm.unlock(actor="admin", reason="Need more edits")
        assert sm.state == ReviewState.DRAFT

    def test_request_changes(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        sm.request_changes(actor="reviewer", reason="Fix module 2")
        assert sm.state == ReviewState.DRAFT

    def test_illegal_transition_draft_to_approved(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        with pytest.raises(IllegalTransitionError):
            sm.approve(actor="reviewer")

    def test_edit_on_approved_raises_lock_error(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        sm.approve(actor="reviewer")
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
            actor="editor",
        )
        with pytest.raises(ApprovalLockError):
            sm.apply_edit(edit, before={}, after={})

    def test_edit_resets_review_ready_to_draft(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")
        assert sm.state == ReviewState.REVIEW_READY

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
            actor="editor",
        )
        sm.apply_edit(edit, before={"module_idx": 0}, after={"module_idx": 0})
        assert sm.state == ReviewState.DRAFT


# ── TestEditOperationApplier ──


class TestEditOperationApplier:
    """Test each edit operation application."""

    def test_split_module(self):
        pkg = _make_package(module_count=1)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.SPLIT_MODULE,
            params={"module_idx": 0, "split_after_beat_idx": 1},
        )
        before, after = applier.apply(pkg, edit)
        assert len(pkg.modules) == 2
        assert "module_a" in after
        assert "module_b" in after
        # Beats are split
        total_beats = len(pkg.modules[0].skeleton.beats) + len(pkg.modules[1].skeleton.beats)
        assert total_beats == before["beat_count"]
        # Sequences are contiguous within each module
        for mod in pkg.modules:
            for i, b in enumerate(mod.skeleton.beats):
                assert b.sequence == i

    def test_merge_modules(self):
        pkg = _make_package(module_count=3)
        original_beat_count = sum(
            len(m.skeleton.beats) for m in [pkg.modules[0], pkg.modules[1]]
        )
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.MERGE_MODULES,
            params={"module_indices": [0, 1]},
        )
        before, after = applier.apply(pkg, edit)
        assert len(pkg.modules) == 2  # 3 -> 2
        assert after["beat_count"] == original_beat_count
        # Sequences contiguous
        for i, b in enumerate(pkg.modules[0].skeleton.beats):
            assert b.sequence == i

    def test_move_entity(self):
        pkg = _make_package(module_count=2)
        entity_to_move = pkg.modules[0].skeleton.beats[0].entity_ids[0]
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.MOVE_ENTITY,
            params={
                "entity_id": entity_to_move,
                "from_module_idx": 0,
                "to_module_idx": 1,
            },
        )
        before, after = applier.apply(pkg, edit)
        assert after["beats_moved"] >= 1
        # Entity should now be in module 1
        mod1_entities = set()
        for b in pkg.modules[1].skeleton.beats:
            mod1_entities.update(b.entity_ids or [])
        assert entity_to_move in mod1_entities

    def test_set_bloom_target(self):
        pkg = _make_package(module_count=1)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.SET_MODULE_BLOOM_TARGET,
            params={"module_idx": 0, "bloom_level": "apply"},
        )
        before, after = applier.apply(pkg, edit)
        assert after["bloom_level"] == "apply"
        # All TEACH beats should be updated
        for beat in pkg.modules[0].skeleton.beats:
            if beat.type in (BeatType.TEACH, BeatType.EXAMPLE):
                assert beat.bloom_level == BloomLevel.APPLY

    def test_force_include_topic(self):
        pkg = _make_package(module_count=1)
        beat_count_before = len(pkg.modules[0].skeleton.beats)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.FORCE_INCLUDE_TOPIC,
            params={"entity_id": "e_new", "module_idx": 0},
        )
        before, after = applier.apply(pkg, edit)
        assert len(pkg.modules[0].skeleton.beats) == beat_count_before + 1
        # New beat should be TEACH with the entity
        new_beat_ids = [
            b for b in pkg.modules[0].skeleton.beats
            if "e_new" in (b.entity_ids or [])
        ]
        assert len(new_beat_ids) == 1
        assert new_beat_ids[0].type == BeatType.TEACH

    def test_force_exclude_topic(self):
        pkg = _make_package(module_count=1)
        # Identify entity in first TEACH beat (sole entity)
        target_entity = pkg.modules[0].skeleton.beats[0].entity_ids[0]
        beat_count_before = len(pkg.modules[0].skeleton.beats)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.FORCE_EXCLUDE_TOPIC,
            params={"entity_id": target_entity, "module_idx": 0},
        )
        before, after = applier.apply(pkg, edit)
        # Beat with only that entity should be removed
        assert after["beat_count"] < before["beat_count"]
        # Entity should not appear as sole entity in any remaining beat
        for beat in pkg.modules[0].skeleton.beats:
            if beat.entity_ids == [target_entity]:
                pytest.fail("Entity should have been excluded")

    def test_regenerate_module(self):
        pkg = _make_package(module_count=1)
        assert len(pkg.modules[0].skeleton.beats) > 0
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
        )
        before, after = applier.apply(pkg, edit)
        assert len(pkg.modules[0].skeleton.beats) == 0
        assert pkg.modules[0].assessment is None
        assert after["needs_regeneration"] is True

    def test_regenerate_module_beats_subset_preserves_existing_skeleton_until_merge(self):
        pkg = _make_package(module_count=1)
        original_beat_count = len(pkg.modules[0].skeleton.beats)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={
                "module_idx": 0,
                "regeneration_scope": "beats_subset",
                "target_beat_indices": [1],
            },
        )
        before, after = applier.apply(pkg, edit)
        assert len(pkg.modules[0].skeleton.beats) == original_beat_count
        assert before["regeneration_scope"] == "beats_subset"
        assert after["target_beat_indices"] == [1]

    def test_replace_beat_visual_asset(self):
        pkg = _make_package(module_count=1)
        target_beat = pkg.modules[0].skeleton.beats[0]
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.REPLACE_BEAT_VISUAL_ASSET,
            params={
                "module_idx": 0,
                "beat_id": target_beat.id,
                "document_image_asset_id": "img_001",
                "caption": "Diagramma MFA",
            },
        )

        before, after = applier.apply(pkg, edit)

        assert before["visual_assets"] == []
        assert target_beat.visual_asset_state == "manual_selected"
        assert target_beat.visual_assets[0].document_image_asset_id == "img_001"
        assert target_beat.visual_assets[0].caption == "Diagramma MFA"
        assert after["visual_assets"] == ["img_001"]

    def test_suppress_beat_visual_asset(self):
        pkg = _make_package(module_count=1)
        target_beat = pkg.modules[0].skeleton.beats[0]
        target_beat.visual_asset_state = "manual_selected"
        target_beat.visual_assets = []
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.SUPPRESS_BEAT_VISUAL_ASSET,
            params={"module_idx": 0, "beat_id": target_beat.id},
        )

        _, after = applier.apply(pkg, edit)

        assert target_beat.visual_asset_state == "manual_suppressed"
        assert target_beat.visual_assets == []
        assert after["visual_asset_state"] == "manual_suppressed"

    def test_enable_auto_beat_visual_asset(self):
        pkg = _make_package(module_count=1)
        target_beat = pkg.modules[0].skeleton.beats[0]
        target_beat.visual_asset_state = "manual_selected"
        target_beat.visual_assets = []
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.ENABLE_AUTO_BEAT_VISUAL_ASSET,
            params={"module_idx": 0, "beat_id": target_beat.id},
        )

        _, after = applier.apply(pkg, edit)

        assert target_beat.visual_asset_state == "auto_eligible"
        assert target_beat.visual_assets == []
        assert after["visual_asset_state"] == "auto_eligible"


# ── TestAuditTrail ──


class TestAuditTrail:
    """Test audit trail population and serialization."""

    def test_audit_log_populated_on_edit(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        applier = EditOperationApplier()
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
            actor="editor",
            reason="Content outdated",
        )
        before, after = applier.apply(pkg, edit)
        sm.apply_edit(edit, before=before, after=after)

        assert len(sm.audit_log) >= 1
        last_entry = sm.audit_log[-1]
        assert last_entry["operation"] == "regenerate_module"
        assert last_entry["actor"] == "editor"
        assert last_entry["reason"] == "Content outdated"

    def test_audit_log_populated_on_transition(self):
        pkg = _make_package()
        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="admin")

        assert len(sm.audit_log) == 1
        entry = sm.audit_log[0]
        assert "transition:" in entry["operation"]
        assert entry["before_snapshot"]["state"] == "draft"
        assert entry["after_snapshot"]["state"] == "review_ready"

    def test_audit_entry_serialization(self):
        entry = AuditEntry(
            operation="split_module",
            target="module:0",
            before_snapshot={"beat_count": 4},
            after_snapshot={"beat_count": 2},
            actor="admin",
            reason="Too long",
        )
        d = entry.to_dict()
        assert d["operation"] == "split_module"
        assert d["target"] == "module:0"
        assert "timestamp" in d

        restored = AuditEntry.from_dict(d)
        assert restored.operation == "split_module"
        assert restored.target == "module:0"
        assert restored.actor == "admin"
        assert restored.before_snapshot == {"beat_count": 4}
        assert restored.after_snapshot == {"beat_count": 2}
