"""Tests for the Structure Builder algorithm (zero-LLM, pure logic)."""

from backend.services.structure_builder import (
    MAX_ENTITIES_PER_MODULE,
    MAX_NEW_CONCEPTS_PER_MODULE,
    EntityNode,
    ModuleSpec,
    _dominant_bloom,
    _estimate_duration,
    _filter_by_topics,
    _generate_titles,
    _generate_transition_hints,
    _group_into_modules,
    _topological_sort,
    _validate_structure,
)

# ---------------------------------------------------------------------------
# Topological sort
# ---------------------------------------------------------------------------


class TestTopologicalSort:
    def test_simple_chain(self):
        entities = [
            EntityNode(name="C", entity_type="concept", prerequisites=["B"]),
            EntityNode(name="A", entity_type="definition"),
            EntityNode(name="B", entity_type="concept", prerequisites=["A"]),
        ]
        result = _topological_sort(entities)
        names = [e.name for e in result]
        assert names.index("A") < names.index("B")
        assert names.index("B") < names.index("C")

    def test_no_prerequisites(self):
        entities = [
            EntityNode(name="X", entity_type="concept"),
            EntityNode(name="Y", entity_type="concept"),
        ]
        result = _topological_sort(entities)
        assert len(result) == 2

    def test_cycle_handling(self):
        """Cyclic dependencies should not crash — remaining nodes added at end."""
        entities = [
            EntityNode(name="A", entity_type="concept", prerequisites=["B"]),
            EntityNode(name="B", entity_type="concept", prerequisites=["A"]),
        ]
        result = _topological_sort(entities)
        assert len(result) == 2  # both included despite cycle

    def test_bloom_level_tiebreaking(self):
        """Entities with lower Bloom level should come first when no prereqs."""
        entities = [
            EntityNode(name="high", entity_type="concept", bloom_level="analyze"),
            EntityNode(name="low", entity_type="definition", bloom_level="remember"),
        ]
        result = _topological_sort(entities)
        names = [e.name for e in result]
        assert names.index("low") < names.index("high")


# ---------------------------------------------------------------------------
# Group into modules
# ---------------------------------------------------------------------------


class TestGroupIntoModules:
    def test_respects_max_entities(self):
        entities = [EntityNode(name=f"e{i}", entity_type="concept") for i in range(20)]
        modules = _group_into_modules(entities, {})
        for module in modules:
            assert len(module.entities) <= MAX_ENTITIES_PER_MODULE

    def test_respects_max_new_concepts(self):
        entities = [EntityNode(name=f"e{i}", entity_type="concept") for i in range(10)]
        modules = _group_into_modules(entities, {})
        for module in modules:
            assert len(module.new_entities) <= MAX_NEW_CONCEPTS_PER_MODULE

    def test_empty_input(self):
        modules = _group_into_modules([], {})
        assert modules == []

    def test_review_entities_from_previous_module(self):
        """After the first module, subsequent modules should include review entities."""
        entities = [EntityNode(name=f"e{i}", entity_type="concept") for i in range(10)]
        modules = _group_into_modules(entities, {})
        if len(modules) >= 2:
            # Second module should have review entities from first
            assert len(modules[1].review_entities) >= 1

    def test_max_modules_limit(self):
        entities = [EntityNode(name=f"e{i}", entity_type="concept") for i in range(100)]
        modules = _group_into_modules(entities, {"max_modules": 5})
        assert len(modules) <= 5


# ---------------------------------------------------------------------------
# Helper functions
# ---------------------------------------------------------------------------


class TestEstimateDuration:
    def test_min_duration(self):
        assert _estimate_duration(1) >= 3

    def test_max_duration(self):
        assert _estimate_duration(100) <= 15

    def test_typical_duration(self):
        # 5 entities * 1.5 = 7.5 → 7 (int)
        assert 3 <= _estimate_duration(5) <= 15


