"""Tests for SelectiveRegenerator — scoped and full regeneration."""

from copy import deepcopy
from uuid import uuid4

import pytest

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.assessment_identity import assign_stable_assessment_question_ids
from vopa.v14.generation.beat_identity import assign_stable_beat_ids
from vopa.v14.generation.selective_regenerator import (
    ScopedRegenerationError,
    SelectiveRegenerator,
)
from vopa.v14.models.admin import AdminInstructions
from vopa.v14.models.ckb import Chunk, Entity, EntitySource
from vopa.v14.models.config import CourseConfig
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
    EntityType,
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
    VisualAssetRef,
)

# ── Helpers ──


def _beat(entity_ids=None, beat_type=BeatType.TEACH, sequence=0, beat_id=None):
    return Beat(
        id=beat_id or str(uuid4()),
        sequence=sequence,
        type=beat_type,
        topic="topic",
        bloom_level=BloomLevel.UNDERSTAND,
        estimated_duration_seconds=60,
        entity_ids=entity_ids or ["e1"],
        content_points=[ContentPoint(point="A content point here")],
    )


def _objective(entity_ids=None, obj_id=None):
    return ModuleObjective(
        id=obj_id or str(uuid4()),
        statement="Learn the thing",
        bloom_level=BloomLevel.UNDERSTAND,
        entity_ids=entity_ids or ["e1"],
    )


def _question(objective_id):
    return AssessmentQuestion(
        bloom_level=BloomLevel.UNDERSTAND,
        objective_id=objective_id,
        question_text="What is the thing?",
        evaluation={
            "correct_answer_key_points": ["key"],
            "acceptable_variations": [],
            "common_wrong_answers": [],
        },
    )


def _module(entity_id="e1", title="Module"):
    """Create a well-formed module for testing."""
    obj_id = str(uuid4())
    obj = _objective(entity_ids=[entity_id], obj_id=obj_id)
    beats = [
        _beat(entity_ids=[entity_id], beat_type=BeatType.TEACH, sequence=0),
        _beat(entity_ids=[entity_id], beat_type=BeatType.CHECK, sequence=1),
    ]
    q = _question(objective_id=obj_id)
    mod = CourseModule(
        title=title,
        estimated_duration_minutes=10,
        objectives=[obj],
        skeleton=ConversationSkeleton(beats=beats),
        assessment=ModuleAssessment(
            type=AssessmentStyle.MIXED,
            passing_score=0.7,
            questions=[q],
        ),
    )
    return mod


def _package(modules):
    return CoursePackage(
        metadata=RuntimeMetadata(title="Test Course", total_modules=len(modules)),
        modules=modules,
    )


def _make_impact(edit, impacted_modules, safe=True, reason="test"):
    return ImpactReport(
        operation=edit,
        impacted_modules=impacted_modules,
        impacted_objectives=[],
        impacted_beats=[],
        impacted_assessment=[],
        safe_to_regenerate_scoped=safe,
        reason=reason,
    )


def _seed_ckb(ckb: CompanyKnowledgeBase, *entity_ids: str) -> None:
    for index, entity_id in enumerate(entity_ids):
        entity = ckb.add_entity(
            Entity(
                id=entity_id,
                canonical_name=f"Entity {entity_id.upper()}",
                entity_type=EntityType.CONCEPT,
                definition=f"Definition for {entity_id}",
                sources=[EntitySource(document_id="doc-1")],
            )
        )
        ckb.add_chunk(
            Chunk(
                id=f"chk-{index}",
                document_id="doc-1",
                content=f"Chunk content for {entity.canonical_name}",
                entity_ids=[entity.id],
            )
        )


