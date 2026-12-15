"""Integration tests for WS5 Phase 1 serving policy enforcement in CKB.

Tests prove that:
1. Unknown/candidate entities are excluded from retrieval
2. SHACL-failed entities are excluded from retrieval
3. Unknown/candidate relations are excluded from retrieval
4. SHACL-failed relations are excluded from retrieval
5. Warning violations are non-blocking
6. All CKB retrieval methods respect the policy
"""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.models.ckb import Entity, EntitySource, Relation
from vopa.v14.models.enums import RelationType
from vopa.v14.ontology.serving_policy import ServingPolicyEnforcer


class TestCKBServingPolicyIntegration:
    """Test CKB retrieval respects serving policy."""

    def test_ckb_initializes_with_serving_policy(self):
        """Test CKB initializes with default Phase 1 serving policy."""
        ckb = CompanyKnowledgeBase()

        assert ckb.serving_policy_enforcer is not None
        assert isinstance(ckb.serving_policy_enforcer, ServingPolicyEnforcer)
        assert ckb.serving_policy_enforcer.dual_mode_enabled is False

    def test_ckb_accepts_custom_serving_policy(self):
        """Test CKB can be initialized with custom serving policy."""
        custom_enforcer = ServingPolicyEnforcer()
        ckb = CompanyKnowledgeBase(serving_policy_enforcer=custom_enforcer)

        assert ckb.serving_policy_enforcer is custom_enforcer

    def test_get_entity_excludes_unknown_territory(self):
        """Test get_entity returns None for unknown territory entities."""
        ckb = CompanyKnowledgeBase()

        # Add known entity
        known_entity = Entity(
            id="e1",
            canonical_name="Known Entity",
            territory="known",
            shacl_validated=True,
        )
        ckb.add_entity(known_entity)

        # Add unknown entity
        unknown_entity = Entity(
            id="e2",
            canonical_name="Unknown Entity",
            territory="unknown",
            shacl_validated=True,
        )
        ckb.entities[unknown_entity.id] = unknown_entity  # bypass add_entity to skip indexing

        # Get should return known but not unknown
        assert ckb.get_entity("e1") is not None
        assert ckb.get_entity("e2") is None  # excluded by policy

    def test_get_entity_excludes_candidate_territory(self):
        """Test get_entity returns None for candidate territory entities."""
        ckb = CompanyKnowledgeBase()

        # Add candidate entity
        candidate_entity = Entity(
            id="e1",
            canonical_name="Candidate Entity",
            territory="candidate",
            shacl_validated=True,
        )
        ckb.entities[candidate_entity.id] = candidate_entity

        # Should be excluded
        assert ckb.get_entity("e1") is None

    def test_get_entity_excludes_shacl_failed(self):
        """Test get_entity returns None for SHACL-failed entities."""
        ckb = CompanyKnowledgeBase()

        # Add SHACL-failed entity
        failed_entity = Entity(
            id="e1",
            canonical_name="Failed Entity",
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2", "BC4"],
        )
        ckb.entities[failed_entity.id] = failed_entity

        # Should be excluded
        assert ckb.get_entity("e1") is None

    def test_get_entity_allows_warning_violations(self):
        """Test get_entity returns entity with warning violations (non-blocking)."""
        ckb = CompanyKnowledgeBase()

        # Add entity with warnings
        warned_entity = Entity(
            id="e1",
            canonical_name="Warned Entity",
            territory="known",
            shacl_validated=True,
            blocking_violations=[],
            warning_violations=["WC1", "WC2"],
        )
        ckb.add_entity(warned_entity)

        # Should be served (warnings non-blocking)
        result = ckb.get_entity("e1")
        assert result is not None
        assert result.id == "e1"

    def test_find_entity_by_name_excludes_unknown(self):
        """Test find_entity_by_name respects serving policy."""
        ckb = CompanyKnowledgeBase()

        # Add known entity
        known = Entity(
            id="e1",
            canonical_name="Known Entity",
            territory="known",
            shacl_validated=True,
        )
        ckb.add_entity(known)

        # Add unknown entity
        unknown = Entity(
            id="e2",
            canonical_name="Unknown Entity",
            territory="unknown",
            shacl_validated=True,
        )
        ckb.entities[unknown.id] = unknown
        ckb._name_index["unknown entity"] = unknown.id

        # Find by name should return known but not unknown
        assert ckb.find_entity_by_name("Known Entity") is not None
        assert ckb.find_entity_by_name("Unknown Entity") is None

    def test_find_entities_by_type_excludes_invalid(self):
        """Test find_entities_by_type filters out non-servable entities."""
        ckb = CompanyKnowledgeBase()

        # Add 3 concepts: known, unknown, SHACL-failed
        ckb.add_entity(
            Entity(
                id="e1",
                canonical_name="Known Concept",
                entity_type="concept",
                territory="known",
                shacl_validated=True,
            )
        )

        ckb.entities["e2"] = Entity(
            id="e2",
            canonical_name="Unknown Concept",
            entity_type="concept",
            territory="unknown",
            shacl_validated=True,
        )

        ckb.entities["e3"] = Entity(
            id="e3",
            canonical_name="Failed Concept",
            entity_type="concept",
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2"],
        )

        # Should only return the known one
        concepts = ckb.find_entities_by_type("concept")
        assert len(concepts) == 1
        assert concepts[0].id == "e1"

    def test_find_entities_for_document_excludes_invalid(self):
        """Test find_entities_for_document filters out non-servable entities."""
        ckb = CompanyKnowledgeBase()
        doc_id = "doc1"

        # Add known entity
        known = Entity(
            id="e1",
            canonical_name="Known",
            territory="known",
            shacl_validated=True,
            sources=[EntitySource(document_id=doc_id)],
        )
        ckb.add_entity(known)

        # Add unknown entity for same document
        unknown = Entity(
            id="e2",
            canonical_name="Unknown",
            territory="unknown",
            shacl_validated=True,
            sources=[EntitySource(document_id=doc_id)],
        )
        ckb.entities[unknown.id] = unknown
        ckb._doc_entity_index[doc_id] = ["e1", "e2"]

        # Should only return known
        entities = ckb.find_entities_for_document(doc_id)
        assert len(entities) == 1
        assert entities[0].id == "e1"

    def test_get_relations_for_entity_excludes_invalid(self):
        """Test get_relations_for_entity filters out non-servable relations."""
        ckb = CompanyKnowledgeBase()

        # Add entities
        ckb.add_entity(
            Entity(id="e1", canonical_name="E1", territory="known", shacl_validated=True)
        )
        ckb.add_entity(
            Entity(id="e2", canonical_name="E2", territory="known", shacl_validated=True)
        )

        # Add known relation
        known_rel = Relation(
            id="r1",
            source_entity_id="e1",
            target_entity_id="e2",
            relation_type=RelationType.RELATED_TO,
            territory="known",
            shacl_validated=True,
        )
        ckb.add_relation(known_rel)

        # Add unknown relation
        unknown_rel = Relation(
            id="r2",
            source_entity_id="e1",
            target_entity_id="e2",
            relation_type=RelationType.PREREQUISITE,
            territory="unknown",
            shacl_validated=True,
        )
        ckb.relations[unknown_rel.id] = unknown_rel

        # Should only return known relation
        relations = ckb.get_relations_for_entity("e1")
        assert len(relations) == 1
        assert relations[0].id == "r1"

    def test_get_prerequisites_for_excludes_invalid_relations(self):
        """Test get_prerequisites_for filters out invalid relations and entities."""
        ckb = CompanyKnowledgeBase()

        # Add entities
        ckb.add_entity(
            Entity(id="e1", canonical_name="E1", territory="known", shacl_validated=True)
        )
        ckb.add_entity(
            Entity(id="e2", canonical_name="E2", territory="known", shacl_validated=True)
        )
        ckb.entities["e3"] = Entity(
            id="e3", canonical_name="E3", territory="unknown", shacl_validated=True
        )

        # Add prerequisite relations: e2 -> e1 (known), e3 -> e1 (unknown)
        ckb.add_relation(
            Relation(
                id="r1",
                source_entity_id="e2",
                target_entity_id="e1",
                relation_type=RelationType.PREREQUISITE,
                territory="known",
                shacl_validated=True,
            )
        )

        ckb.relations["r2"] = Relation(
            id="r2",
            source_entity_id="e3",
            target_entity_id="e1",
            relation_type=RelationType.PREREQUISITE,
            territory="unknown",
            shacl_validated=True,
        )

        # Should only return e2 (e3 is excluded by policy)
        prereqs = ckb.get_prerequisites_for("e1")
        assert len(prereqs) == 1
        assert prereqs[0].id == "e2"

    def test_get_dependents_of_excludes_invalid(self):
        """Test get_dependents_of filters out invalid relations and entities."""
        ckb = CompanyKnowledgeBase()

        # Add entities
        ckb.add_entity(
            Entity(id="e1", canonical_name="E1", territory="known", shacl_validated=True)
        )
        ckb.add_entity(
            Entity(id="e2", canonical_name="E2", territory="known", shacl_validated=True)
        )
        ckb.entities["e3"] = Entity(
            id="e3", canonical_name="E3", territory="candidate", shacl_validated=True
        )

        # Add prerequisite relations: e1 -> e2 (known), e1 -> e3 (candidate)
        ckb.add_relation(
            Relation(
                id="r1",
                source_entity_id="e1",
                target_entity_id="e2",
                relation_type=RelationType.PREREQUISITE,
                territory="known",
                shacl_validated=True,
            )
        )

        ckb.relations["r2"] = Relation(
            id="r2",
            source_entity_id="e1",
            target_entity_id="e3",
            relation_type=RelationType.PREREQUISITE,
            territory="known",
            shacl_validated=True,
        )

        # Should only return e2 (e3 is excluded by policy)
        dependents = ckb.get_dependents_of("e1")
        assert len(dependents) == 1
        assert dependents[0].id == "e2"