class TestDominantBloom:
    def test_highest_level_selected(self):
        entities = [
            EntityNode(name="a", entity_type="concept", bloom_level="remember"),
            EntityNode(name="b", entity_type="concept", bloom_level="analyze"),
            EntityNode(name="c", entity_type="concept", bloom_level="understand"),
        ]
        assert _dominant_bloom(entities) == "analyze"

    def test_empty_returns_understand(self):
        assert _dominant_bloom([]) == "understand"

    def test_single_entity(self):
        entities = [EntityNode(name="a", entity_type="concept", bloom_level="create")]
        assert _dominant_bloom(entities) == "create"


class TestGenerateTitles:
    def test_title_from_entities(self):
        module = ModuleSpec(
            order_index=0,
            title="",
            entities=["machine_learning", "neural_networks"],
            new_entities=["machine_learning", "neural_networks"],
            review_entities=[],
            bloom_target="understand",
            estimated_duration_min=8,
            gagne_sections=[],
            transition_hints=[],
        )
        _generate_titles([module])
        assert module.title != ""
        assert "Machine Learning" in module.title

    def test_fallback_title_for_no_entities(self):
        module = ModuleSpec(
            order_index=0,
            title="",
            entities=[],
            new_entities=[],
            review_entities=[],
            bloom_target="understand",
            estimated_duration_min=8,
            gagne_sections=[],
            transition_hints=[],
        )
        _generate_titles([module])
        assert "Module 1" in module.title


class TestFilterByTopics:
    def test_no_filter_when_no_topics(self):
        entities = [EntityNode(name="a", entity_type="concept")]
        result = _filter_by_topics(entities, {})
        assert len(result) == 1

    def test_exclude_topics(self):
        entities = [
            EntityNode(name="keep_me", entity_type="concept"),
            EntityNode(name="remove_me", entity_type="concept"),
        ]
        config = {"exclude_topics": ["remove_me"]}
        result = _filter_by_topics(entities, config)
        assert len(result) == 1
        assert result[0].name == "keep_me"


class TestValidateStructure:
    def test_uncovered_entities_warning(self):
        modules = [
            ModuleSpec(
                order_index=0,
                title="M1",
                entities=["a"],
                new_entities=["a"],
                review_entities=[],
                bloom_target="understand",
                estimated_duration_min=5,
                gagne_sections=[],
                transition_hints=[],
            ),
        ]
        all_entities = [
            EntityNode(name="a", entity_type="concept"),
            EntityNode(name="b", entity_type="concept"),
        ]
        warnings = _validate_structure(modules, all_entities, {})
        assert any("not covered" in w for w in warnings)

    def test_no_warnings_for_full_coverage(self):
        modules = [
            ModuleSpec(
                order_index=0,
                title="M1",
                entities=["a", "b"],
                new_entities=["a", "b"],
                review_entities=[],
                bloom_target="understand",
                estimated_duration_min=5,
                gagne_sections=[],
                transition_hints=[],
            ),
        ]
        all_entities = [
            EntityNode(name="a", entity_type="concept"),
            EntityNode(name="b", entity_type="concept"),
        ]
        warnings = _validate_structure(modules, all_entities, {})
        assert not any("not covered" in w for w in warnings)


class TestGenerateTransitionHints:
    def test_review_hints_generated(self):
        modules = [
            ModuleSpec(
                order_index=0,
                title="M1",
                entities=["a", "b"],
                new_entities=["a", "b"],
                review_entities=[],
                bloom_target="understand",
                estimated_duration_min=5,
                gagne_sections=[],
                transition_hints=[],
            ),
            ModuleSpec(
                order_index=1,
                title="M2",
                entities=["b", "c"],
                new_entities=["c"],
                review_entities=["b"],
                bloom_target="apply",
                estimated_duration_min=5,
                gagne_sections=[],
                transition_hints=[],
            ),
        ]
        _generate_transition_hints(modules)
        assert len(modules[1].transition_hints) >= 1
        assert any("Review" in h for h in modules[1].transition_hints)