class CaptureRegenerationLLM:
    def __init__(self):
        self.prompts: dict[str, list[str]] = {
            "blueprint_objectives": [],
            "blueprint_transition": [],
            "skeleton": [],
            "assessment": [],
        }

    def generate(self, system_prompt, user_prompt, max_tokens=4096, temperature=0.3):
        system_lower = system_prompt.lower()
        if "transizione" in system_lower:
            self.prompts["blueprint_transition"].append(user_prompt)
            return "Ora passiamo al focus aggiornato del modulo."
        if "domanda di valutazione" in system_lower or "question" in system_lower:
            self.prompts["assessment"].append(user_prompt)
            return "Come valuteresti questo concetto in un caso reale?"
        return "Generated response"

    def generate_json(self, system_prompt, user_prompt, max_tokens=4096, temperature=0.1):
        system_lower = system_prompt.lower()
        if "obiettivi di apprendimento" in system_lower:
            self.prompts["blueprint_objectives"].append(user_prompt)
            return [{"statement": "Analizzare il concetto aggiornato", "entity_id_index": 0}]
        if "contenuti didattici" in system_lower:
            self.prompts["skeleton"].append(user_prompt)
            return {
                "hook": "Apertura aggiornata",
                "teach_Entity E1": "Spiegazione aggiornata del concetto.",
                "example_Entity E1": "Esempio operativo aggiornato.",
            }
        if "misconcezioni" in system_lower:
            self.prompts["skeleton"].append(user_prompt)
            return []
        if "punti chiave semantici" in system_lower:
            self.prompts["assessment"].append(user_prompt)
            return {
                "key_points": ["concetto chiave verificabile", "applicazione nel contesto reale"]
            }
        if "risposte errate" in system_lower:
            self.prompts["assessment"].append(user_prompt)
            return [
                {
                    "pattern": "Errore comune",
                    "misconception_type": "terminology_confusion",
                    "correction_hint": "Correggi il focus.",
                }
            ]
        if "indicatori" in system_lower:
            self.prompts["assessment"].append(user_prompt)
            return {"indicators": ["Indicatore 1", "Indicatore 2"], "minimum_for_pass": 1}
        return {}


# ── TestSelectiveRegenerator ──


