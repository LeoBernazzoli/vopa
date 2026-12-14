"""Tests for the prompt template management system."""

import tempfile
from pathlib import Path

import pytest
import yaml

from vopa.v14.prompts import PromptManager, prompt_manager

# ── Singleton tests ──────────────────────────────────────────────


def test_singleton_is_prompt_manager():
    assert isinstance(prompt_manager, PromptManager)


def test_singleton_loads_from_package_dir():
    """The singleton should find YAML files in the prompts package dir."""
    components = prompt_manager.list_components()
    assert len(components) >= 9


# ── All component files load without error ──────────────────────


EXPECTED_COMPONENTS = [
    "entity_extraction",
    "relation_extraction",
    "reconciliation",
    "blueprint",
    "skeleton",
    "package",
    "assessment",
    "scope_resolution",
    "voice_rendering",
]


@pytest.mark.parametrize("component", EXPECTED_COMPONENTS)
def test_component_yaml_parses(component):
    """Each component YAML file must load and contain a 'prompts' key."""
    prompts = prompt_manager.list_prompts(component)
    assert len(prompts) > 0, f"{component}.yaml has no prompts"


@pytest.mark.parametrize("component", EXPECTED_COMPONENTS)
def test_component_yaml_version(component):
    """Each YAML file should have version metadata."""
    path = Path(prompt_manager._dir) / f"{component}.yaml"
    with open(path, encoding="utf-8") as f:
        data = yaml.safe_load(f)
    assert "version" in data
    assert "prompts" in data


# ── PromptManager.get() ─────────────────────────────────────────


def test_get_returns_string():
    result = prompt_manager.get("entity_extraction", "system")
    assert isinstance(result, str)
    assert len(result) > 50  # system prompt is substantial


def test_get_missing_component_raises():
    with pytest.raises(FileNotFoundError):
        prompt_manager.get("nonexistent_component", "system")


def test_get_missing_prompt_raises():
    with pytest.raises(KeyError, match="not found"):
        prompt_manager.get("entity_extraction", "nonexistent_prompt")


# ── PromptManager.render() ──────────────────────────────────────


def test_render_substitutes_variables():
    result = prompt_manager.render(
        "entity_extraction",
        "user",
        section="Introduzione",
        text="Testo di prova",
    )
    assert "Introduzione" in result
    assert "Testo di prova" in result


def test_render_missing_variable_raises():
    with pytest.raises(KeyError, match="Missing variable"):
        prompt_manager.render("entity_extraction", "user", section="test")
        # 'text' is missing


def test_render_assessment_bloom():
    result = prompt_manager.render("assessment", "bloom_remember", name="HACCP")
    assert "HACCP" in result


def test_render_reconciliation_verify():
    result = prompt_manager.render(
        "reconciliation",
        "verify_user",
        name_a="DPI",
        def_a_part=" (definizione: dispositivi di protezione individuale)",
        name_b="PPE",
        def_b_part="",
    )
    assert "DPI" in result
    assert "PPE" in result


def test_render_blueprint_title():
    result = prompt_manager.render(
        "blueprint",
        "title_user",
        concepts="ISO 9001, audit interno",
        context="Formazione qualità",
        language="it",
    )
    assert "ISO 9001" in result
    assert "Formazione qualità" in result


def test_render_skeleton_fallback():
    result = prompt_manager.render(
        "skeleton",
        "fallback_analogy",
        entity_name="HACCP",
    )
    assert "HACCP" in result
    assert "analogia" in result


# ── PromptManager.reload() ──────────────────────────────────────


def test_reload_clears_cache():
    # Load to populate cache
    prompt_manager.get("entity_extraction", "system")
    assert "entity_extraction" in prompt_manager._cache

    # Reload all
    prompt_manager.reload()
    assert len(prompt_manager._cache) == 0

    # Reload still works after
    result = prompt_manager.get("entity_extraction", "system")
    assert len(result) > 50


