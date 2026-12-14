"""Tests for P0-hardened ontology mapping prompts.

Verifies that ontology_mapping.yaml contains the required predicate-specific
constraint rules for all 6 failing predicates (WS5 P0 remediation).
"""

import pytest

from vopa.v14.prompts import PromptManager


@pytest.fixture
def pm():
    return PromptManager()


class TestOntologyMappingYamlLoads:
    """ontology_mapping.yaml must load without errors."""

    def test_yaml_loads_without_error(self, pm):
        """ontology_mapping.yaml loads successfully."""
        system = pm.get("ontology_mapping", "system")
        assert isinstance(system, str)
        assert len(system) > 0

    def test_user_prompt_exists(self, pm):
        """User prompt exists and is loadable."""
        user = pm.get("ontology_mapping", "user")
        assert isinstance(user, str)
        assert len(user) > 0

    def test_system_retry_prompt_exists(self, pm):
        """system_retry prompt exists."""
        retry = pm.get("ontology_mapping", "system_retry")
        assert isinstance(retry, str)
        assert len(retry) > 0


class TestFundamentalPrinciple:
    """System prompt must contain fundamental no-inference principle."""

    def test_system_prompt_contains_principio_fondamentale(self, pm):
        """System prompt contains 'PRINCIPIO FONDAMENTALE' marker."""
        system = pm.get("ontology_mapping", "system")
        assert "PRINCIPIO FONDAMENTALE" in system

    def test_system_prompt_contains_predicate_rules_section(self, pm):
        """System prompt contains 'Regole specifiche per predicato' section."""
        system = pm.get("ontology_mapping", "system")
        assert "Regole specifiche per predicato" in system


class TestUsesToolConstraint:
    """System prompt must contain usesTool-specific constraints."""

    def test_system_prompt_contains_uses_tool_constraint(self, pm):
        """System prompt mentions usesTool predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "usesTool" in system

    def test_uses_tool_requires_cooccurrence(self, pm):
        """usesTool rule mentions co-occurrence requirement (same sentence/bullet)."""
        system = pm.get("ontology_mapping", "system")
        # The constraint should mention same sentence or bullet requirement
        assert any(
            phrase in system
            for phrase in [
                "stessa frase",
                "stesso punto elenco",
                "STESSA frase",
                "stesso punto",
                "same sentence",
            ]
        )


class TestHasResponsibilityConstraint:
    """System prompt must contain hasResponsibility-specific constraints."""

    def test_system_prompt_contains_has_responsibility_constraint(self, pm):
        """System prompt mentions hasResponsibility predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "hasResponsibility" in system

    def test_has_responsibility_requires_role_subject(self, pm):
        """hasResponsibility constraint mentions Role/ruolo subject requirement."""
        system = pm.get("ontology_mapping", "system")
        assert any(phrase in system for phrase in ["RUOLO", "ruolo", "Role"])


class TestGovernedByConstraint:
    """System prompt must contain governedBy-specific constraints."""

    def test_system_prompt_contains_governed_by_constraint(self, pm):
        """System prompt mentions governedBy predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "governedBy" in system

    def test_governed_by_requires_normative_language(self, pm):
        """governedBy constraint mentions normative language requirement."""
        system = pm.get("ontology_mapping", "system")
        assert any(
            phrase in system
            for phrase in [
                "normativo",
                "normativa",
                "regolamento",
                "linguaggio normativo",
            ]
        )


class TestAssessedByConstraint:
    """System prompt must contain assessedBy-specific constraints."""

    def test_system_prompt_contains_assessed_by_constraint(self, pm):
        """System prompt mentions assessedBy predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "assessedBy" in system

    def test_assessed_by_requires_formal_assessment_vehicle(self, pm):
        """assessedBy constraint mentions formal assessment methods."""
        system = pm.get("ontology_mapping", "system")
        assert any(
            phrase in system
            for phrase in [
                "quiz",
                "test",
                "simulazione",
                "METODO DI VALUTAZIONE",
                "valutazione formale",
            ]
        )


class TestPerformedByConstraint:
    """System prompt must contain performedBy-specific constraints."""

    def test_system_prompt_contains_performed_by_constraint(self, pm):
        """System prompt mentions performedBy predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "performedBy" in system

    def test_performed_by_requires_direct_binding(self, pm):
        """performedBy constraint requires direct task-to-role binding."""
        system = pm.get("ontology_mapping", "system")
        assert any(
            phrase in system
            for phrase in [
                "DIRETTAMENTE",
                "direttamente",
                "stessa frase",
                "stesso punto",
                "same sentence",
                "directly",
            ]
        )


class TestPrerequisiteOfConstraint:
    """System prompt must contain prerequisiteOf-specific constraints."""

    def test_system_prompt_contains_prerequisite_of_constraint(self, pm):
        """System prompt mentions prerequisiteOf predicate with constraint."""
        system = pm.get("ontology_mapping", "system")
        assert "prerequisiteOf" in system

    def test_prerequisite_of_requires_directional_language(self, pm):
        """prerequisiteOf constraint requires directional language."""
        system = pm.get("ontology_mapping", "system")
        assert any(
            phrase in system
            for phrase in [
                "PRIMA",
                "prima di",
                "direzional",
                "propedeutico",
                "directional",
            ]
        )

    def test_prerequisite_of_mentions_direction_check(self, pm):
        """prerequisiteOf constraint mentions verifying direction."""
        system = pm.get("ontology_mapping", "system")
        assert any(
            phrase in system
            for phrase in [
                "DIREZIONE",
                "direzione",
                "direction",
                "viene prima",
                "viene dopo",
                "A viene prima",
                "Verifica la",
            ]
        )


class TestAllSixPredicateRulesPresent:
    """All 6 P0 predicate rules must be present in the system prompt."""

    def test_all_six_predicates_present(self, pm):
        """All 6 failing predicates appear in the system prompt with constraints."""
        system = pm.get("ontology_mapping", "system")
        required_predicates = [
            "usesTool",
            "hasResponsibility",
            "governedBy",
            "assessedBy",
            "performedBy",
            "prerequisiteOf",
        ]
        missing = [p for p in required_predicates if p not in system]
        assert not missing, f"Missing predicate constraints in system prompt: {missing}"


class TestUserPromptRendering:
    """User prompt renders correctly with required variables."""

    def test_user_prompt_renders_with_variables(self, pm):
        """User prompt renders with chunk_id, attempt, and chunk_text variables."""
        rendered = pm.render(
            "ontology_mapping",
            "user",
            chunk_id="chunk_001",
            attempt=1,
            chunk_text="Il team di sviluppo utilizza Git per il versionamento.",
        )
        assert "chunk_001" in rendered
        assert "Git" in rendered
