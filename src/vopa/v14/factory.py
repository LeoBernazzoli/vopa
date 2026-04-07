"""Pipeline Factory - Creates configured pipeline instances.

Provides factory functions to wire up ingestion and generation pipelines
with all their dependencies (LLM, embeddings, extractors).

Usage:
    # Production (with LLM + embeddings)
    ingestion = create_ingestion_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
        openai_client=openai_client,
        k_voting=3,
    )
    generation = create_generation_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
    )

    # Test (without LLM)
    ingestion = create_ingestion_pipeline(ckb=ckb)
    generation = create_generation_pipeline(ckb=ckb)
"""

import logging
from typing import Any, Optional

from vopa.v14.config.runtime_profiles import (
    load_concurrency_profile,
    load_model_routing_profile,
)
from vopa.v14.ckb.knowledge_base import CompanyKnowledgeBase
from vopa.v14.ingestion.pipeline import (
    IngestionPipeline,
    SimpleEntityExtractor,
    SimpleRelationExtractor,
)
from vopa.v14.ingestion.entity_validator import EntityValidator
from vopa.v14.generation.pipeline import CourseGenerationPipeline
from vopa.v14.llm import OpenRouterLLMProvider

logger = logging.getLogger(__name__)


def _build_parser(parser: Any = None, ocr_backend: str = "local"):
    """Build parser instance from alias or passthrough parser object."""
    if parser is None:
        return None
    if hasattr(parser, "parse"):
        return parser
    if not isinstance(parser, str):
        raise ValueError(f"Invalid parser value: {parser!r}")

    name = parser.lower()
    if name in {"pymupdf", "adaptive"}:
        from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

        return AdaptiveParser(ocr_backend=ocr_backend)
    if name == "mistral":
        from vopa.v14.ingestion.adaptive_parser import AdaptiveParser

        return AdaptiveParser(ocr_backend="mistral")
    if name == "dotsocr":
        from vopa.v14.ingestion.dotsocr_parser import DotsOCRParser

        if ocr_backend in {"mock", "replicate", "vllm", "http"}:
            backend = ocr_backend
        else:
            backend = "replicate"
        return DotsOCRParser(backend=backend)
    raise ValueError(f"Unknown parser alias: {parser}")