def test_reload_single_component():
    prompt_manager.get("entity_extraction", "system")
    prompt_manager.get("assessment", "bloom_remember")
    assert "entity_extraction" in prompt_manager._cache
    assert "assessment" in prompt_manager._cache

    prompt_manager.reload("entity_extraction")
    assert "entity_extraction" not in prompt_manager._cache
    assert "assessment" in prompt_manager._cache

    # Clean up
    prompt_manager.reload()


# ── Custom prompts_dir ──────────────────────────────────────────


def test_custom_dir():
    """PromptManager with a custom dir should load from that dir."""
    with tempfile.TemporaryDirectory() as tmpdir:
        yaml_content = {
            "version": "1.0",
            "component": "test",
            "prompts": {
                "hello": "Hello {name}!",
            },
        }
        path = Path(tmpdir) / "test.yaml"
        with open(path, "w") as f:
            yaml.dump(yaml_content, f)

        pm = PromptManager(prompts_dir=Path(tmpdir))
        assert pm.list_components() == ["test"]
        assert pm.get("test", "hello") == "Hello {name}!"
        assert pm.render("test", "hello", name="World") == "Hello World!"


# ── list_components / list_prompts ──────────────────────────────


def test_list_components_includes_all():
    components = prompt_manager.list_components()
    for c in EXPECTED_COMPONENTS:
        assert c in components, f"Missing component: {c}"


def test_list_prompts_entity_extraction():
    prompts = prompt_manager.list_prompts("entity_extraction")
    assert "system" in prompts
    assert "user" in prompts


def test_list_prompts_assessment():
    prompts = prompt_manager.list_prompts("assessment")
    assert "bloom_remember" in prompts
    assert "bloom_create" in prompts
    assert "wrong_terminology_pattern" in prompts


# ── Content integrity checks ────────────────────────────────────


def test_entity_extraction_system_contains_entity_types():
    """Verify system prompt content wasn't mangled during extraction."""
    system = prompt_manager.get("entity_extraction", "system")
    assert "concept" in system
    assert "procedure" in system
    assert "canonical_name" in system


def test_relation_extraction_system_contains_relation_types():
    system = prompt_manager.get("relation_extraction", "system")
    assert "prerequisite" in system
    assert "part_of" in system
    assert "evidence_text" in system


def test_skeleton_has_all_expected_prompts():
    prompts = prompt_manager.list_prompts("skeleton")
    expected = [
        "content_points_system",
        "content_points_user",
        "misconceptions_system",
        "misconceptions_user",
        "hook_default",
        "teach_default",
        "check_default",
        "fallback_analogy",
        "fallback_simplification",
        "fallback_example",
        "fallback_contrast",
    ]
    for p in expected:
        assert p in prompts, f"Missing skeleton prompt: {p}"


def test_package_has_all_expected_prompts():
    prompts = prompt_manager.list_prompts("package")
    expected = [
        "opening_system",
        "opening_user",
        "closing_system",
        "closing_user",
        "closing_message_template",
        "closing_next_steps_default",
    ]
    for p in expected:
        assert p in prompts, f"Missing package prompt: {p}"


def test_voice_rendering_has_all_expected_prompts():
    prompts = prompt_manager.list_prompts("voice_rendering")
    expected = [
        "system_prompt_llm_system",
        "system_prompt_llm_user",
        "system_prompt_template",
        "tone_friendly",
        "tone_professional",
        "tone_coaching",
        "tone_formal",
        "interaction_low",
        "interaction_medium",
        "interaction_high",
        "module_prompt_system",
        "module_prompt_user",
        "module_prompt_template",
        "on_correct_praise",
        "on_partial_hint",
        "on_incorrect_reteach",
        "on_correct_practice",
        "on_partial_practice",
        "on_incorrect_practice",
        "directive_system",
        "directive_user",
        "interaction_system",
        "interaction_user",
    ]
    for p in expected:
        assert p in prompts, f"Missing voice_rendering prompt: {p}"
