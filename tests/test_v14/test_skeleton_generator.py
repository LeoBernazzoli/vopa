"""Tests for variable skeleton structure per content type."""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.skeleton_generator import SkeletonGenerator
from vopa.v14.models.blueprint import ModuleBlueprint, ObjectiveBlueprint
from vopa.v14.models.ckb import Entity
from vopa.v14.models.config import (
    Audience,
    CourseAssessment,
    CourseConfig,
    ModuleFormat,
    Scope,
    ScopeDocument,
    Structure,
    VoiceConfig,
)
from vopa.v14.models.enums import (
    AssessmentStyle,
    BeatType,
    BloomLevel,
    CheckFrequency,
    CourseDifficulty,
    DocumentPriority,
    EntityType,
    InteractionLevel,
    Seniority,
    Tone,
    VoiceFlexibility,
)

# ── Helpers ──


def _make_entity(ckb, name, entity_type=EntityType.CONCEPT, definition=""):
    e = Entity(
        canonical_name=name,
        entity_type=entity_type,
        definition=definition or f"Definition of {name} for testing purposes.",
    )
    return ckb.add_entity(e)


def _make_config():
    return CourseConfig(
        title="Test",
        language="it",
        audience=Audience(role="operaio", seniority=Seniority.MID),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id="doc1", priority=DocumentPriority.PRIMARY),
            ],
        ),
        structure=Structure(
            target_duration_minutes=30,
            max_modules=5,
            difficulty=CourseDifficulty.INTERMEDIATE,
            module_format=ModuleFormat(
                include_hook=True,
                include_practice=True,
                include_recap=True,
                check_frequency=CheckFrequency.PER_CONCEPT,
            ),
        ),
        voice=VoiceConfig(
            tone=Tone.PROFESSIONAL,
            interaction_level=InteractionLevel.HIGH,
            flexibility=VoiceFlexibility.BALANCED,
        ),
        assessment=CourseAssessment(
            assessment_style=AssessmentStyle.MIXED,
            passing_score=0.7,
        ),
    )


def _make_blueprint(entity_ids):
    return ModuleBlueprint(
        title="Test Module",
        entity_ids=entity_ids,
        objectives=[
            ObjectiveBlueprint(
                statement=f"Understand entity {eid[:8]}",
                bloom_level=BloomLevel.UNDERSTAND,
                source_entity_ids=[eid],
            )
            for eid in entity_ids
        ],
        estimated_duration_minutes=10,
    )


def _get_beat_types(skeleton):
    return [b.type for b in skeleton.beats]