def create_ingestion_pipeline(
    ckb: CompanyKnowledgeBase,
    anthropic_client: Any = None,
    openai_client: Any = None,
    openrouter_api_key: Optional[str] = None,
    model_routing_profile: Any = None,
    concurrency_profile: Any = None,
    k_voting: int = 0,
    embedding_model: str = "text-embedding-3-large",
    parser: Any = None,
    ocr_backend: str = "local",
    normalize_entities: bool = False,
    top_k_entities: int = 50,
    min_entities: int = 20,
    min_occurrences: int = 1,
    fuzzy_threshold: float = 0.85,
    valorize_pass: bool = True,
    enable_ontology_processing: bool = False,
    ontology_mapping_client: Any = None,
    shacl_validator: Any = None,
    cycle_validator: Any = None,
    repair_loop: Any = None,
    ) -> IngestionPipeline:
    """Create a configured IngestionPipeline.

    Args:
        ckb: The Company Knowledge Base instance.
        anthropic_client: Optional Anthropic API client for LLM extraction.
            When provided, uses ClaudeEntityExtractor and ClaudeRelationExtractor.
        openai_client: Optional OpenAI API client for embeddings.
            When provided, generates embeddings during ingestion.
        k_voting: Number of K-voting rounds (0 = disabled, 3 = recommended).
            Only used when anthropic_client is provided.
        embedding_model: OpenAI embedding model name.
        parser: Document parser (string alias or parser object).
        ocr_backend: OCR backend for adaptive parsing.
        normalize_entities: Enable entity normalization and deduplication.
        top_k_entities: Maximum entities to select during normalization.
        min_occurrences: Minimum occurrences for entity selection.
        fuzzy_threshold: Fuzzy matching threshold for entity deduplication.
        valorize_pass: Enable LLM-based entity valorization.
        enable_ontology_processing: Enable WS5 ontology processing stages.
        ontology_mapping_client: Optional ontology mapping client for triple extraction.
        shacl_validator: Optional SHACL validator for ontology constraints.
        cycle_validator: Optional cycle validator for graph validation.
        repair_loop: Optional repair loop for handling validation failures.

    Returns:
        Configured IngestionPipeline instance.
    """
    entity_extractor = None
    relation_extractor = None
    embedding_provider = None
    routing = model_routing_profile or load_model_routing_profile()
    concurrency = concurrency_profile or load_concurrency_profile()

    # Set up LLM-based extractors if client provided
    if anthropic_client is not None:
        from vopa.v14.ingestion.claude_entity_extractor import ClaudeEntityExtractor
        from vopa.v14.ingestion.claude_relation_extractor import ClaudeRelationExtractor

        base_entity_extractor = ClaudeEntityExtractor(
            client=anthropic_client,
            fallback_extractor=SimpleEntityExtractor(),
        )

        # Wrap with K-voting if requested
        if k_voting > 1:
            from vopa.v14.ingestion.kvoting_extractor import KVotingEntityExtractor
            entity_extractor = KVotingEntityExtractor(
                base_extractor=base_entity_extractor,
                k=k_voting,
            )
        else:
            entity_extractor = base_entity_extractor

        relation_extractor = ClaudeRelationExtractor(
            client=anthropic_client,
            fallback_extractor=SimpleRelationExtractor(),
        )
        logger.info(
            f"Ingestion pipeline: Claude extractors"
            f"{f' with K={k_voting} voting' if k_voting > 1 else ''}"
        )
    elif openrouter_api_key:
        from vopa.v14.ingestion.llm_entity_extractor import LLMEntityExtractor
        from vopa.v14.ingestion.llm_relation_extractor import LLMRelationExtractor

        entity_llm = OpenRouterLLMProvider(
            api_key=openrouter_api_key,
            model=routing.ingestion_entity_extraction,
        )
        relation_llm = OpenRouterLLMProvider(
            api_key=openrouter_api_key,
            model=routing.ingestion_relation_extraction,
        )
        entity_extractor = LLMEntityExtractor(
            llm=entity_llm,
            fallback_extractor=SimpleEntityExtractor(),
        )
        relation_extractor = LLMRelationExtractor(
            llm=relation_llm,
            fallback_extractor=SimpleRelationExtractor(),
        )
        logger.info(
            "Ingestion pipeline: OpenRouter extractors "
            "(entities=%s, relations=%s)",
            routing.ingestion_entity_extraction,
            routing.ingestion_relation_extraction,
        )
    else:
        entity_extractor = SimpleEntityExtractor()
        relation_extractor = SimpleRelationExtractor()
        logger.info("Ingestion pipeline: Simple extractors (no LLM)")

    # Set up embedding provider if client provided
    if openai_client is not None:
        from vopa.v14.ingestion.openai_embedding_provider import OpenAIEmbeddingProvider
        embedding_provider = OpenAIEmbeddingProvider(
            client=openai_client,
            model=embedding_model,
        )
        logger.info(f"Ingestion pipeline: OpenAI embeddings ({embedding_model})")

    llm = None
    predicate_verifier_llm = None
    if anthropic_client is not None and normalize_entities:
        from vopa.v14.llm.claude_provider import ClaudeLLMProvider
        llm = ClaudeLLMProvider(client=anthropic_client)
    elif openrouter_api_key and normalize_entities:
        llm = OpenRouterLLMProvider(
            api_key=openrouter_api_key,
            model=routing.generation_default,
        )

    if openrouter_api_key and enable_ontology_processing:
        predicate_verifier_llm = OpenRouterLLMProvider(
            api_key=openrouter_api_key,
            model=routing.ontology_verification,
        )

        from vopa.v14.ontology.cycle_validator import CycleValidator
        from vopa.v14.ontology.mapping_client import OntologyMappingClient
        from vopa.v14.ontology.repair_loop import SHACLRepairLoop
        from vopa.v14.ontology.shacl_validator import SHACLValidator
        from vopa.v14.prompts import PromptManager

        prompt_manager = PromptManager()
        if shacl_validator is None:
            shacl_validator = SHACLValidator()
        if cycle_validator is None:
            cycle_validator = CycleValidator()
        if ontology_mapping_client is None:
            mapping_llm = OpenRouterLLMProvider(
                api_key=openrouter_api_key,
                model=routing.ontology_mapping,
            )
            ontology_mapping_client = OntologyMappingClient(
                llm=mapping_llm,
                prompt_manager=prompt_manager,
            )
        if repair_loop is None:
            repair_llm = OpenRouterLLMProvider(
                api_key=openrouter_api_key,
                model=routing.ontology_repair,
            )
            repair_loop = SHACLRepairLoop(
                llm=repair_llm,
                prompt_manager=prompt_manager,
                shacl_validator=shacl_validator,
                cycle_validator=cycle_validator,
            )

    parser_instance = _build_parser(parser, ocr_backend=ocr_backend)

    return IngestionPipeline(
        ckb=ckb,
        parser=parser_instance,
        entity_extractor=entity_extractor,
        relation_extractor=relation_extractor,
        entity_validator=EntityValidator(),
        embedding_provider=embedding_provider,
        normalize_entities=normalize_entities,
        top_k_entities=top_k_entities,
        min_entities=min_entities,
        min_occurrences=min_occurrences,
        fuzzy_threshold=fuzzy_threshold,
        valorize_pass=valorize_pass,
        llm=llm,
        predicate_verifier_llm=predicate_verifier_llm,
        enable_ontology_processing=enable_ontology_processing,
        ontology_mapping_client=ontology_mapping_client,
        shacl_validator=shacl_validator,
        cycle_validator=cycle_validator,
        repair_loop=repair_loop,
        max_parallel_entity_sections=concurrency.entity_extraction_workers,
        max_parallel_relation_chunks=concurrency.relation_extraction_workers,
        max_parallel_ontology_mapping_chunks=concurrency.ontology_mapping_workers,
        max_parallel_predicate_verification=concurrency.predicate_verification_workers,
        adaptive_concurrency_enabled=concurrency.adaptive_enabled,
        adaptive_min_workers=concurrency.adaptive_min_workers,
        adaptive_max_workers=concurrency.adaptive_max_workers,
        adaptive_error_rate_high=concurrency.adaptive_error_rate_high,
        adaptive_throttle_factor=concurrency.adaptive_throttle_factor,
        adaptive_recovery_factor=concurrency.adaptive_recovery_factor,
    )


