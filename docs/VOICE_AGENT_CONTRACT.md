# Voice Agent Integration Contract

This document describes the `CourseRuntimePackage` — the data contract between
the **build-time course generator** and the **runtime voice agent**.

The generator outputs a single JSON file per course. The voice agent loads it
and uses it to drive the conversational lesson.

> See `docs/example_runtime_package.json` for a realistic example produced
> from 3 Italian documents on HACCP, workplace safety, and quality management.

---

## Top-Level Structure

```
CourseRuntimePackage
├── id                     # Unique package ID (UUID)
├── course_config_id       # ID of the CourseConfig that produced this
├── blueprint_id           # ID of the internal CourseBlueprint
├── generated_at           # UTC ISO-8601 timestamp
├── version                # Schema version (currently 1)
├── metadata               # RuntimeMetadata
├── learner_context        # LearnerContext
├── agent_system_prompt    # Global system prompt (string)
├── glossary               # List of GlossaryEntry
├── course_opening         # CourseOpening
├── course_closing         # CourseClosing
└── modules                # List of CourseModule (ordered)
```

---

## Field-by-Field Guide

### `metadata` — RuntimeMetadata

| Field | Type | Description |
|-------|------|-------------|
| `title` | string | Course title. Display/announce to the learner. |
| `language` | string | ISO 639-1 code (e.g. `"it"`). |
| `estimated_duration_minutes` | int | Total course duration. Announce at the start. |
| `total_modules` | int | Number of modules. Use for progress tracking. |
| `difficulty` | string | One of: `base`, `intermediate`, `advanced`, `expert`. |

### `learner_context` — LearnerContext

Use this to adapt tone, vocabulary, and examples.

| Field | Type | Description |
|-------|------|-------------|
| `role` | string | Learner's job role (e.g. "responsabile qualità"). |
| `seniority` | string | One of: `entry`, `mid`, `senior`, `expert`. |
| `assumed_knowledge` | list[string] | Topics the learner already knows. Skip basics for these. |
| `learning_context` | string\|null | Why they're learning (e.g. "Formazione obbligatoria"). |

### `agent_system_prompt`

A **complete system prompt** for the voice agent. Includes:
- Role definition
- Tone and interaction style instructions
- Ground rules (use only CKB facts, be honest about uncertainty, etc.)
- Pacing guidance

Load this as the agent's system prompt for the entire course.

### `glossary` — List of GlossaryEntry

Key terms with definitions. Use for:
- Pronunciation and terminology consistency
- Quick lookups when the learner asks "What does X mean?"
- Grounding definitions in entity source material

| Field | Type | Description |
|-------|------|-------------|
| `term` | string | The term (e.g. "Sistema HACCP"). |
| `definition` | string | Short definition from the source document. |
| `entity_id` | string | CKB entity ID for deeper lookups. |
| `related_terms` | list[string] | Other terms that relate to this one. |
| `usage_example` | string | Excerpt from the source document showing usage. |

### `course_opening` — CourseOpening

Deliver this **before** the first module.

| Field | Type | Description |
|-------|------|-------------|
| `hook_type` | string | Strategy: `scenario`, `question`, `statistic`, `story`. |
| `hook_content` | string | The hook content the agent should deliver. |
| `course_overview` | string | Brief overview of course goals and structure. |
| `estimated_time_announcement` | string | Human-readable duration (e.g. "circa 45 minuti"). |

### `course_closing` — CourseClosing

Deliver this **after** the last module.

| Field | Type | Description |
|-------|------|-------------|
| `summary_points` | list[string] | Key takeaways. Read/paraphrase these. |
| `closing_message` | string | Motivational wrap-up message. |
| `next_steps` | string\|null | Suggested follow-up actions. |

---

## Module Structure — CourseModule

Modules are the main teaching units. Process them in `sequence_order`.

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique module ID. |
| `sequence_order` | int | Delivery order (0-indexed). |
| `title` | string | Module title to announce to the learner. |
| `estimated_duration_minutes` | int | Expected duration. |
| `module_prompt` | string | Module-specific system prompt. Append to the global prompt. |
| `retrieval_context` | RetrievalContext | CKB keys for grounding (see below). |
| `objectives` | list[ModuleObjective] | What the learner should learn. |
| `skeleton` | ConversationSkeleton | Ordered beat sequence (see below). |
| `assessment` | ModuleAssessment | How to assess understanding. |
| `transition_in` | string\|null | Transition text from the previous module. |
| `transition_out` | string\|null | Transition text to the next module. |
| `anticipated_misconceptions` | list[Misconception] | Watch for these errors. |
| `fallbacks` | list[FallbackExplanation] | Re-teaching strategies. |

### `retrieval_context` — RetrievalContext

Use these IDs to fetch content from the CKB at runtime.

| Field | Type | Description |
|-------|------|-------------|
| `primary_entity_ids` | list[string] | Main entities. Load their definitions into context. |
| `context_entity_ids` | list[string] | Background entities for reference. |
| `primary_chunk_ids` | list[string] | Source text chunks for grounding speech. |
| `supporting_chunk_ids` | list[string] | Additional chunks for deeper reference. |

### `objectives` — ModuleObjective

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Objective ID. Referenced by assessment questions. |
| `statement` | string | Human-readable objective. |
| `bloom_level` | string | Cognitive level: `remember`, `understand`, `apply`, `analyze`, `evaluate`, `create`. |
| `entity_ids` | list[string] | CKB entities this objective covers. |
| `verification_method` | string | `question`, `open_response`, or `demonstration`. |
| `verification_prompt` | string | Prompt for verifying this objective. |
| `success_criteria` | string | What constitutes success. |

---

