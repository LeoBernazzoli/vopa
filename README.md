# VOPA

Source-grounded AI system for learning asset generation, with production-oriented architecture, retrieval quality, and export reliability.

## Repository Positioning

This repository is being shaped as a public portfolio derivative of the broader VOPA system.

Its purpose is to show:

- retrieval and knowledge-layer design
- grounded generation
- agentic, server-owned editing direction
- quality gates and export reliability
- production-oriented system architecture

It is not meant to present a fake demo stack or a second architecture.

## Public Runnable Slice

The public happy path is intentionally narrow:

1. upload document
2. ingestion
3. knowledge layer
4. configure training material through chat
5. generate learning assets
6. export `PDF`

`PDF` is the runnable default for the public slice.

`SCORM` and `PPTX` remain first-class outputs in the target architecture, codebase, and test strategy. They are not treated as side exports.

## Production Target Architecture

The target split for VOPA is:

- `src/vopa/v14` as the domain core
- `backend/` as the product application layer
- LangChain-oriented orchestration and tool calling in the application runtime
- `FalkorDB + GraphRAG` as the retrieval projection layer

Ownership stays explicit:

- V15/V14 core owns ingestion intelligence, CKB, generation quality, selective regeneration, review logic, and canonical export quality
- backend owns projects, documents, chat sessions, jobs, editor APIs, and export lifecycle
- LangChain owns orchestration and tool calling, not the knowledge layer
- FalkorDB/GraphRAG provide retrieval capability, not canonical truth

## Quality Bar

A result is only high-quality if it is:

- source-true
- pedagogically correct
- structurally valid
- editable without drift
- export-faithful

The working quality gates are:

1. Knowledge gate
2. Retrieval gate
3. Generation gate
4. Editing gate
5. Export gate

If save, reload, or export breaks the result, it is not production quality.

## Canonical Documents

- [Production Target Architecture](docs/production_target_architecture.md)
- [Quality Result Definition](docs/quality_result_definition.md)
- [V15 + LangChain + Backend Integration Blueprint](docs/v15_langchain_backend_integration_blueprint.md)
- [Editor Agent Retrieval Pipeline Review](docs/editor_agent_retrieval_pipeline_review.md)

## Current Status

The repository is being cleaned into a public portfolio shape. The active direction is:

- remove internal-only and local runtime material from the public tree
- narrow the runnable setup to the PDF path
- preserve the real production architecture in docs and code
- harden canonical state, save/reload, and export behavior

## Local Development

Setup and Docker defaults are being narrowed to the public runnable slice.

For now, use the project interpreter for tests:

```bash
python -m pytest -q
```
