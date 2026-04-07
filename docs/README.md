# Documentation Index

This repository is presented as a public portfolio slice of VOPA: a source-grounded AI system for learning asset generation with production-oriented architecture.

Start with these documents:

## Canonical Documents

- `docs/production_target_architecture.md`
  Defines the target system split, component ownership, and why the public slice must remain aligned with production.

- `docs/quality_result_definition.md`
  Defines the five quality gates: knowledge, retrieval, generation, editing, and export.

- `docs/v15_langchain_backend_integration_blueprint.md`
  Explains canonical ownership, runtime contracts, and how V15, backend, LangChain, and FalkorDB fit together.

- `docs/editor_agent_retrieval_pipeline_review.md`
  Reviews the current retrieval/editor flow and highlights where runtime behavior is strong, lossy, or transitional.

## Product Framing

- `docs/PROJECT_DIRECTION.md`
  Public-facing product framing for the repository.

## Research Notes

- `docs/research/README.md`
- selected files under `docs/research/`

These notes exist to show applied AI depth behind ingestion, retrieval, pedagogy, and generation quality. They are supporting material, not the main architecture path.

## Background Context

- `docs/ARCHITECTURE_V2.md`

This remains useful background, but current work should stay aligned with the production target architecture and quality definition above.

## Notes on Scope

- The public runnable happy path is `upload -> ingestion -> knowledge layer -> configuration chat -> generation -> PDF export`.
- `SCORM` and `PPTX` remain first-class in the target architecture even though `PDF` is the public runnable default.
- Historical, internal status, and time-boxed execution documents are not the primary reading path for this repository.