class TestServingPolicyLeakagePrevention:
    """Tests proving excluded data cannot leak into responses."""

    def test_unknown_entity_cannot_leak_through_get_entity(self):
        """Prove unknown entities are completely inaccessible via get_entity."""
        ckb = CompanyKnowledgeBase()

        # Add unknown entity directly to bypass normal flow
        unknown = Entity(
            id="leak_test_1",
            canonical_name="Leaked Entity",
            territory="unknown",
            shacl_validated=True,
        )
        ckb.entities[unknown.id] = unknown

        # Attempt retrieval - must return None
        result = ckb.get_entity("leak_test_1")
        assert result is None, "Unknown entity leaked through get_entity!"

    def test_candidate_relation_cannot_leak_through_get_relations(self):
        """Prove candidate relations are completely inaccessible via get_relations."""
        ckb = CompanyKnowledgeBase()

        # Add known entities
        ckb.add_entity(
            Entity(id="e1", canonical_name="E1", territory="known", shacl_validated=True)
        )
        ckb.add_entity(
            Entity(id="e2", canonical_name="E2", territory="known", shacl_validated=True)
        )

        # Add candidate relation directly
        candidate_rel = Relation(
            id="leak_test_rel",
            source_entity_id="e1",
            target_entity_id="e2",
            relation_type=RelationType.RELATED_TO,
            territory="candidate",
            shacl_validated=True,
        )
        ckb.relations[candidate_rel.id] = candidate_rel

        # Attempt retrieval - must be empty
        relations = ckb.get_relations_for_entity("e1")
        assert len(relations) == 0, "Candidate relation leaked through get_relations!"

    def test_shacl_failed_entity_cannot_leak_through_find_by_name(self):
        """Prove SHACL-failed entities are inaccessible via find_entity_by_name."""
        ckb = CompanyKnowledgeBase()

        # Add SHACL-failed entity
        failed = Entity(
            id="failed_1",
            canonical_name="Failed Entity",
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2", "BC4"],
        )
        ckb.entities[failed.id] = failed
        ckb._name_index["failed entity"] = failed.id

        # Attempt retrieval - must return None
        result = ckb.find_entity_by_name("Failed Entity")
        assert result is None, "SHACL-failed entity leaked through find_entity_by_name!"

    def test_mixed_territory_entities_only_known_served(self):
        """Prove only known entities are served when mixed territories exist."""
        ckb = CompanyKnowledgeBase()

        # Add entities with different territories
        territories = ["known", "unknown", "candidate"]
        for i, territory in enumerate(territories):
            entity = Entity(
                id=f"e{i}",
                canonical_name=f"Entity {i}",
                entity_type="concept",
                territory=territory,
                shacl_validated=True,
            )
            if territory == "known":
                ckb.add_entity(entity)
            else:
                ckb.entities[entity.id] = entity

        # Only known should be served
        all_concepts = ckb.find_entities_by_type("concept")
        assert len(all_concepts) == 1
        assert all_concepts[0].territory == "known"

    def test_no_leakage_through_prerequisite_chain(self):
        """Prove unknown entities don't leak through prerequisite chains."""
        ckb = CompanyKnowledgeBase()

        # Chain: e1 (known) -> e2 (unknown) -> e3 (known)
        ckb.add_entity(
            Entity(id="e1", canonical_name="E1", territory="known", shacl_validated=True)
        )
        ckb.entities["e2"] = Entity(
            id="e2", canonical_name="E2", territory="unknown", shacl_validated=True
        )
        ckb.add_entity(
            Entity(id="e3", canonical_name="E3", territory="known", shacl_validated=True)
        )

        # Add relations
        ckb.add_relation(
            Relation(
                source_entity_id="e2",
                target_entity_id="e1",
                relation_type=RelationType.PREREQUISITE,
                territory="known",
                shacl_validated=True,
            )
        )
        ckb.add_relation(
            Relation(
                source_entity_id="e3",
                target_entity_id="e2",
                relation_type=RelationType.PREREQUISITE,
                territory="known",
                shacl_validated=True,
            )
        )

        # e1 should have no prerequisites (e2 is filtered out)
        prereqs_e1 = ckb.get_prerequisites_for("e1")
        assert len(prereqs_e1) == 0

        # e2 is unknown, so we can't even query it (get_entity returns None)
        # But if we could, e3 should be excluded from being its dependent
        dependents_e3 = ckb.get_dependents_of("e3")
        assert len(dependents_e3) == 0  # e2 is filtered out


