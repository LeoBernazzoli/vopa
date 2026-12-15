"""E2E tests for V19.2 Phase 2 — WS3 (HITL Structured Edits) + WS4 (Selective Regeneration).

Covers: move_entity scoped regen, split_module isolation, approval lock,
quality regression detection, full regen fallback, edit/impact logging,
and sequential edit accumulation.
"""

from uuid import uuid4

import pytest

from vopa.v14.generation.edit_operations import EditOperationApplier
from vopa.v14.generation.impact_graph import ImpactAnalyzer
from vopa.v14.generation.review_state_machine import (
    ApprovalLockError,
    ReviewStateMachine,
)
from vopa.v14.generation.selective_regenerator import (
    ScopedRegenerationError,
    SelectiveRegenerator,
)
from vopa.v14.generation.skeleton_validator import (
    QualityVerdict,
    SkeletonValidator,
)
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import AssessmentStyle, BeatType, BloomLevel
from vopa.v14.models.review import (
    EditOperation,
    EditOperationType,
    ImpactReport,
    ReviewState,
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


SHARED_ENTITY = "shared_ent_001"


def _make_beat(
    beat_type=BeatType.TEACH,
    bloom=BloomLevel.UNDERSTAND,
    entity_ids=None,
    duration=60,
    sequence=0,
    topic="Argomento di test",
    content_text="Contenuto realistico per il beat di insegnamento",
):
    """Build a single Beat with realistic content."""
    eids = entity_ids or ["e1"]
    beat = Beat(
        id=str(uuid4()),
        sequence=sequence,
        type=beat_type,
        topic=topic,
        bloom_level=bloom,
        estimated_duration_seconds=duration,
        entity_ids=eids,
        chunk_ids=["chunk_" + str(uuid4())[:6]],
        content_points=[
            ContentPoint(
                point=content_text,
                source_chunk_id="c_src_" + str(uuid4())[:6],
                entity_ids=eids,
            )
        ],
    )
    # CHECK beats need question fields
    if beat_type == BeatType.CHECK:
        beat.question = "Qual e' il concetto principale?"
        beat.expected_answer = "La risposta corretta riguarda il concetto principale"
    return beat


def _make_objective(entity_ids=None, bloom=BloomLevel.UNDERSTAND, statement=None):
    """Build a ModuleObjective."""
    return ModuleObjective(
        id=str(uuid4()),
        statement=statement or "Comprendere il concetto fondamentale",
        bloom_level=bloom,
        entity_ids=entity_ids or ["e1"],
    )


def _make_assessment(objectives, num_questions=2):
    """Build a ModuleAssessment with questions linked to given objectives."""
    questions = []
    for i in range(num_questions):
        obj = objectives[i % len(objectives)]
        questions.append(
            AssessmentQuestion(
                id=str(uuid4()),
                bloom_level=obj.bloom_level,
                objective_id=obj.id,
                question_text=f"Domanda di valutazione numero {i + 1}",
                evaluation={
                    "correct_answer_key_points": ["punto chiave"],
                    "acceptable_variations": ["variazione accettabile"],
                    "common_wrong_answers": ["errore comune"],
                },
            )
        )
    return ModuleAssessment(
        type=AssessmentStyle.MIXED,
        passing_score=0.7,
        questions=questions,
    )


def _build_e2e_package():
    """Build a realistic CoursePackage with 3 modules.

    Module 0: entities [m0_e1, m0_e2, shared_ent_001]
      - 5 beats: HOOK, TEACH(m0_e1), TEACH(shared_ent_001), CHECK, RECAP
      - 3 objectives, 2 assessment questions

    Module 1: entities [m1_e1, m1_e2, shared_ent_001]
      - 4 beats: HOOK, TEACH(m1_e1), CHECK, RECAP
      - 2 objectives, 2 assessment questions

    Module 2: entities [m2_e1, m2_e2]
      - 4 beats: HOOK, TEACH(m2_e1), CHECK, RECAP
      - 2 objectives, 2 assessment questions

    shared_ent_001 is in modules 0 and 1 (cross-module shared entity).
    """
    modules = []

    # ── Module 0 ──
    m0_entities = ["m0_e1", "m0_e2", SHARED_ENTITY]
    m0_objs = [
        _make_objective(entity_ids=["m0_e1"], statement="Comprendere la procedura iniziale"),
        _make_objective(entity_ids=["m0_e2"], statement="Applicare le norme di sicurezza base"),
        _make_objective(
            entity_ids=[SHARED_ENTITY],
            statement="Descrivere il processo condiviso tra reparti",
        ),
    ]
    m0_beats = [
        _make_beat(
            beat_type=BeatType.HOOK,
            entity_ids=m0_entities,
            sequence=0,
            topic="Introduzione al modulo",
            content_text="Perche' e' importante conoscere queste procedure",
        ),
        _make_beat(
            beat_type=BeatType.TEACH,
            entity_ids=["m0_e1"],
            sequence=1,
            topic="Procedura iniziale",
            content_text="La procedura iniziale prevede tre fasi principali",
        ),
        _make_beat(
            beat_type=BeatType.TEACH,
            entity_ids=[SHARED_ENTITY],
            sequence=2,
            topic="Processo condiviso",
            content_text="Il processo condiviso tra reparti richiede coordinamento",
        ),
        _make_beat(
            beat_type=BeatType.CHECK,
            entity_ids=["m0_e1"],
            sequence=3,
            topic="Verifica procedura",
        ),
        _make_beat(
            beat_type=BeatType.RECAP,
            entity_ids=m0_entities,
            sequence=4,
            topic="Riepilogo modulo 1",
            content_text="Riassumiamo i punti chiave del modulo",
        ),
    ]
    m0 = CourseModule(
        id=str(uuid4()),
        sequence_order=0,
        title="Introduzione alle Procedure Operative",
        objectives=m0_objs,
        skeleton=ConversationSkeleton(beats=m0_beats),
        assessment=_make_assessment(m0_objs, num_questions=2),
        estimated_duration_minutes=10,
    )
    modules.append(m0)

    # ── Module 1 ──
    m1_entities = ["m1_e1", "m1_e2", SHARED_ENTITY]
    m1_objs = [
        _make_objective(entity_ids=["m1_e1"], statement="Identificare i rischi principali"),
        _make_objective(
            entity_ids=[SHARED_ENTITY],
            statement="Applicare il processo condiviso nel contesto operativo",
        ),
    ]
    m1_beats = [
        _make_beat(
            beat_type=BeatType.HOOK,
            entity_ids=m1_entities,
            sequence=0,
            topic="Scenario di rischio",
            content_text="Immagina di trovarti in una situazione critica",
        ),
        _make_beat(
            beat_type=BeatType.TEACH,
            entity_ids=["m1_e1"],
            sequence=1,
            topic="Rischi principali",
            content_text="I rischi principali includono esposizione chimica e rumore",
        ),
        _make_beat(
            beat_type=BeatType.CHECK,
            entity_ids=["m1_e1"],
            sequence=2,
            topic="Verifica rischi",
        ),
        _make_beat(
            beat_type=BeatType.RECAP,
            entity_ids=m1_entities,
            sequence=3,
            topic="Riepilogo rischi",
            content_text="Oggi abbiamo coperto i rischi e il processo condiviso",
        ),
    ]
    m1 = CourseModule(
        id=str(uuid4()),
        sequence_order=1,
        title="Gestione dei Rischi Operativi",
        objectives=m1_objs,
        skeleton=ConversationSkeleton(beats=m1_beats),
        assessment=_make_assessment(m1_objs, num_questions=2),
        estimated_duration_minutes=8,
    )
    modules.append(m1)

    # ── Module 2 ──
    m2_entities = ["m2_e1", "m2_e2"]
    m2_objs = [
        _make_objective(
            entity_ids=["m2_e1"],
            statement="Comprendere il sistema di monitoraggio qualita'",
        ),
        _make_objective(
            entity_ids=["m2_e2"],
            statement="Descrivere i protocolli di ispezione",
        ),
    ]
    m2_beats = [
        _make_beat(
            beat_type=BeatType.HOOK,
            entity_ids=m2_entities,
            sequence=0,
            topic="Importanza della qualita'",
            content_text="La qualita' e' il pilastro fondamentale della produzione",
        ),
        _make_beat(
            beat_type=BeatType.TEACH,
            entity_ids=["m2_e1"],
            sequence=1,
            topic="Sistema di monitoraggio",
            content_text="Il sistema di monitoraggio prevede controlli periodici",
        ),
        _make_beat(
            beat_type=BeatType.CHECK,
            entity_ids=["m2_e1"],
            sequence=2,
            topic="Verifica monitoraggio",
        ),
        _make_beat(
            beat_type=BeatType.RECAP,
            entity_ids=m2_entities,
            sequence=3,
            topic="Riepilogo qualita'",
            content_text="Abbiamo visto il sistema di monitoraggio e i protocolli",
        ),
    ]
    m2 = CourseModule(
        id=str(uuid4()),
        sequence_order=2,
        title="Controllo Qualita' e Ispezioni",
        objectives=m2_objs,
        skeleton=ConversationSkeleton(beats=m2_beats),
        assessment=_make_assessment(m2_objs, num_questions=2),
        estimated_duration_minutes=8,
    )
    modules.append(m2)

    return CoursePackage(
        modules=modules,
        metadata=RuntimeMetadata(
            title="Corso di Formazione Operativa",
            total_modules=3,
            estimated_duration_minutes=26,
        ),
    )


def _build_config():
    """Build a minimal CourseConfig for regeneration tests."""
    return CourseConfig(
        title="Corso di Formazione Operativa",
        language="it",
    )


# ── TestPhase2E2E ──


class TestPhase2E2E:
    """End-to-end tests for WS3 (Structured Edits) + WS4 (Selective Regeneration)."""

    def test_move_entity_scoped_regen_pass_quality_gate(self):
        """Edit: move entity from module 0 to module 1, verify scoped impact."""
        pkg = _build_e2e_package()

        # Pick the shared entity from module 0's TEACH beat (beat index 2)
        entity_to_move = SHARED_ENTITY

        # Confirm entity exists in module 0 before edit
        m0_entities_before = set()
        for b in pkg.modules[0].skeleton.beats:
            m0_entities_before.update(b.entity_ids or [])
        assert entity_to_move in m0_entities_before

        edit = EditOperation(
            operation=EditOperationType.MOVE_ENTITY,
            params={
                "entity_id": entity_to_move,
                "from_module_idx": 0,
                "to_module_idx": 1,
            },
            actor="test",
            reason="Balance modules",
        )

        # Apply edit
        applier = EditOperationApplier()
        before, after = applier.apply(pkg, edit)

        # Impact analysis (on the post-edit package)
        analyzer = ImpactAnalyzer()
        impact = analyzer.analyze(pkg, edit)

        assert 0 in impact.impacted_modules
        assert 1 in impact.impacted_modules
        assert 2 not in impact.impacted_modules  # Module 2 unaffected
        assert impact.safe_to_regenerate_scoped

        # Verify the entity moved: no beat in module 0 should have it as sole entity
        # (HOOK/RECAP may still reference it in their multi-entity lists)
        m0_teach_entities = set()
        for b in pkg.modules[0].skeleton.beats:
            if b.type == BeatType.TEACH:
                m0_teach_entities.update(b.entity_ids or [])
        assert entity_to_move not in m0_teach_entities

        # Entity should be in module 1
        m1_entities = set()
        for b in pkg.modules[1].skeleton.beats:
            m1_entities.update(b.entity_ids or [])
        assert entity_to_move in m1_entities

    def test_split_module_no_change_on_unimpacted(self):
        """Split module 0, verify modules 1 and 2 are untouched."""
        pkg = _build_e2e_package()

        # Snapshot module 1 and 2 IDs and titles
        mod1_id = pkg.modules[1].id
        mod1_title = pkg.modules[1].title
        mod2_id = pkg.modules[2].id
        mod2_title = pkg.modules[2].title

        edit = EditOperation(
            operation=EditOperationType.SPLIT_MODULE,
            params={"module_idx": 0, "split_after_beat_idx": 1},
            actor="test",
        )

        applier = EditOperationApplier()
        applier.apply(pkg, edit)

        # Now we have 4 modules. The original modules 1 and 2 are now at indices 2 and 3
        assert len(pkg.modules) == 4
        assert pkg.modules[2].id == mod1_id
        assert pkg.modules[2].title == mod1_title
        assert pkg.modules[3].id == mod2_id
        assert pkg.modules[3].title == mod2_title

        # Verify the split modules have correct partial beat sets
        split_a_beats = len(pkg.modules[0].skeleton.beats)
        split_b_beats = len(pkg.modules[1].skeleton.beats)
        assert split_a_beats == 2  # beats 0 and 1 (HOOK + TEACH)
        assert split_b_beats == 3  # beats 2, 3, 4 (TEACH + CHECK + RECAP)

    def test_approve_lock_blocks_edits(self):
        """Approved package rejects edits until unlocked."""
        pkg = _build_e2e_package()

        sm = ReviewStateMachine(pkg)
        sm.submit_for_review(actor="test")
        sm.approve(actor="test")

        assert sm.state == ReviewState.APPROVED

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
            actor="test",
        )

        with pytest.raises(ApprovalLockError):
            sm.apply_edit(edit, {}, {})

        # Unlock, then edit succeeds
        sm.unlock(actor="test", reason="Need changes")
        assert sm.state == ReviewState.DRAFT

        applier = EditOperationApplier()
        before, after = applier.apply(pkg, edit)
        sm.apply_edit(edit, before, after)
        assert sm.state == ReviewState.DRAFT

    def test_quality_regression_after_edit_routes_to_review(self):
        """Edit that removes all beats triggers quality gate block."""
        pkg = _build_e2e_package()

        # Force exclude ALL entities from module 0, leaving it empty
        if pkg.modules[0].skeleton:
            all_entity_ids = set()
            for b in pkg.modules[0].skeleton.beats:
                all_entity_ids.update(b.entity_ids or [])

            applier = EditOperationApplier()
            for eid in all_entity_ids:
                edit = EditOperation(
                    operation=EditOperationType.FORCE_EXCLUDE_TOPIC,
                    params={"entity_id": eid, "module_idx": 0},
                    actor="test",
                )
                applier.apply(pkg, edit)

        # Now module 0 should have empty or near-empty beats
        remaining_beats = len(pkg.modules[0].skeleton.beats) if pkg.modules[0].skeleton else 0
        assert remaining_beats == 0, (
            f"Expected 0 beats after excluding all entities, got {remaining_beats}"
        )

        # Validate — should produce violations
        result = SkeletonValidator().validate(pkg)

        # Should either be REPAIR or FAIL (critical: EMPTY_BEATS or NO_TEACH_BEAT)
        assert result.verdict in (QualityVerdict.REPAIR, QualityVerdict.FAIL)

        # Check blocking violations exist
        classified = SkeletonValidator.classify_violations(result.violations)
        has_issues = len(classified["blocking"]) > 0 or any(
            v.severity in ("critical", "error") for v in result.violations
        )
        assert has_issues

    def test_full_regen_fallback_tracked(self):
        """Full regeneration fallback is tracked in regen_log."""
        from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase

        pkg = _build_e2e_package()
        config = _build_config()

        ckb = CompanyKnowledgeBase()
        regenerator = SelectiveRegenerator(ckb)

        # Create an impact report that says scoped is NOT safe
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
        )

        unsafe_impact = ImpactReport(
            operation=edit,
            impacted_modules=[0],
            safe_to_regenerate_scoped=False,
            reason="Test: forced unsafe",
        )

        with pytest.raises(ScopedRegenerationError):
            regenerator.regenerate_scoped(pkg, unsafe_impact, config)

        # Now use full fallback
        result = regenerator.regenerate_full(pkg, config)

        assert "regen_log" in result.generation_metadata
        regen_log = result.generation_metadata["regen_log"]
        assert regen_log["fallback_to_full"] is True
        assert len(regen_log["regenerated_modules"]) > 0

    def test_edit_log_and_impact_log_populated(self):
        """After edit + impact analysis, both logs are in metadata."""
        pkg = _build_e2e_package()

        edit = EditOperation(
            operation=EditOperationType.SET_MODULE_BLOOM_TARGET,
            params={"module_idx": 1, "bloom_level": "apply"},
            actor="admin",
            reason="Increase difficulty",
        )

        sm = ReviewStateMachine(pkg)
        applier = EditOperationApplier()
        before, after = applier.apply(pkg, edit)
        sm.apply_edit(edit, before, after)

        analyzer = ImpactAnalyzer()
        impact = analyzer.analyze(pkg, edit)

        # Store impact manually (normally pipeline does this)
        pkg.generation_metadata.setdefault("impact_log", [])
        pkg.generation_metadata["impact_log"].append(
            {
                "operation": edit.operation.value,
                "impacted_modules": impact.impacted_modules,
            }
        )

        review_meta = pkg.generation_metadata["review"]
        assert len(review_meta["edit_log"]) == 1
        assert review_meta["edit_log"][0]["operation"] == "set_module_bloom_target"
        assert len(review_meta["audit_log"]) >= 1
        assert len(pkg.generation_metadata["impact_log"]) == 1
        assert pkg.generation_metadata["impact_log"][0]["impacted_modules"] == [1]

    def test_multiple_edits_sequential(self):
        """Multiple sequential edits accumulate in edit_log and audit_log."""
        pkg = _build_e2e_package()
        sm = ReviewStateMachine(pkg)
        applier = EditOperationApplier()

        # Edit 1: set bloom
        edit1 = EditOperation(
            operation=EditOperationType.SET_MODULE_BLOOM_TARGET,
            params={"module_idx": 0, "bloom_level": "apply"},
            actor="admin",
        )
        b1, a1 = applier.apply(pkg, edit1)
        sm.apply_edit(edit1, b1, a1)

        # Edit 2: force include
        edit2 = EditOperation(
            operation=EditOperationType.FORCE_INCLUDE_TOPIC,
            params={"entity_id": "new_entity", "module_idx": 1},
            actor="admin",
        )
        b2, a2 = applier.apply(pkg, edit2)
        sm.apply_edit(edit2, b2, a2)

        assert len(sm.edit_log) == 2
        assert sm.edit_log[0]["operation"] == "set_module_bloom_target"
        assert sm.edit_log[1]["operation"] == "force_include_topic"
        assert len(sm.audit_log) >= 2
        assert sm.state == ReviewState.DRAFT
