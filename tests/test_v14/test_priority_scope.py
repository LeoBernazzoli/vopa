"""Tests for V17 B1: priority-weighted scope resolution."""

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.scope_resolver import ScopeResolver
from vopa.v14.models.ckb import Entity, EntitySource
from vopa.v14.models.config import Audience, CourseConfig, Scope, ScopeDocument, Structure
from vopa.v14.models.enums import DocumentPriority, Seniority


class _SpyLLM:
    def __init__(self, selected_ids):
        self.selected_ids = selected_ids
        self.last_user_prompt = ""

    def generate_json(self, system_prompt, user_prompt, max_tokens=2048, temperature=0.1):
        self.last_user_prompt = user_prompt
        return {"selected_entity_ids": self.selected_ids}


def _make_ckb_with_primary_supporting() -> tuple[CompanyKnowledgeBase, str, str, str, str]:
    ckb = CompanyKnowledgeBase()
    doc_primary = ckb.register_document(filename="primary.md", title="Primary")
    doc_supporting = ckb.register_document(filename="supporting.md", title="Supporting")

    e_primary = Entity(
        id="ent-primary",
        canonical_name="Entity Primary",
        entity_type="concept",
        definition="Primary",
        importance_score=1.0,
        sources=[EntitySource(document_id=doc_primary.id)],
    )
    e_supporting = Entity(
        id="ent-supporting",
        canonical_name="Entity Supporting",
        entity_type="concept",
        definition="Supporting",
        importance_score=1.0,
        sources=[EntitySource(document_id=doc_supporting.id)],
    )
    ckb.add_entity(e_primary)
    ckb.add_entity(e_supporting)
    return ckb, doc_primary.id, doc_supporting.id, e_primary.id, e_supporting.id


def _make_config(primary_doc_id: str, supporting_doc_id: str) -> CourseConfig:
    return CourseConfig(
        title="Priority Test",
        audience=Audience(role="learner", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=primary_doc_id, priority=DocumentPriority.PRIMARY),
                ScopeDocument(document_id=supporting_doc_id, priority=DocumentPriority.SUPPORTING),
            ]
        ),
        structure=Structure(max_modules=1),
    )


def test_primary_entity_preferred_with_limited_budget(monkeypatch):
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    config = _make_config(primary_doc_id, supporting_doc_id)

    resolver = ScopeResolver(ckb)
    monkeypatch.setattr(resolver, "_calculate_budget", lambda cfg: 1)
    scope = resolver.resolve(config)

    assert primary_eid in scope.included_entity_ids
    assert supporting_eid not in scope.included_entity_ids


def test_supporting_entity_included_when_budget_allows(monkeypatch):
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    config = _make_config(primary_doc_id, supporting_doc_id)

    resolver = ScopeResolver(ckb)
    monkeypatch.setattr(resolver, "_calculate_budget", lambda cfg: 5)
    scope = resolver.resolve(config)

    assert primary_eid in scope.included_entity_ids
    assert supporting_eid in scope.included_entity_ids


def test_no_explicit_priority_weights_default_to_one():
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    # Both documents set to PRIMARY (equivalent/no differentiation)
    config = CourseConfig(
        title="No Priority",
        audience=Audience(role="learner", seniority=Seniority.ENTRY),
        scope=Scope(
            source_documents=[
                ScopeDocument(document_id=primary_doc_id),
                ScopeDocument(document_id=supporting_doc_id),
            ]
        ),
        structure=Structure(max_modules=1),
    )

    resolver = ScopeResolver(ckb)
    resolver._collect_entities_from_scope(config)

    assert resolver._entity_priority_weights[primary_eid] == 1.0
    assert resolver._entity_priority_weights[supporting_eid] == 1.0


def test_llm_prompt_contains_priority_tags():
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    config = _make_config(primary_doc_id, supporting_doc_id)

    spy_llm = _SpyLLM(selected_ids=[primary_eid])
    resolver = ScopeResolver(ckb, llm=spy_llm)
    candidate_ids = sorted(resolver._collect_entities_from_scope(config))
    resolver._llm_select_entities(candidate_ids, budget=1, config=config)

    assert "[PRIMARY]" in spy_llm.last_user_prompt
    assert "[SUPPORTING]" in spy_llm.last_user_prompt
    assert "privilegia entita con tag [PRIMARY]" in spy_llm.last_user_prompt


def test_backward_compat_with_empty_scope_docs_autofills_primary(monkeypatch):
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    config = CourseConfig(
        title="Autofill Scope",
        audience=Audience(role="learner", seniority=Seniority.ENTRY),
        scope=Scope(source_documents=[]),
        structure=Structure(max_modules=1),
    )

    resolver = ScopeResolver(ckb)
    # Avoid trimming side effects; we only want to verify collection/compat behavior.
    monkeypatch.setattr(resolver, "_calculate_budget", lambda cfg: 999)
    scope = resolver.resolve(config)

    assert primary_eid in scope.included_entity_ids
    assert supporting_eid in scope.included_entity_ids
    assert resolver._entity_priority_weights[primary_eid] == 1.0
    assert resolver._entity_priority_weights[supporting_eid] == 1.0


def test_deterministic_select_applies_priority_weight():
    ckb, primary_doc_id, supporting_doc_id, primary_eid, supporting_eid = (
        _make_ckb_with_primary_supporting()
    )
    config = _make_config(primary_doc_id, supporting_doc_id)

    resolver = ScopeResolver(ckb)
    candidate_ids = sorted(resolver._collect_entities_from_scope(config))
    selected = resolver._deterministic_select(candidate_ids, budget=1)

    assert selected == [primary_eid]