def create_generation_pipeline(
    ckb: CompanyKnowledgeBase,
    anthropic_client: Any = None,
    openrouter_api_key: Optional[str] = None,
    generation_model: Optional[str] = None,
    model_routing_profile: Any = None,
) -> CourseGenerationPipeline:
    """Create a configured CourseGenerationPipeline.

    Args:
        ckb: The Company Knowledge Base instance.
        anthropic_client: Optional Anthropic API client for LLM generation.
            When provided, uses ClaudeLLMProvider for richer output.

    Returns:
        Configured CourseGenerationPipeline instance.
    """
    llm = None

    if anthropic_client is not None:
        from vopa.v14.llm.claude_provider import ClaudeLLMProvider
        llm = ClaudeLLMProvider(client=anthropic_client)
        logger.info("Generation pipeline: Claude LLM provider")
    elif openrouter_api_key:
        routing = model_routing_profile or load_model_routing_profile()
        llm = OpenRouterLLMProvider(
            api_key=openrouter_api_key,
            model=generation_model or routing.generation_default,
        )
        logger.info(
            "Generation pipeline: OpenRouter LLM provider (%s)",
            generation_model or routing.generation_default,
        )
    else:
        logger.info("Generation pipeline: Template mode (no LLM)")

    return CourseGenerationPipeline(ckb=ckb, llm=llm)


