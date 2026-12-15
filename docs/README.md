# Documentation

Start with the four architecture documents, then read the background and research notes as needed.

## Architecture

- [production_target_architecture.md](production_target_architecture.md): the system split, which component owns what, the three canonical data forms (knowledge, course, editor) and the direction for each phase from upload to export.
- [quality_result_definition.md](quality_result_definition.md): the five quality gates (knowledge, retrieval, generation, editing, export) a result must pass.
- [v15_langchain_backend_integration_blueprint.md](v15_langchain_backend_integration_blueprint.md): canonical ownership and runtime contracts between the V15 core, the backend, the tool-calling layer and FalkorDB.
- [editor_agent_retrieval_pipeline_review.md](editor_agent_retrieval_pipeline_review.md): a review of the retrieval and editor flow, with the places where the runtime graph is leaner than the extraction output.

## Background (in Italian)

- [ARCHITECTURE_V2.md](ARCHITECTURE_V2.md): the full product architecture: services, data model, auth, deployment and security.
- [v15_2_architecture.md](v15_2_architecture.md): the knowledge-graph extraction pipeline step by step.
- [PROJECT_PAGE_REDESIGN.md](PROJECT_PAGE_REDESIGN.md): the project page as a live editor, with chat and course preview side by side.
- [DESIGN_SYSTEM.md](DESIGN_SYSTEM.md): the frontend design system: palette, typography and components.

## Reference

- [VOICE_AGENT_CONTRACT.md](VOICE_AGENT_CONTRACT.md) and [example_runtime_package.json](example_runtime_package.json): the runtime package a voice agent consumes to deliver a course.
- [DEPLOY_DOTSOCR.md](DEPLOY_DOTSOCR.md): deploying a dots.ocr service on a GPU host and using it as a parser backend.

## Research

[research/](research/README.md) collects the notes behind ingestion, retrieval, pedagogy and generation quality: entity resolution, prerequisite learning, GraphRAG, chunking, curriculum generation, instructional design and prompt patterns.