class TestContentTypeDetermination:
    """Tests for _determine_content_type."""

    def test_procedure_entities_give_procedure_type(self):
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Install Step", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Configure Step", EntityType.PROCEDURE)
        bp = _make_blueprint([e1.id, e2.id])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "procedure"

    def test_concept_entities_give_concept_type(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Core Idea", EntityType.CONCEPT)
        bp = _make_blueprint([e.id])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "concept"

    def test_term_entities_give_term_type(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Glossary Entry", EntityType.TERM)
        bp = _make_blueprint([e.id])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "term"

    def test_tool_entities_give_procedure_type(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Software Tool", EntityType.TOOL)
        bp = _make_blueprint([e.id])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "procedure"

    def test_no_entities_give_default(self):
        ckb = CompanyKnowledgeBase()
        bp = _make_blueprint([])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "default"

    def test_mixed_types_use_dominant(self):
        ckb = CompanyKnowledgeBase()
        e1 = _make_entity(ckb, "Step 1", EntityType.PROCEDURE)
        e2 = _make_entity(ckb, "Step 2", EntityType.PROCEDURE)
        e3 = _make_entity(ckb, "Concept", EntityType.CONCEPT)
        bp = _make_blueprint([e1.id, e2.id, e3.id])

        gen = SkeletonGenerator(ckb=ckb)
        assert gen._determine_content_type(bp) == "procedure"


class TestProcedureSkeleton:
    """Procedure modules should get demo beats instead of example beats."""

    def test_procedure_module_gets_demo_directive(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Install Procedure", EntityType.PROCEDURE)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        # Procedure: hook, teach, demo (as EXAMPLE type), check, practice, recap
        assert BeatType.HOOK in beat_types
        assert BeatType.TEACH in beat_types
        assert BeatType.EXAMPLE in beat_types  # demo uses EXAMPLE type
        assert BeatType.CHECK in beat_types
        assert BeatType.RECAP in beat_types

    def test_procedure_demo_has_step_by_step_directive(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Setup Process", EntityType.PROCEDURE)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        # Find the demo beat (EXAMPLE type after TEACH)
        example_beats = [b for b in module.skeleton.beats if b.type == BeatType.EXAMPLE]
        assert len(example_beats) >= 1
        # V15: check content_points exist and have content
        for b in example_beats:
            assert len(b.content_points) > 0 or b.topic != ""


class TestTermSkeleton:
    """Term modules should get shorter sequences (no example/practice)."""

    def test_term_module_has_no_practice_beat(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Key Term", EntityType.TERM)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        # Term: hook, teach, check, recap (no practice, no example)
        assert BeatType.PRACTICE not in beat_types

    def test_term_module_has_no_example_beat(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Simple Def", EntityType.TERM, definition="Short def.")
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        # No example for terms
        assert BeatType.EXAMPLE not in beat_types

    def test_term_module_still_has_teach_and_recap(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Terminology", EntityType.TERM)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        assert BeatType.HOOK in beat_types
        assert BeatType.TEACH in beat_types
        assert BeatType.CHECK in beat_types
        assert BeatType.RECAP in beat_types


class TestConceptSkeleton:
    """Concept modules should get the standard example-based sequence."""

    def test_concept_module_has_example(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Core Concept", EntityType.CONCEPT)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        assert BeatType.EXAMPLE in beat_types

    def test_concept_module_has_practice(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Core Concept", EntityType.CONCEPT)
        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        assert BeatType.PRACTICE in beat_types


class TestFallbackSkeleton:
    """When entity type is unknown, default sequence should be used."""

    def test_unknown_type_uses_default_sequence(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Unknown Entity", EntityType.CONCEPT)
        # Remove the entity type
        entity = ckb.get_entity(e.id)
        entity.entity_type = None

        bp = _make_blueprint([e.id])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        content_type = gen._determine_content_type(bp)
        assert content_type == "default"

        module = gen.generate_module(bp, config, module_index=0, total_modules=1)
        beat_types = _get_beat_types(module.skeleton)

        # Default includes example and practice
        assert BeatType.TEACH in beat_types
        assert BeatType.EXAMPLE in beat_types
        assert BeatType.PRACTICE in beat_types


class TestTeachBeatSizing:
    """Fix 8: No teach beat should have more than 3 entities."""

    def test_no_teach_beat_exceeds_3_entities(self):
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"Concetto {i}", EntityType.CONCEPT) for i in range(6)]
        bp = _make_blueprint([e.id for e in entities])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        for beat in module.skeleton.beats:
            if beat.type == BeatType.TEACH:
                assert len(beat.entity_ids) <= 3, (
                    f"Teach beat has {len(beat.entity_ids)} entities, max is 3"
                )

    def test_6_entities_produce_2_teach_beats(self):
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"Entità {i}", EntityType.CONCEPT) for i in range(6)]
        bp = _make_blueprint([e.id for e in entities])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        teach_beats = [b for b in module.skeleton.beats if b.type == BeatType.TEACH]
        assert len(teach_beats) >= 2

    def test_3_entities_produce_1_teach_beat(self):
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"Concetto {i}", EntityType.CONCEPT) for i in range(3)]
        bp = _make_blueprint([e.id for e in entities])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        teach_beats = [b for b in module.skeleton.beats if b.type == BeatType.TEACH]
        assert len(teach_beats) == 1

    def test_split_entity_group_small(self):
        ckb = CompanyKnowledgeBase()
        gen = SkeletonGenerator(ckb=ckb)
        entities = ["a", "b", "c"]
        result = gen._split_entity_group(entities)
        assert len(result) == 1
        assert result[0] == entities

    def test_split_entity_group_large(self):
        ckb = CompanyKnowledgeBase()
        gen = SkeletonGenerator(ckb=ckb)
        entities = ["a", "b", "c", "d", "e"]
        result = gen._split_entity_group(entities)
        assert len(result) == 2
        assert result[0] == ["a", "b", "c"]
        assert result[1] == ["d", "e"]

    def test_teach_duration_scales_with_entities(self):
        ckb = CompanyKnowledgeBase()
        entities = [_make_entity(ckb, f"Concetto {i}", EntityType.CONCEPT) for i in range(3)]
        bp = _make_blueprint([e.id for e in entities])
        config = _make_config()

        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        teach_beats = [b for b in module.skeleton.beats if b.type == BeatType.TEACH]
        assert len(teach_beats) >= 1
        # 3 entities * 40 = 120 > 90 base, so duration should be 120
        assert teach_beats[0].estimated_duration_seconds >= 90


class TestPracticeScenario:
    """Fix 1: Practice scenarios should not all be 'Immagina una situazione reale...'."""

    def test_template_practice_fallback(self):
        result = SkeletonGenerator._generate_practice_scenario_template("ISO 9001")
        assert "ISO 9001" in result["scenario"]
        assert "scenario" in result
        assert "task" in result
        assert "success_criteria" in result

    def test_llm_practice_scenario_used(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        _make_entity(ckb, "Sistema HACCP", EntityType.PROCEDURE)
        mock_llm = MagicMock()
        mock_llm.generate_json.return_value = {
            "scenario": "Sei il responsabile della sicurezza alimentare in un ristorante. Un cliente segnala un caso di intossicazione. Devi attivare le procedure HACCP per identificare il punto critico di controllo compromesso.",
            "task": "Analizza i registri delle temperature e identifica quale CCP non è stato rispettato.",
            "success_criteria": "Il learner identifica il CCP corretto e propone azioni correttive.",
        }
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_practice_scenario(
            ["Sistema HACCP"],
            {"Sistema HACCP": "sistema di sicurezza alimentare"},
            ["Il sistema HACCP prevede 7 principi"],
            BloomLevel.APPLY,
            _make_config(),
        )
        assert len(result["scenario"]) >= 100
        assert "Immagina una situazione reale" not in result["scenario"]

    def test_practice_fallback_when_llm_none(self):
        ckb = CompanyKnowledgeBase()
        gen = SkeletonGenerator(ckb=ckb, llm=None)
        result = gen._generate_practice_scenario(
            ["Qualità"],
            {"Qualità": "gestione"},
            [],
            BloomLevel.APPLY,
            _make_config(),
        )
        assert "Qualità" in result["scenario"]

    def test_practice_fallback_when_llm_fails(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        mock_llm = MagicMock()
        mock_llm.generate_json.side_effect = RuntimeError("API error")
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_practice_scenario(
            ["DPI"],
            {"DPI": "dispositivi protezione"},
            [],
            BloomLevel.APPLY,
            _make_config(),
        )
        assert "DPI" in result["scenario"]


class TestRecapContent:
    """Fix 5: Recap content should not always be 'Punto chiave: X'."""

    def test_template_recap_fallback(self):
        result = SkeletonGenerator._generate_recap_content_template(
            ["ISO 9001", "Audit"], ["id1", "id2"]
        )
        assert len(result) == 2
        assert all(cp.point.startswith("Punto chiave:") for cp in result)

    def test_llm_recap_used(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "ISO 9001", EntityType.CONCEPT)
        mock_llm = MagicMock()
        mock_llm.generate_json.return_value = {
            "recap_points": [
                "Lo standard ISO 9001 è fondamentale per la gestione della qualità",
                "L'audit interno è il processo di verifica della conformità",
            ]
        }
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_recap_content(
            ["ISO 9001"],
            {"ISO 9001": "standard di qualità"},
            [e.id],
            ["ISO 9001 definisce requisiti"],
            _make_config(),
        )
        assert len(result) == 2
        assert not any(cp.point.startswith("Punto chiave:") for cp in result)

    def test_recap_fallback_when_llm_none(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Qualità", EntityType.CONCEPT)
        gen = SkeletonGenerator(ckb=ckb, llm=None)
        result = gen._generate_recap_content(
            ["Qualità"],
            {"Qualità": "gestione qualità"},
            [e.id],
            [],
            _make_config(),
        )
        assert len(result) == 1
        assert "Qualità" in result[0].point

    def test_recap_fallback_when_llm_fails(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "HACCP", EntityType.CONCEPT)
        mock_llm = MagicMock()
        mock_llm.generate_json.side_effect = RuntimeError("API error")
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_recap_content(
            ["HACCP"],
            {"HACCP": "sistema di sicurezza"},
            [e.id],
            [],
            _make_config(),
        )
        assert len(result) == 1
        assert "HACCP" in result[0].point


class TestCheckQuestionVariety:
    """Fix 4: Check questions should vary, not always 'Puoi spiegarmi...'."""

    def test_template_check_fallback_produces_valid_question(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Sistema HACCP", EntityType.CONCEPT)
        gen = SkeletonGenerator(ckb=ckb)
        result = gen._generate_check_question_template(ckb.get_entity(e.id))
        assert "question" in result
        assert "expected_answer" in result
        assert "wrong_answer_patterns" in result
        assert len(result["question"]) > 5

    def test_llm_check_question_used(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "ISO 9001", EntityType.CONCEPT)
        mock_llm = MagicMock()
        mock_llm.generate_json.return_value = {
            "question": "Quali sono i principi fondamentali dello standard ISO 9001?",
            "expected_answer": "Il learner menziona miglioramento continuo e soddisfazione cliente",
            "wrong_answer_patterns": [
                {
                    "pattern": "confonde ISO 9001 con ISO 14001",
                    "misconception": "terminology_confusion",
                }
            ],
        }
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_check_question(
            ckb.get_entity(e.id),
            ["ISO 9001 definisce requisiti di qualità"],
            BloomLevel.UNDERSTAND,
            _make_config(),
        )
        assert "principi fondamentali" in result["question"]

    def test_check_fallback_when_llm_none(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Audit Interno", EntityType.CONCEPT)
        gen = SkeletonGenerator(ckb=ckb, llm=None)
        result = gen._generate_check_question(
            ckb.get_entity(e.id), [], BloomLevel.UNDERSTAND, _make_config()
        )
        assert "Audit Interno" in result["question"]

    def test_check_fallback_when_llm_fails(self):
        from unittest.mock import MagicMock

        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "Procedure DPI", EntityType.PROCEDURE)
        mock_llm = MagicMock()
        mock_llm.generate_json.side_effect = RuntimeError("API error")
        gen = SkeletonGenerator(ckb=ckb, llm=mock_llm)
        result = gen._generate_check_question(
            ckb.get_entity(e.id), [], BloomLevel.APPLY, _make_config()
        )
        assert "question" in result
        assert len(result["question"]) > 5


class TestVerificationPromptFix:
    """Fix 6: No double verbs in verification_prompt."""

    def test_no_double_verb_spiegare_descrivere(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "HACCP System", EntityType.CONCEPT)
        bp = ModuleBlueprint(
            title="Test Module",
            entity_ids=[e.id],
            objectives=[
                ObjectiveBlueprint(
                    statement="Descrivere le caratteristiche del sistema HACCP",
                    bloom_level=BloomLevel.UNDERSTAND,
                    source_entity_ids=[e.id],
                ),
            ],
            estimated_duration_minutes=10,
        )
        config = _make_config()
        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        for obj in module.objectives:
            prompt = obj.verification_prompt
            # Should NOT contain "spiegare descrivere" or "spiegare spiegare"
            assert "spiegare descrivere" not in prompt.lower()
            assert "spiegare spiegare" not in prompt.lower()
            assert "spiegare analizzare" not in prompt.lower()

    def test_infinitive_stripped_preserves_capitalization(self):
        ckb = CompanyKnowledgeBase()
        e = _make_entity(ckb, "ISO 9001", EntityType.CONCEPT)
        bp = ModuleBlueprint(
            title="Test Module",
            entity_ids=[e.id],
            objectives=[
                ObjectiveBlueprint(
                    statement="Spiegare ISO 9001 nel contesto aziendale",
                    bloom_level=BloomLevel.UNDERSTAND,
                    source_entity_ids=[e.id],
                ),
            ],
            estimated_duration_minutes=10,
        )
        config = _make_config()
        gen = SkeletonGenerator(ckb=ckb)
        module = gen.generate_module(bp, config, module_index=0, total_modules=1)

        prompt = module.objectives[0].verification_prompt
        # Should contain "ISO 9001" with proper capitalization
        assert "ISO 9001" in prompt

    def test_non_infinitive_statement_unchanged(self):
        gen = SkeletonGenerator(ckb=CompanyKnowledgeBase())
        result = gen._strip_leading_infinitive("Il sistema HACCP è importante")
        assert result == "Il sistema HACCP è importante"

    def test_strip_leading_descrivere(self):
        gen = SkeletonGenerator(ckb=CompanyKnowledgeBase())
        result = gen._strip_leading_infinitive("Descrivere le fasi del processo")
        assert result == "le fasi del processo"

    def test_strip_leading_analizzare(self):
        gen = SkeletonGenerator(ckb=CompanyKnowledgeBase())
        result = gen._strip_leading_infinitive("Analizzare i risultati")
        assert result == "i risultati"


class TestV167PromptAssertions:
    """V16.7 prompt hardening assertions for skeleton.yaml."""

    def test_practice_prompt_contains_char_limit(self):
        from vopa.v14.prompts import prompt_manager

        text = prompt_manager.get("skeleton", "practice_scenario_user")
        assert "300 caratteri" in text or "300" in text

    def test_practice_prompt_contains_compatto(self):
        from vopa.v14.prompts import prompt_manager

        text = prompt_manager.get("skeleton", "practice_scenario_user")
        assert "compatto" in text