def create_voice_renderer(
    ckb: CompanyKnowledgeBase,
    anthropic_client: Any = None,
):
    """Create a configured VoiceRenderer.

    Args:
        ckb: The Company Knowledge Base instance.
        anthropic_client: Optional Anthropic API client for LLM rendering.
            When provided, uses ClaudeLLMProvider for richer voice output.

    Returns:
        Configured VoiceRenderer instance.
    """
    from vopa.v14.rendering.voice_renderer import VoiceRenderer

    llm = None

    if anthropic_client is not None:
        from vopa.v14.llm.claude_provider import ClaudeLLMProvider
        llm = ClaudeLLMProvider(client=anthropic_client)
        logger.info("Voice renderer: Claude LLM provider")
    else:
        logger.info("Voice renderer: Template mode (no LLM)")

    return VoiceRenderer(ckb=ckb, llm=llm)


def create_sqlite_store(db_path: Optional[str] = None):
    """Create a SQLiteCKBStore.

    Args:
        db_path: Path to SQLite database. None uses default (~/.vopa/vopa.db).
            Use ":memory:" for testing.

    Returns:
        Configured SQLiteCKBStore instance.
    """
    from vopa.v14.storage.sqlite_store import SQLiteCKBStore
    from vopa.v14.storage.config import get_default_db_path

    path = db_path or str(get_default_db_path())
    return SQLiteCKBStore(path)


def create_ingestion_service(
    store=None,
    ckb: Optional[CompanyKnowledgeBase] = None,
    anthropic_client: Any = None,
    openai_client: Any = None,
    openrouter_api_key: Optional[str] = None,
    k_voting: int = 0,
    db_path: Optional[str] = None,
    normalize_entities: bool = False,
    parser: Any = "pymupdf",
    ocr_backend: str = "local",
    enable_ontology_processing: bool = False,
    ontology_mapping_client: Any = None,
    shacl_validator: Any = None,
    cycle_validator: Any = None,
    repair_loop: Any = None,
):
    """Create an IngestionService with pipeline and store.

    Args:
        store: Optional pre-created CKBStore. If None, creates SQLiteCKBStore.
        ckb: Optional pre-created CKB. If None, creates empty CKB.
        anthropic_client: For LLM extraction.
        openai_client: For embeddings.
        k_voting: K-voting rounds.
        db_path: Database path (only used if store is None).
        normalize_entities: Enable entity normalization and deduplication.
        parser: Document parser (string alias or parser object).
        ocr_backend: OCR backend for adaptive parsing.
        enable_ontology_processing: Enable WS5 ontology processing stages.
        ontology_mapping_client: Optional ontology mapping client for triple extraction.
        shacl_validator: Optional SHACL validator for ontology constraints.
        cycle_validator: Optional cycle validator for graph validation.
        repair_loop: Optional repair loop for handling validation failures.

    Returns:
        Configured IngestionService instance.
    """
    from vopa.v14.services.ingestion_service import IngestionService

    if ckb is None:
        ckb = CompanyKnowledgeBase()
    if store is None:
        store = create_sqlite_store(db_path)

    pipeline = create_ingestion_pipeline(
        ckb=ckb,
        anthropic_client=anthropic_client,
        openai_client=openai_client,
        openrouter_api_key=openrouter_api_key,
        k_voting=k_voting,
        parser=parser,
        ocr_backend=ocr_backend,
        normalize_entities=normalize_entities,
        enable_ontology_processing=enable_ontology_processing,
        ontology_mapping_client=ontology_mapping_client,
        shacl_validator=shacl_validator,
        cycle_validator=cycle_validator,
        repair_loop=repair_loop,
    )
    return IngestionService(pipeline=pipeline, store=store)


def create_generation_service(
    store=None,
    db_path: Optional[str] = None,
    openrouter_api_key: Optional[str] = None,
    generation_model: Optional[str] = None,
):
    """Create a GenerationService with store.

    Args:
        store: Optional pre-created CKBStore. If None, creates SQLiteCKBStore.
        db_path: Database path (only used if store is None).

    Returns:
        Configured GenerationService instance.
    """
    from vopa.v14.services.generation_service import GenerationService

    if store is None:
        store = create_sqlite_store(db_path)
    return GenerationService(
        store=store,
        openrouter_api_key=openrouter_api_key,
        generation_model=generation_model,
    )