## Conversation Skeleton — Beats

The skeleton is the core of the runtime. Each **beat** is ~30-90 seconds of
dialogue. Process beats in `sequence` order.

### Beat Types

| Type | Purpose | Agent Behaviour |
|------|---------|-----------------|
| `hook` | Engage the learner | Deliver a scenario, question, or surprising fact. |
| `teach` | Present core content | Explain the concept, grounded on `reference_entity_ids`/`reference_chunk_ids`. |
| `example` | Illustrate with examples | Provide a concrete example or case study. |
| `check` | Verify understanding | Ask the learner a question. Use `interaction` for branching. |
| `practice` | Apply knowledge | Pose a scenario. Use `interaction` for branching. |
| `recap` | Summarise key points | Review `required_points` before moving on. |
| `bridge` | Transition between topics | Connect the previous topic to the next one. |

### Beat Fields

| Field | Type | Description |
|-------|------|-------------|
| `id` | string | Unique beat ID. |
| `sequence` | int | Execution order. |
| `type` | string | Beat type (see table above). |
| `agent_directive` | string | What the agent should do in this beat. |
| `reference_entity_ids` | list[string] | CKB entities to ground on. |
| `reference_chunk_ids` | list[string] | CKB chunks to ground on. |
| `required_points` | list[string]\|null | Points that must be covered. |
| `interaction` | BeatInteraction\|null | Branching logic (CHECK/PRACTICE only). |

### BeatInteraction — Adaptive Branching

For `check` and `practice` beats, the `interaction` field contains:

```
interaction
├── prompt                  # Question to ask the learner
├── evaluation_criteria
│   ├── must_mention        # Required key points
│   ├── should_mention      # Desirable points
│   └── red_flags           # Misconception indicators
├── on_correct
│   ├── action              # "next_beat"
│   └── message_hint        # Optional praise message
├── on_partial
│   ├── action              # "repeat" or "next_beat"
│   ├── message_hint        # Optional guidance
│   └── missing_points      # What was missed
└── on_incorrect
    ├── action              # "fallback" or "repeat"
    ├── message_hint        # Optional correction
    └── fallback_id         # ID of a FallbackExplanation
```

The agent should:
1. Deliver the `prompt`
2. Evaluate the response against `evaluation_criteria`
3. Follow the appropriate branch (`on_correct`, `on_partial`, `on_incorrect`)
4. If `fallback_id` is set, deliver the matching `FallbackExplanation`

---

## Assessment

Each module has a `ModuleAssessment` with:

| Field | Type | Description |
|-------|------|-------------|
| `type` | string | `quiz`, `conversational`, or `mixed`. |
| `passing_score` | float | Score threshold (0.0-1.0). |
| `questions` | list\|null | Discrete assessment questions (for `quiz`/`mixed`). |
| `conversational_criteria` | object\|null | Observation criteria (for `conversational`/`mixed`). |

### AssessmentQuestion

| Field | Type | Description |
|-------|------|-------------|
| `question_text` | string | The question to ask. |
| `bloom_level` | string | Cognitive level targeted. |
| `objective_id` | string | Which objective this assesses. |
| `evaluation.correct_answer_key_points` | list[string] | Required answer points. |
| `evaluation.acceptable_variations` | list[string] | Alternative valid phrasings. |
| `evaluation.common_wrong_answers` | list[object] | Wrong answer patterns with `pattern`, `misconception_type`, `correction_hint`. |
| `source_chunk_id` | string | CKB chunk grounding the correct answer. |
| `source_citation` | string | Human-readable citation. |

### ConversationalCriteria

| Field | Type | Description |
|-------|------|-------------|
| `indicators_of_understanding` | list[string] | Behaviours indicating understanding. |
| `minimum_indicators_for_pass` | int | How many indicators needed to pass. |

---

## Misconceptions & Fallbacks

### Misconception

Watch for these during the entire module. When a trigger phrase is detected,
apply the correction proactively.

| Field | Type | Description |
|-------|------|-------------|
| `category` | string | `terminology_confusion`, `oversimplification`, `overgeneralization`, `prior_knowledge_interference`, `procedural_error`. |
| `description` | string | What the misconception is. |
| `trigger_phrases` | list[string] | Learner phrases suggesting this error. |
| `correction_approach` | string | How to correct it. |

### FallbackExplanation

Alternative re-teaching strategies when the learner doesn't understand.

| Field | Type | Description |
|-------|------|-------------|
| `approach` | string | `analogy`, `simplification`, `example`, `decomposition`. |
| `content_hint` | string | Hint for the alternative explanation. |
| `for_entity_ids` | list[string] | Which entities this explains. |
| `reference_chunk_ids` | list[string] | Chunks to ground the fallback on. |

---

## Consumption Workflow

```
1. Load CourseRuntimePackage JSON
2. Set agent_system_prompt as the system prompt
3. Load glossary into lookup table
4. Deliver course_opening (hook → overview → time announcement)
5. For each module in sequence:
   a. Set module_prompt (append to system prompt)
   b. Fetch retrieval_context entities/chunks from CKB
   c. Deliver transition_in (if present)
   d. Process beats in sequence order
      - For interactive beats: use BeatInteraction branching
      - Watch for anticipated_misconceptions throughout
      - Use fallbacks when learner struggles
   e. Run assessment (questions + conversational criteria)
   f. Deliver transition_out (if present)
6. Deliver course_closing (summary → closing → next steps)
```

---

## Dataclass Source

All types are defined in `src/vopa/v14/models/runtime.py`. The dataclasses
are the canonical source of truth — this document provides guidance on how
the voice agent should consume each field.

Enums are defined in `src/vopa/v14/models/enums.py`.
