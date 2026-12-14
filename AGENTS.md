# VOPA Agent Instructions

## Scope

VOPA is built as a production system.
Avoid demo-only shortcuts that create a second system or move the codebase away from the production direction.

## Product Goal

VOPA must provide one coherent end-to-end system:

1. upload documents
2. build a usable knowledge layer
3. configure training material through chat
4. generate high-quality learning assets
5. support agentic editing
6. export reliably, with `SCORM` and `PPTX` treated as first-class outputs

## Architecture Target

The production target architecture is:

- `V15 complete` as the domain core
- `backend/` as the product application layer
- `LangChain` as the orchestration and tool-calling runtime
- `FalkorDB + GraphRAG` as the serving retrieval projection

Use this split consistently:

- V15 owns ingestion intelligence, CKB, generation, selective regeneration, review logic, and canonical export quality
- backend owns auth, projects, materials, chat sessions, jobs, SSE, and editor APIs
- LangChain owns planner/orchestrator behavior, tool calling, and future agent expansion
- FalkorDB/GraphRAG provide retrieval capabilities; they are not replaced by LangChain

## First-Class Priorities

The highest-priority product outcomes are:

- source-grounded results
- pedagogically strong generation
- production-safe editing
- reliable `SCORM`
- reliable `PPTX`

`PDF` matters, but `SCORM` is more strategically important, and `PPTX` is essential.

## Quality Standard

A result is high-quality only if it is:

- source-true
- pedagogically right
- structurally valid
- editable without drift
- export-faithful

Always reason about quality through five gates:

1. Knowledge gate
2. Retrieval gate
3. Generation gate
4. Editing gate
5. Export gate

If save/reload/export breaks the result, it is not production quality.

## Editing Rules

Editing is the most architecture-sensitive area.

Non-negotiable rules:

- editing must become server-owned
- frontend may provide UX and optimistic updates, but must not remain the real source of truth for agent edits
- editor context should come from canonical backend state, not only prompt-compressed summaries
- any edit shown in the studio must survive save, reload, and export

## Canonical Objects

The system should converge around three canonical objects:

- `Knowledge Canonical Form` → V15 CKB and its serving projections
- `Course Canonical Form` → V15 course/package state
- `Editor Canonical Form` → backend-facing editable projection derived from canonical course state

Avoid introducing parallel representations unless they clearly map back to these objects.

## Retrieval Rules

Retrieval is not one call.
Treat it as a bundle of capabilities:

- entities
- relations with evidence
- source chunks
- image evidence
- semantic graph querying
- module/section context for editing

When designing agents or APIs, prefer explicit retrieval tools over monolithic chat prompts.

## Product Rules

- Course generation is sequential: each module receives a summary of the previous ones. Never generate the modules of a course in parallel.
- Users configure a course through chat, not forms. The AI acts as the instructional designer.
- Images are chosen by the user: the AI suggests placeholders, it never picks the final image.
- Export is deterministic: the assembler never calls an LLM.
- Every generated module is saved to the database as soon as it exists, so an interrupted run loses nothing.
- The product is desktop-only.
- Design system: Newsreader for content, Inter for UI, never mixed. Editorial style, not SaaS.

## Decision Documents

These documents are the source of truth for architecture decisions:

- `docs/production_target_architecture.md`
- `docs/quality_result_definition.md`
- `docs/editor_agent_retrieval_pipeline_review.md`
- `docs/v15_langchain_backend_integration_blueprint.md`

`docs/ARCHITECTURE_V2.md` remains important background and baseline architecture context, but current work should stay aligned with the production target and quality definition above.

## Working Style

- Communication language: Italian
- Code language: English
- Prefer production-compatible solutions over short-lived hacks
- When forced to choose, preserve canonical state, export fidelity, and edit safety