class TestSelectiveRegenerator:
    """Selective regeneration with scoped and full fallback."""

    def setup_method(self):
        self.ckb = CompanyKnowledgeBase()
        self.config = CourseConfig(title="Test Course")
        self.regen = SelectiveRegenerator(self.ckb)

    def test_scoped_regen_preserves_unimpacted(self):
        """Modules NOT in impact list are byte-identical."""
        mod0 = _module("e1", "Mod 0")
        mod1 = _module("e2", "Mod 1")
        mod2 = _module("e3", "Mod 2")
        pkg = _package([mod0, mod1, mod2])

        # Only module 1 is impacted
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 1},
        )
        impact = _make_impact(edit, impacted_modules=[1])

        result = self.regen.regenerate_scoped(pkg, impact, self.config)

        # Module 0 and 2 should be preserved (same ID)
        assert result.modules[0].id == mod0.id
        assert result.modules[2].id == mod2.id
        # Titles preserved
        assert result.modules[0].title == "Mod 0"
        assert result.modules[2].title == "Mod 2"

    def test_scoped_regen_regenerates_impacted(self):
        """Modules in impact list get regenerated (new skeleton content)."""
        mod0 = _module("e1", "Mod 0")
        mod1 = _module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        original_mod1_beat_ids = [b.id for b in mod1.skeleton.beats]

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 1},
        )
        impact = _make_impact(edit, impacted_modules=[1])

        result = self.regen.regenerate_scoped(pkg, impact, self.config)

        # Module 1 was regenerated — it keeps same module ID
        assert result.modules[1].id == mod1.id
        # But the skeleton should be new (different beat IDs since regeneration
        # creates new beats with new UUIDs)
        new_beat_ids = [b.id for b in result.modules[1].skeleton.beats]
        assert set(new_beat_ids).isdisjoint(original_mod1_beat_ids)
        # The regenerated module has beats (skeleton_generator template fallback)
        assert len(result.modules[1].skeleton.beats) > 0

    def test_regen_log_populated(self):
        """generation_metadata has regen_log with correct lists."""
        mod0 = _module("e1", "Mod 0")
        mod1 = _module("e2", "Mod 1")
        mod2 = _module("e3", "Mod 2")
        pkg = _package([mod0, mod1, mod2])

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 1},
        )
        impact = _make_impact(edit, impacted_modules=[1])

        result = self.regen.regenerate_scoped(pkg, impact, self.config)
        regen_log = result.generation_metadata.get("regen_log")
        assert regen_log is not None
        assert 1 in regen_log["impacted_modules"]
        assert 0 in regen_log["preserved_modules"]
        assert 2 in regen_log["preserved_modules"]
        assert 1 in regen_log["regenerated_modules"]
        assert regen_log["fallback_to_full"] is False

    def test_reconcile_visual_assets_preserves_manual_state_for_same_beat_identity(self):
        original = _module("e1", "Modulo visuale")
        assign_stable_beat_ids(original)
        original.skeleton.beats[0].visual_asset_state = "manual_selected"
        original.skeleton.beats[0].visual_assets = [
            VisualAssetRef(document_image_asset_id="img_manual")
        ]

        regenerated = deepcopy(original)

        merged, warnings = self.regen._reconcile_visual_assets(
            original_module=original,
            regenerated_module=regenerated,
        )

        assert warnings == []
        assert merged.skeleton.beats[0].visual_asset_state == "manual_selected"
        assert merged.skeleton.beats[0].visual_assets[0].document_image_asset_id == "img_manual"

    def test_reconcile_visual_assets_emits_structured_warning_when_identity_changes(self):
        original = _module("e1", "Modulo visuale")
        assign_stable_beat_ids(original)
        original.skeleton.beats[0].visual_asset_state = "manual_selected"
        original.skeleton.beats[0].visual_assets = [
            VisualAssetRef(document_image_asset_id="img_manual")
        ]

        regenerated = deepcopy(original)
        regenerated.skeleton.beats[0].topic = "Tema rigenerato"

        merged, warnings = self.regen._reconcile_visual_assets(
            original_module=original,
            regenerated_module=regenerated,
        )

        assert merged.skeleton.beats[0].visual_assets == []
        assert warnings == [
            {
                "type": "manual_state_dropped",
                "module_id": merged.id,
                "old_beat_id": original.skeleton.beats[0].id,
                "reason": "beat_identity_changed",
                "dropped_asset_document_image_asset_id": "img_manual",
            }
        ]

    def test_merge_regenerated_module_preserves_assessment_speaker_notes_for_stable_identity(self):
        original = _module("e1", "Modulo assessment")
        original.id = "mod_assessment"
        assign_stable_assessment_question_ids(original)
        original.assessment.questions[0].speaker_notes_md = "Cue domanda"

        regenerated = deepcopy(original)
        regenerated.assessment.questions[0].speaker_notes_md = None

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0, "regeneration_scope": "full_module"},
        )

        merged = self.regen._merge_regenerated_module(
            original_module=original,
            regenerated=regenerated,
            edit=edit,
        )

        assert merged.assessment.questions[0].speaker_notes_md == "Cue domanda"

    def test_beats_subset_only_replaces_targeted_beats(self, monkeypatch):
        mod0 = _module("e1", "Mod 0")
        pkg = _package([mod0])

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={
                "module_idx": 0,
                "regeneration_scope": "beats_subset",
                "target_beat_indices": [1],
                "rewrite_mode": "simplify",
                "preserve": ["assessment"],
                "retrieval_scope": "module_plus_neighbors",
            },
        )
        impact = _make_impact(edit, impacted_modules=[0])

        generated = deepcopy(mod0)
        generated.skeleton.beats[0].topic = "beat-0-originale"
        generated.skeleton.beats[1].topic = "beat-1-rigenerato"

        monkeypatch.setattr(
            self.regen.skeleton_generator,
            "generate_module",
            lambda *args, **kwargs: deepcopy(generated),
        )
        monkeypatch.setattr(
            self.regen.assessment_generator,
            "generate",
            lambda *args, **kwargs: ModuleAssessment(
                type=AssessmentStyle.MIXED,
                passing_score=0.7,
                questions=[],
            ),
        )

        original_first_topic = mod0.skeleton.beats[0].topic
        original_second_topic = mod0.skeleton.beats[1].topic
        original_assessment = deepcopy(mod0.assessment)

        result = self.regen.regenerate_scoped(
            pkg,
            impact,
            self.config,
            edit=edit,
            original_package=deepcopy(pkg),
        )

        assert result.modules[0].skeleton.beats[0].topic == original_first_topic
        assert result.modules[0].skeleton.beats[1].topic != original_second_topic
        assert result.modules[0].skeleton.beats[1].topic == "beat-1-rigenerato"
        assert result.modules[0].assessment.questions == original_assessment.questions

    def test_beats_subset_scope_pushes_contract_into_skeleton_prompts(self):
        ckb = CompanyKnowledgeBase()
        _seed_ckb(ckb, "e1", "e2")
        llm = CaptureRegenerationLLM()
        regen = SelectiveRegenerator(ckb, llm=llm)
        config = CourseConfig(
            title="Test Course",
            admin_instructions=AdminInstructions(
                regeneration_contract={
                    "regeneration_scope": "beats_subset",
                    "target_beat_indices": [1],
                    "rewrite_mode": "simplify",
                    "preserve": ["assessment"],
                    "target_bloom_level": "analyze",
                    "retrieval_scope": "module_plus_neighbors",
                    "instructions": "Rigenera solo il beat centrale in modo piu operativo",
                    "reason": "Beat refresh",
                }
            ),
        )
        mod0 = _module("e1", "Mod 0")
        mod1 = _module("e2", "Mod 1")
        pkg = _package([mod0, mod1])
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={
                "module_idx": 0,
                "regeneration_scope": "beats_subset",
                "target_beat_indices": [1],
                "rewrite_mode": "simplify",
                "preserve": ["assessment"],
                "target_bloom_level": "analyze",
                "retrieval_scope": "module_plus_neighbors",
                "instructions": "Rigenera solo il beat centrale in modo piu operativo",
                "reason": "Beat refresh",
            },
        )
        impact = _make_impact(edit, impacted_modules=[0])

        regen.regenerate_scoped(pkg, impact, config, edit=edit, original_package=deepcopy(pkg))

        joined = "\n".join(llm.prompts["skeleton"])
        assert "prompt_target: skeleton_content_points" in joined
        assert "regeneration_scope: beats_subset" in joined
        assert "target_beat_indices: [1]" in joined
        assert "rewrite_mode: simplify" in joined
        assert "target_bloom_level: analyze" in joined
        assert "retrieval_scope: module_plus_neighbors" in joined
        assert "instructions: Rigenera solo il beat centrale in modo piu operativo" in joined
        assert llm.prompts["assessment"] == []

    def test_assessment_context_scope_pushes_contract_only_into_assessment_prompts(self):
        ckb = CompanyKnowledgeBase()
        _seed_ckb(ckb, "e1")
        llm = CaptureRegenerationLLM()
        regen = SelectiveRegenerator(ckb, llm=llm)
        config = CourseConfig(
            title="Test Course",
            admin_instructions=AdminInstructions(
                regeneration_contract={
                    "regeneration_scope": "assessment_context",
                    "rewrite_mode": "deepen",
                    "preserve": ["title", "objectives"],
                    "target_bloom_level": "evaluate",
                    "retrieval_scope": "project_context",
                    "instructions": "Rendi l'assessment piu diagnostico",
                    "reason": "Assessment refresh",
                }
            ),
        )
        mod0 = _module("e1", "Mod 0")
        pkg = _package([mod0])
        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={
                "module_idx": 0,
                "regeneration_scope": "assessment_context",
                "rewrite_mode": "deepen",
                "preserve": ["title", "objectives"],
                "target_bloom_level": "evaluate",
                "retrieval_scope": "project_context",
                "instructions": "Rendi l'assessment piu diagnostico",
                "reason": "Assessment refresh",
            },
        )
        impact = _make_impact(edit, impacted_modules=[0])

        regen.regenerate_scoped(pkg, impact, config, edit=edit, original_package=deepcopy(pkg))

        joined = "\n".join(llm.prompts["assessment"])
        assert "prompt_target: assessment_question" in joined
        assert "regeneration_scope: assessment_context" in joined
        assert "rewrite_mode: deepen" in joined
        assert "target_bloom_level: evaluate" in joined
        assert "retrieval_scope: project_context" in joined
        assert "preserve: ['title', 'objectives']" in joined
        assert "instructions: Rendi l'assessment piu diagnostico" in joined
        assert not any(
            "prompt_target: skeleton_content_points" in prompt for prompt in llm.prompts["skeleton"]
        )

    def test_unsafe_scoped_raises_error(self):
        """safe_to_regenerate_scoped=False raises ScopedRegenerationError."""
        mod0 = _module("e1", "Mod 0")
        pkg = _package([mod0])

        edit = EditOperation(
            operation=EditOperationType.REGENERATE_MODULE,
            params={"module_idx": 0},
        )
        impact = _make_impact(edit, impacted_modules=[0], safe=False, reason="unsafe")

        with pytest.raises(ScopedRegenerationError, match="unsafe"):
            self.regen.regenerate_scoped(pkg, impact, self.config)

    def test_full_regen_fallback(self):
        """All modules regenerated, fallback_to_full=True."""
        mod0 = _module("e1", "Mod 0")
        mod1 = _module("e2", "Mod 1")
        pkg = _package([mod0, mod1])

        result = self.regen.regenerate_full(pkg, self.config)

        regen_log = result.generation_metadata.get("regen_log")
        assert regen_log is not None
        assert regen_log["fallback_to_full"] is True
        assert set(regen_log["impacted_modules"]) == {0, 1}
        # Both regenerated (or preserved if error — but with template fallback both should succeed)
        assert len(regen_log["regenerated_modules"]) + len(regen_log["preserved_modules"]) == 2
        # Module IDs preserved
        assert result.modules[0].id == mod0.id
        assert result.modules[1].id == mod1.id
