"""Phase 1: Scope Resolution - Graph traversal with optional LLM-powered entity selection."""

import logging

from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.generation.output_profiles import get_profile
from vopa.v14.models.blueprint import ResolvedScope
from vopa.v14.models.config import CourseConfig, ScopeDocument
from vopa.v14.models.enums import DocumentPriority
from vopa.v14.prompts import prompt_manager

logger = logging.getLogger(__name__)


class ScopeResolver:
    """Resolves course scope against the CKB.

    When entity count exceeds the budget (max_modules * entities_per_module
    from output format profile), uses LLM to select the most relevant
    entities. Falls back to deterministic selection (importance_score +
    graph degree) when no LLM is available or on LLM error.
    """

    def __init__(
        self,
        ckb: CompanyKnowledgeBase,
        llm=None,
    ) -> None:
        self.ckb = ckb
        self.llm = llm
        self._entity_priority_weights: dict[str, float] = {}

    def resolve(self, config: CourseConfig) -> ResolvedScope:
        """Resolve scope from CourseConfig against the CKB.

        Steps:
        1. Collect entity IDs from primary/supporting documents
        2. Filter by include_topics (if specified)
        3. Remove exclude_topics
        4. Calculate budget and trim if over budget (LLM or deterministic)
        5. Expand with prerequisites
        6. Mark context_topics
        7. Identify assumed prerequisites
        """
        # Step 1: Collect entities from source documents
        all_entity_ids = self._collect_entities_from_scope(config)

        # Step 2: Filter by include_topics (if specified)
        if config.scope.include_topics:
            included: set[str] = set()
            for topic in config.scope.include_topics:
                matched = self.ckb.resolve_topic_to_entity_ids(topic)
                included.update(matched)
            # Only keep entities that match included topics
            all_entity_ids = all_entity_ids.intersection(included) if included else all_entity_ids

        # Step 3: Remove exclude_topics early (before budget)
        excluded_ids: set[str] = set()
        if config.scope.exclude_topics:
            for topic in config.scope.exclude_topics:
                matched = self.ckb.resolve_topic_to_entity_ids(topic)
                excluded_ids.update(matched)
        all_entity_ids -= excluded_ids

        # Step 4: Budget-based trimming
        budget = self._calculate_budget(config)
        if len(all_entity_ids) > budget:
            candidate_ids = sorted(all_entity_ids)
            if self.llm:
                all_entity_ids = set(self._llm_select_entities(candidate_ids, budget, config))
            else:
                all_entity_ids = set(self._deterministic_select(candidate_ids, budget))

        # Step 5: Expand with prerequisites (transitive)
        expanded = self.ckb.get_entity_ids_with_prerequisites(list(all_entity_ids))
        prerequisite_only = set(expanded) - all_entity_ids

        # Step 6: Mark context_topics
        context_ids: set[str] = set()
        if config.scope.context_topics:
            for topic in config.scope.context_topics:
                matched = self.ckb.resolve_topic_to_entity_ids(topic)
                context_ids.update(matched)

        # Final included = all + prerequisites - excluded - context
        included_ids = set(expanded) - excluded_ids - context_ids

        # Prerequisites that the learner should already have (not taught)
        assumed_prereq_ids = prerequisite_only - included_ids - excluded_ids

        scope = ResolvedScope(
            included_entity_ids=sorted(included_ids),
            excluded_entity_ids=sorted(excluded_ids),
            context_entity_ids=sorted(context_ids),
            prerequisite_entity_ids=sorted(assumed_prereq_ids),
        )

        logger.info(
            f"Scope resolved: included={len(scope.included_entity_ids)} "
            f"excluded={len(scope.excluded_entity_ids)} "
            f"context={len(scope.context_entity_ids)} "
            f"prereqs={len(scope.prerequisite_entity_ids)}"
        )
        return scope

    def _calculate_budget(self, config: CourseConfig) -> int:
        """Calculate entity budget from max_modules and output format profile.

        For concept_map format (entities_per_module=None), returns a very
        large number so no trimming occurs.
        """
        profile = get_profile(config.output_format)
        entities_per_module = profile["entities_per_module"]
        if entities_per_module is None:
            # No budget limit (concept_map)
            return 999_999
        return config.structure.max_modules * entities_per_module

    def _collect_entities_from_scope(self, config: CourseConfig) -> set[str]:
        """Collect entity IDs from scope docs and compute priority weights."""
        self._entity_priority_weights = {}

        source_documents = list(config.scope.source_documents or [])
        if not source_documents:
            # Backward compatibility: auto-fill all docs as PRIMARY.
            source_documents = [
                ScopeDocument(
                    document_id=doc_id,
                    priority=DocumentPriority.PRIMARY,
                )
                for doc_id in self.ckb.documents.keys()
            ]

        collected_ids: set[str] = set()
        for scope_doc in source_documents:
            doc_entities = self.ckb.find_entities_for_document(scope_doc.document_id)
            priority = scope_doc.priority
            if not isinstance(priority, DocumentPriority):
                try:
                    priority = DocumentPriority(str(priority))
                except Exception:
                    priority = DocumentPriority.PRIMARY
            priority_weight = 1.0 if priority == DocumentPriority.PRIMARY else 0.5

            for entity in doc_entities:
                collected_ids.add(entity.id)
                # If an entity appears in both supporting and primary documents,
                # keep the stronger (primary) weight.
                current = self._entity_priority_weights.get(entity.id, 0.0)
                self._entity_priority_weights[entity.id] = max(current, priority_weight)

        return collected_ids

    def _build_entity_context(self, entity_ids: list[str]) -> str:
        """Format entities for the LLM prompt."""
        lines = []
        for eid in entity_ids:
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue
            graph_degree = len(self.ckb.get_relations_for_entity(eid))
            definition_part = f" — {entity.definition}" if entity.definition else ""
            weight = self._entity_priority_weights.get(eid, 1.0)
            priority_tag = "[PRIMARY]" if weight >= 1.0 else "[SUPPORTING]"
            lines.append(
                f"- ID: {eid} | Nome: {entity.canonical_name} | "
                f"Tipo: {entity.entity_type} | Priorita: {priority_tag} | Grado grafo: {graph_degree}"
                f"{definition_part}"
            )
        return "\n".join(lines)

    def _llm_select_entities(
        self,
        candidate_ids: list[str],
        budget: int,
        config: CourseConfig,
    ) -> list[str]:
        """Use LLM to select the most relevant entities within budget.

        Falls back to deterministic selection on any error.
        """
        try:
            system_prompt = prompt_manager.get("scope_resolution", "selection_system")
            entity_list = self._build_entity_context(candidate_ids)
            user_prompt = prompt_manager.render(
                "scope_resolution",
                "selection_user",
                course_title=config.title,
                audience_role=config.audience.role,
                audience_seniority=config.audience.seniority.value,
                difficulty=config.structure.difficulty.value,
                budget=budget,
                entity_list=entity_list,
            )
            user_prompt += (
                "\n\nNota: privilegia entita con tag [PRIMARY] "
                "rispetto a [SUPPORTING], a parita di rilevanza didattica."
            )

            result = self.llm.generate_json(
                system_prompt, user_prompt, max_tokens=2048, temperature=0.1
            )

            selected_ids = result.get("selected_entity_ids", [])
            # Filter to only valid candidate IDs
            candidate_set = set(candidate_ids)
            valid_ids = [eid for eid in selected_ids if eid in candidate_set]

            if not valid_ids:
                logger.warning("LLM returned no valid entity IDs, falling back to deterministic")
                return self._deterministic_select(candidate_ids, budget)

            # Respect budget
            return valid_ids[:budget]

        except Exception as e:
            logger.warning(f"LLM scope selection failed ({e}), falling back to deterministic")
            return self._deterministic_select(candidate_ids, budget)

    @staticmethod
    def detect_audience_from_text(text: str) -> str:
        """Detect audience from document text using keyword matching.

        Returns suggested audience role:
        - "studente" if textbook/school keywords found
        - "learner" (generic) otherwise
        """
        lower = text.lower()
        textbook_keywords = [
            "libro di testo",
            "manuale scolastico",
            "capitolo",
            "esercizi",
            "unità didattica",
            "lezione",
            "studente",
            "studenti",
            "scuola",
            "liceo",
            "compito",
            "verifica",
            "interrogazione",
            "paragrafo",
            "volume",
            "pagina",
        ]
        matches = sum(1 for kw in textbook_keywords if kw in lower)
        if matches >= 2:
            return "studente"
        return "learner"

    def _deterministic_select(
        self,
        entity_ids: list[str],
        budget: int,
    ) -> list[str]:
        """Deterministic fallback: sort by importance_score + graph degree, take top budget."""
        scored: list[tuple[str, float]] = []
        for eid in entity_ids:
            entity = self.ckb.get_entity(eid)
            if not entity:
                continue
            graph_degree = len(self.ckb.get_relations_for_entity(eid))
            priority_weight = self._entity_priority_weights.get(eid, 1.0)
            score = (entity.importance_score + graph_degree * 0.1) * priority_weight
            scored.append((eid, score))

        scored.sort(key=lambda x: x[1], reverse=True)
        return [eid for eid, _ in scored[:budget]]