class TestServingPolicyEndToEnd:
    """End-to-end scenarios proving serving policy enforcement."""

    def test_full_course_generation_excludes_invalid_entities(self):
        """Simulate course generation - only known+validated entities appear in scope."""
        ckb = CompanyKnowledgeBase()

        # Add 5 entities: 3 known, 1 unknown, 1 SHACL-failed
        ckb.add_entity(
            Entity(
                id="e1",
                canonical_name="Concept A",
                entity_type="concept",
                territory="known",
                shacl_validated=True,
            )
        )
        ckb.add_entity(
            Entity(
                id="e2",
                canonical_name="Concept B",
                entity_type="concept",
                territory="known",
                shacl_validated=True,
            )
        )
        ckb.add_entity(
            Entity(
                id="e3",
                canonical_name="Concept C",
                entity_type="concept",
                territory="known",
                shacl_validated=True,
            )
        )

        ckb.entities["e4"] = Entity(
            id="e4",
            canonical_name="Concept D",
            entity_type="concept",
            territory="unknown",
            shacl_validated=True,
        )
        ckb.entities["e5"] = Entity(
            id="e5",
            canonical_name="Concept E",
            entity_type="concept",
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2"],
        )

        # Simulate scope resolution: get all concepts
        all_concepts = ckb.find_entities_by_type("concept")

        # Only 3 should be served
        assert len(all_concepts) == 3
        served_ids = {e.id for e in all_concepts}
        assert served_ids == {"e1", "e2", "e3"}

    def test_relation_graph_respects_policy(self):
        """Simulate relation graph traversal - invalid relations excluded."""
        ckb = CompanyKnowledgeBase()

        # Create entity graph
        for i in range(1, 5):
            ckb.add_entity(
                Entity(id=f"e{i}", canonical_name=f"E{i}", territory="known", shacl_validated=True)
            )

        # Add relations: e1 -> e2 (known), e1 -> e3 (unknown), e2 -> e4 (SHACL-failed)
        ckb.add_relation(
            Relation(
                id="r1",
                source_entity_id="e1",
                target_entity_id="e2",
                relation_type=RelationType.RELATED_TO,
                territory="known",
                shacl_validated=True,
            )
        )

        ckb.relations["r2"] = Relation(
            id="r2",
            source_entity_id="e1",
            target_entity_id="e3",
            relation_type=RelationType.RELATED_TO,
            territory="unknown",
            shacl_validated=True,
        )

        ckb.relations["r3"] = Relation(
            id="r3",
            source_entity_id="e2",
            target_entity_id="e4",
            relation_type=RelationType.RELATED_TO,
            territory="known",
            shacl_validated=False,
            blocking_violations=["BC2"],
        )

        # Get relations for e1 - only r1 should appear
        e1_relations = ckb.get_relations_for_entity("e1")
        assert len(e1_relations) == 1
        assert e1_relations[0].id == "r1"

        # Get relations for e2 - no relations (r3 is excluded)
        e2_relations = ckb.get_relations_for_entity("e2")
        assert len(e2_relations) == 1  # r1 (e1->e2) is still present
        assert e2_relations[0].id == "r1"
