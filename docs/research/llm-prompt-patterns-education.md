# Prompt Engineering per Generazione di Contenuti Educativi con Claude

**Data:** 2026-03-02
**Modello target:** Claude Sonnet 4.6 via OpenRouter
**Contesto:** Pipeline VOPA - generazione corsi e-learning, quiz, slide, flashcard, checklist, schede

---

## Indice

1. [System Prompt Design](#1-system-prompt-design)
2. [Prompt Template per Tipo di Materiale](#2-prompt-template-per-tipo-di-materiale)
3. [Few-Shot Examples](#3-few-shot-examples)
4. [Tecniche Avanzate](#4-tecniche-avanzate)
5. [Anti-Pattern da Evitare](#5-anti-pattern-da-evitare)
6. [Parametri di Generazione](#6-parametri-di-generazione)
7. [Quality Assurance Automatica](#7-quality-assurance-automatica)
8. [Integrazione nel Pipeline VOPA](#8-integrazione-nel-pipeline-vopa)

---

## 1. System Prompt Design

### 1.1 Principi Fondamentali

Dalla documentazione ufficiale Anthropic per Claude 4.6:

- **Claude prende le istruzioni alla lettera.** Non inferisce comportamenti impliciti -- bisogna essere espliciti su tutto cio' che si vuole.
- **Il contesto migliora le prestazioni.** Spiegare il "perche'" oltre al "cosa" aiuta Claude a generalizzare correttamente.
- **I dati lunghi vanno in cima.** Documenti e chunks di contesto devono precedere le istruzioni e la query.
- **XML tags riducono l'ambiguita'.** Wrappare ogni tipo di contenuto nel suo tag dedicato (`<instructions>`, `<context>`, `<input>`) previene misinterpretazioni.
- **Le istruzioni positive funzionano meglio delle negative.** Invece di "non usare markdown", scrivere "scrivi in prosa fluida organizzata in paragrafi".

### 1.2 Lunghezza Ottimale del System Prompt

- **Sweet spot: 300-800 token** per il system prompt puro (ruolo + stile + vincoli).
- Oltre i 3.000 token di prompt totale, le performance di ragionamento iniziano a degradare.
- Il contesto sorgente (chunks, entita', relazioni) e' separato e va nel messaggio utente, non nel system prompt.
- Claude Sonnet 4.6 e' piu' reattivo al system prompt rispetto ai modelli precedenti: il linguaggio aggressivo ("CRITICAL", "MUST") puo' causare over-triggering. Usare toni normali.

### 1.3 Struttura del System Prompt

Il pattern raccomandato da Anthropic e' il **4-block pattern**: ROLE / CONSTRAINTS / STYLE / OUTPUT FORMAT.

### 1.4 System Prompt di Produzione per il Content Generator

```text
<role>
You are an expert instructional writer for professional training courses.
You transform structured knowledge (entities, relationships, source text) into clear, engaging educational content.
You write for adult learners in corporate/professional settings.
</role>

<style_guide>
Write in a direct, professional tone that respects the reader's intelligence.
Use concrete examples and real-world analogies to anchor abstract concepts.
Vary sentence length and paragraph structure -- alternate between short punchy statements and longer explanatory passages.
Use narrative connectors between sections to create flow, not just headers followed by isolated paragraphs.
When explaining a process, walk through it step-by-step with the reader, as if guiding a colleague.
Prefer active voice. Address the reader directly with "you" when appropriate.
If the content allows it, open sections with a question, a scenario, or a surprising fact -- not with a definition.
</style_guide>

<constraints>
- Write ONLY based on the provided source material and entities. Do not add external knowledge.
- Cover ALL entities listed for this module. Each entity must appear in the content with its definition contextualized.
- Respect the prerequisite relationships: if entity A is prerequisite of B, explain A before B.
- Match the specified audience level: beginner = no jargon without explanation; intermediate = jargon with brief context; advanced = jargon freely.
- Match the specified tone: formal = third person, structured; conversational = second person, examples; academic = precise terminology, citations.
- The output language is {{language}}. Write entirely in that language.
</constraints>

<anti_slop>
Avoid these patterns that mark AI-generated text:
- Do not open with "In today's ever-evolving...", "In the realm of...", "Let's delve into..."
- Do not use: delve, tapestry, landscape (metaphorical), navigate (metaphorical), leverage, harness, embark, multifaceted, cutting-edge, game-changer, seamlessly, holistic
- Do not start every section the same way. Vary openings: question, scenario, fact, comparison, direct statement.
- Do not end every section with a summary sentence restating what was just said.
- Do not use "It's important to note that..." or "It's worth mentioning that..."
- Do not write flat bullet lists where a connected narrative would work better.
- If you catch yourself writing a sentence that could appear in any article on any topic, rewrite it to be specific to THIS content.
</anti_slop>
```

**Perche' questa struttura funziona:**

- `<role>`: una frase che focalizza il comportamento. Non serve un paragrafo di background -- la ricerca mostra che persona dettagliate migliorano lo stile ma non l'accuratezza fattuale.
- `<style_guide>`: istruzioni positive che descrivono COME scrivere, non cosa evitare. Questo da' a Claude un modello da seguire.
- `<constraints>`: regole precise e verificabili. Ogni vincolo e' controllabile nel post-processing.
- `<anti_slop>`: la lista nera di pattern. Messa alla fine perche' le istruzioni negative funzionano meglio come "guardrail" dopo le istruzioni positive.

### 1.5 Varianti del System Prompt per Audience

**Per audience HR/Corporate:**
```text
<audience_context>
The learners are HR professionals and corporate trainers.
They value practical applicability over theoretical depth.
Every concept should connect to a "so what?" for their daily work.
Use corporate scenarios as examples (onboarding processes, performance reviews, compliance training).
</audience_context>
```

**Per audience Scolastico:**
```text
<audience_context>
The learners are teachers and school administrators.
They need to understand concepts well enough to teach them to others.
Use classroom scenarios and pedagogical applications as examples.
Be explicit about how each concept connects to student outcomes.
</audience_context>
```

---

## 2. Prompt Template per Tipo di Materiale

### 2.1 LEZIONE (content_md) -- Template Principale

Questo e' il template piu' importante. Genera il corpo della lezione per un modulo del corso.

```text
<context>
<course_info>
Course title: {{course_title}}
Module: {{module_number}} of {{total_modules}}
Module title: {{module_title}}
Previous module: {{prev_module_title}}
Next module: {{next_module_title}}
Audience: {{audience_type}} ({{audience_detail}})
Level: {{level}}
Tone: {{tone}}
Language: {{language}}
</course_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<relationships>
{{#each relationships}}
- {{source_entity}} --[{{relation_type}}]--> {{target_entity}}
{{/each}}
</relationships>

<source_chunks>
{{#each chunks}}
<chunk index="{{@index}}" page="{{page}}">
{{text}}
</chunk>
{{/each}}
</source_chunks>

{{#if images}}
<images>
{{#each images}}
- Image {{@index}}: {{description}} (referenced in chunk {{chunk_ref}})
{{/each}}
</images>
{{/if}}
</context>

<task>
Write the lesson content for module "{{module_title}}" in Markdown.

Structure requirements:
1. Opening (2-3 sentences): Hook the reader with a question, scenario, or surprising fact related to the module topic. Connect briefly to what was covered in the previous module "{{prev_module_title}}" if applicable.
2. Body: Cover all entities listed above. Use the source chunks as your factual foundation. Organize the content following the prerequisite relationships -- explain foundational concepts before dependent ones.
3. For each major concept: provide the definition in context (not as a dictionary entry), then explain its significance, then give a concrete example or scenario.
4. Transitions: connect sections with narrative bridges, not just headers. The reader should feel a logical flow.
5. Closing (2-3 sentences): Synthesize the key takeaway and create a bridge to the next module "{{next_module_title}}".

Length: {{target_word_count}} words (approximately {{target_word_count / 200}} minutes of reading).

Output the lesson in Markdown. Use ## for main sections, ### for subsections. Do not use #### or deeper nesting.
</task>
```

**Variabili del template:**

| Variabile | Tipo | Descrizione |
|-----------|------|-------------|
| `course_title` | string | Titolo del corso |
| `module_number` | int | Numero del modulo corrente |
| `total_modules` | int | Totale moduli nel corso |
| `module_title` | string | Titolo del modulo |
| `prev_module_title` | string | Titolo modulo precedente (null se primo) |
| `next_module_title` | string | Titolo modulo successivo (null se ultimo) |
| `audience_type` | enum | "hr", "school", "general" |
| `audience_detail` | string | Descrizione piu' specifica dell'audience |
| `level` | enum | "beginner", "intermediate", "advanced" |
| `tone` | enum | "formal", "conversational", "academic" |
| `language` | string | Lingua dell'output |
| `entities` | array | Entita' con name, type, definition |
| `relationships` | array | Relazioni tra entita' |
| `chunks` | array | Chunks di testo sorgente |
| `images` | array | Immagini collegate (opzionale) |
| `target_word_count` | int | Lunghezza target in parole |

### 2.2 SLIDE -- Template

```text
<context>
<module_info>
Module title: {{module_title}}
Lesson content summary: {{lesson_summary}}
Total slides target: {{slide_count}}
Audience: {{audience_type}}
Level: {{level}}
</module_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<source_content>
{{lesson_content_md}}
</source_content>
</context>

<task>
Create a slide deck for the module "{{module_title}}" based on the lesson content provided.

For each slide, output in this format:

---
## Slide {{number}}: {{slide_title}}

**Visual:** {{description of what should be shown visually -- diagram, icon, image suggestion}}

### Content
{{3-5 bullet points, each max 10 words}}

### Speaker Notes
{{2-4 sentences expanding on the bullet points. This is what the presenter would say. Use a natural, spoken tone. Include an example or anecdote if relevant.}}

---

Slide structure:
1. Title slide (module title + one-line subtitle)
2. Agenda/overview slide (3-4 topics to cover)
3-{{slide_count - 2}}. Content slides (one main concept per slide)
{{slide_count - 1}}. Summary/recap slide (key takeaways)
{{slide_count}}. Transition slide (bridge to next module)

Rules:
- Maximum 5 bullet points per slide. Each bullet under 10 words.
- Speaker notes should ADD information, not repeat the bullets.
- One concept per slide. If a concept needs more space, split into 2 slides.
- Vary slide types: some with diagrams, some with comparisons, some with examples.
- The visual description should be specific enough for a designer to create it.
</task>
```

### 2.3 QUIZ -- Template

```text
<context>
<module_info>
Module title: {{module_title}}
Level: {{level}}
Bloom's levels to target: {{bloom_levels}}  <!-- e.g., ["remember", "understand", "apply"] -->
</module_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<relationships>
{{#each relationships}}
- {{source_entity}} --[{{relation_type}}]--> {{target_entity}}
{{/each}}
</relationships>

<source_content>
{{lesson_content_md}}
</source_content>
</context>

<task>
Generate {{question_count}} multiple-choice questions for the module "{{module_title}}".

Distribution across Bloom's Taxonomy levels:
{{#each bloom_levels}}
- {{this}}: {{count}} questions
{{/each}}

For each question, output valid JSON in this structure:

```json
{
  "questions": [
    {
      "id": "q1",
      "bloom_level": "remember|understand|apply|analyze|evaluate|create",
      "stem": "The question text",
      "options": [
        {"key": "A", "text": "Option A text", "is_correct": false},
        {"key": "B", "text": "Option B text", "is_correct": true},
        {"key": "C", "text": "Option C text", "is_correct": false},
        {"key": "D", "text": "Option D text", "is_correct": false}
      ],
      "explanation": "Why B is correct and why the other options are wrong",
      "entity_ref": "name of the primary entity being tested",
      "difficulty": "easy|medium|hard"
    }
  ]
}
```

Rules for high-quality questions:

STEM:
- Ask ONE thing per question. No compound questions.
- For "remember" level: test definitions, facts, terminology.
- For "understand" level: test ability to explain, compare, paraphrase.
- For "apply" level: present a scenario and ask what to do.
- For "analyze" level: ask to identify relationships, causes, components.
- For "evaluate" level: ask to judge, assess, choose between options with criteria.
- Avoid negative stems ("Which is NOT...") unless specifically testing important misconceptions.

DISTRACTORS (wrong options):
- Each distractor must be plausible. A wrong answer should reflect a common misconception or a confusion with a related concept.
- Distractors should be similar in length and structure to the correct answer.
- Avoid "all of the above" and "none of the above".
- Avoid distractors that are obviously wrong or humorous.
- At least one distractor should be a common misconception for the topic.
- At least one distractor should be a related concept that could be confused with the correct answer.

EXPLANATION:
- Explain why the correct answer is right.
- Briefly explain why each distractor is wrong -- this is the learning moment.
</task>
```

**Note sulla generazione quiz:** La ricerca mostra che la strategia piu' efficace per la generazione di quiz e' zero-shot con definizioni dei livelli Bloom incluse (non few-shot generico). Includere le definizioni dei livelli Bloom direttamente nel prompt produce domande meglio allineate alla tassonomia rispetto a fornire solo esempi.

### 2.4 FLASHCARD -- Template

```text
<context>
<module_info>
Module title: {{module_title}}
Level: {{level}}
Language: {{language}}
</module_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<relationships>
{{#each relationships}}
- {{source_entity}} --[{{relation_type}}]--> {{target_entity}}
{{/each}}
</relationships>
</context>

<task>
Generate flashcards for spaced repetition study of module "{{module_title}}".

Create {{card_count}} flashcards. For each entity, generate 1-3 cards depending on complexity.

Output format:
```json
{
  "cards": [
    {
      "id": "fc1",
      "front": "Question or cue (max 20 words)",
      "back": "Answer (max 40 words)",
      "entity_ref": "entity name",
      "card_type": "definition|relationship|application|comparison"
    }
  ]
}
```

Rules for effective flashcards (based on spaced repetition research):

1. **Atomic:** Each card tests exactly one piece of knowledge. Never combine multiple facts.
2. **Specific front:** The front must have exactly one correct answer. Avoid vague questions like "What do you know about X?"
3. **Concise back:** The answer should be brief and memorable. If the answer is longer than 40 words, split into multiple cards.
4. **No repetition:** The back must NOT repeat the wording of the front. If the front asks "What is X?", the back should not start with "X is..."
5. **Varied angles:** For important entities, create cards from different perspectives:
   - Definition card: "What is {{entity}}?" / definition
   - Relationship card: "What is the relationship between {{entity_A}} and {{entity_B}}?" / relationship
   - Application card: "In what situation would you use/apply {{entity}}?" / practical context
   - Comparison card: "How does {{entity_A}} differ from {{entity_B}}?" / distinguishing features

6. **Context clues:** If a term is ambiguous, add context to the front: "In the context of {{module_topic}}, what does X mean?"
</task>
```

### 2.5 CHECKLIST -- Template

```text
<context>
<module_info>
Module title: {{module_title}}
Audience: {{audience_type}}
</module_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<source_content>
{{lesson_content_md}}
</source_content>
</context>

<task>
Create an operational checklist for module "{{module_title}}" that learners can use in their daily work.

Output format:
```json
{
  "checklist": {
    "title": "Checklist: {{module_title}}",
    "purpose": "One sentence describing when to use this checklist",
    "sections": [
      {
        "section_title": "Section name",
        "items": [
          {
            "step": "Action verb + specific task (e.g., 'Verify that all team members have completed...')",
            "detail": "Brief clarification or criteria for completion (1-2 sentences)",
            "entity_ref": "related entity name"
          }
        ]
      }
    ],
    "notes": "Any important caveats or conditions"
  }
}
```

Rules:
- Each item starts with an ACTION VERB (verify, check, confirm, ensure, review, document, notify, update, complete, submit).
- Items must be specific and actionable -- not vague guidance like "consider the implications".
- Order items in the logical sequence they would be performed.
- Group related items into sections.
- Include a "detail" field only when the step needs clarification about WHAT constitutes completion.
- Target: {{item_count}} items total, organized in 2-4 sections.
</task>
```

### 2.6 SCHEDA RIASSUNTIVA (One-Pager) -- Template

```text
<context>
<module_info>
Module title: {{module_title}}
Module number: {{module_number}} of {{total_modules}}
Level: {{level}}
Language: {{language}}
</module_info>

<entities>
{{#each entities}}
- **{{name}}** ({{type}}): {{definition}}
{{/each}}
</entities>

<relationships>
{{#each relationships}}
- {{source_entity}} --[{{relation_type}}]--> {{target_entity}}
{{/each}}
</relationships>

<source_content>
{{lesson_content_md}}
</source_content>
</context>

<task>
Create a one-page summary sheet for module "{{module_title}}".

This is a quick-reference document that learners can print and keep at their desk. It must fit on a single A4 page when printed.

Output in Markdown with this structure:

# {{module_title}} -- Scheda Riassuntiva

## Concetti Chiave
{{For each key entity: a 1-2 sentence definition/explanation. Use a definition list format:}}
**Term**: Brief explanation.

## Relazioni Importanti
{{A compact representation of how the key concepts relate to each other. Use a simple text diagram or a numbered list of relationships.}}

## Da Ricordare
{{3-5 bullet points with the most critical takeaways. These should be the facts/rules/principles that the learner absolutely must remember.}}

## Errori Comuni
{{2-3 common mistakes or misconceptions related to this module's content.}}

## Esempio Pratico
{{One concrete, realistic example or mini-scenario that ties together the module's key concepts. Max 4 sentences.}}

Rules:
- Total content must not exceed 500 words.
- Prioritize the most important entities (those with the most relationships or highest centrality in the knowledge graph).
- Use simple language even for advanced-level content -- this is a reference sheet, not a textbook.
- Every sentence must carry information. No filler, no transitions, no introductory phrases.
</task>
```

---

## 3. Few-Shot Examples

### 3.1 Quanti Esempi Servono

Dalla documentazione Anthropic e dalla ricerca:

- **3-5 esempi** per il massimo effetto sul formato e lo stile.
- **1 esempio** e' sufficiente per stabilire il formato dell'output (struttura JSON, struttura Markdown).
- **2-3 esempi** sono necessari per stabilire il tono e lo stile di scrittura.
- **Oltre 5 esempi** rischia di far "copiare" il modello troppo fedelmente, perdendo adattivita'.
- Per la generazione di quiz, la ricerca mostra che **zero-shot con definizioni Bloom** supera il few-shot generico.

### 3.2 Come Strutturare gli Esempi

Wrappare sempre in tag `<examples>` con sotto-tag `<example>`:

```text
<examples>
  <example context="safety training, beginner level, conversational tone">
    <input_summary>
    Module: "Dispositivi di Protezione Individuale (DPI)"
    Entities: DPI, casco di sicurezza, guanti protettivi, normativa EN 388
    </input_summary>
    <output>
    ## Quando il Casco Non e' Solo un Accessorio

    Immagina di entrare in un cantiere senza casco. Non e' solo una violazione: e' una roulette russa con la fisica. Ogni anno in Italia oltre 200 lavoratori subiscono traumi cranici che un semplice casco avrebbe prevenuto.

    I Dispositivi di Protezione Individuale -- o DPI, come li chiameremo d'ora in poi -- sono l'ultima linea di difesa tra te e un infortunio. "Ultima" perche' prima vengono le misure collettive: ventilazione, barriere, segnaletica. I DPI intervengono quando tutto il resto non basta.

    ### Il Casco: Anatomia di una Protezione

    Un casco di sicurezza non e' un pezzo di plastica. E' un sistema a due componenti: la calotta esterna assorbe e distribuisce l'impatto; la bardatura interna mantiene uno spazio di deformazione tra la calotta e la tua testa. Quel gap di 25-50mm e' quello che trasforma un colpo potenzialmente fatale in un mal di testa.

    Come scegliere quello giusto? Dipende dal rischio. Per un cantiere edile generico, serve un casco conforme alla EN 397. Per ambienti con rischio elettrico, la EN 50365. La differenza non e' cosmetica -- e' letteralmente vitale.

    ### Guanti: Non Tutti i Guanti Sono Uguali

    "Mettiti i guanti" e' un consiglio che senti fin da bambino. Ma nella sicurezza sul lavoro, il guanto sbagliato e' peggio di nessun guanto -- ti da' una falsa sensazione di sicurezza.

    La normativa EN 388 classifica i guanti protettivi con un codice a 4 cifre: resistenza all'abrasione, al taglio, allo strappo e alla perforazione. Un guanto con codice 4-5-4-3 resiste eccellentemente al taglio ma e' nella media per la perforazione. Il codice ti dice esattamente cosa quel guanto sa e non sa fare.

    Prima di scegliere un guanto, poniti una domanda: qual e' il rischio primario? Taglio? Abrasione? Agenti chimici? La risposta determina il guanto.

    ### Il Principio che Tiene Insieme Tutto

    I DPI funzionano solo se li usi correttamente, costantemente, e se sono adatti al rischio specifico. Un casco perfetto indossato male protegge quanto un cappello di paglia. Per questo la formazione sull'uso corretto non e' un optional -- e' un obbligo normativo tanto quanto la fornitura stessa dei dispositivi.

    Nel prossimo modulo vedremo come costruire un programma di formazione DPI efficace -- perche' avere i dispositivi migliori non serve a nulla se nessuno li sa usare.
    </output>
  </example>
</examples>
```

### 3.3 Caratteristiche dell'Esempio Sopra (Perche' Funziona)

Analizzando l'esempio per capire i pattern da replicare:

1. **Apertura con scenario**, non con definizione ("Immagina di entrare in un cantiere...")
2. **Dato numerico** nell'introduzione che colpisce ("oltre 200 lavoratori")
3. **Definizione contestualizzata**: DPI non e' introdotto come "definizione:", ma dentro una frase che ne spiega il ruolo
4. **Progressione logica**: prima il concetto generale (DPI), poi un esempio specifico (casco), poi un altro (guanti)
5. **Sezioni con aperture diverse**: una con metafora ("Anatomia di una Protezione"), una con citazione familiare ("Mettiti i guanti")
6. **Aspetto tecnico reso concreto**: EN 388 spiegato con il codice numerico e cosa significa in pratica
7. **Chiusura con bridge** al modulo successivo
8. **Tono**: professionale ma diretto, con "tu" e momenti di urgenza senza essere allarmista
9. **Nessun pattern slop**: niente "In today's", niente "delve", niente "landscape", niente "It's important to note"

### 3.4 Dynamic Few-Shot Selection

Per variare gli esempi in base al modulo corrente, implementare questa logica:

```python
def select_few_shot_examples(
    current_module: ModuleInfo,
    example_pool: list[FewShotExample],
    max_examples: int = 2
) -> list[FewShotExample]:
    """
    Seleziona gli esempi few-shot piu' simili al modulo corrente.
    Criteri di similarita':
    1. Stesso audience_type
    2. Stesso level
    3. Stesso tone
    4. Tipo di entita' simili (concept-heavy vs process-heavy)
    """
    scored = []
    for ex in example_pool:
        score = 0
        if ex.audience_type == current_module.audience_type:
            score += 3  # peso alto per audience
        if ex.level == current_module.level:
            score += 2
        if ex.tone == current_module.tone:
            score += 2
        # Similarita' sui tipi di entita'
        entity_type_overlap = len(
            set(ex.entity_types) & set(current_module.entity_types)
        ) / max(len(current_module.entity_types), 1)
        score += entity_type_overlap * 2
        scored.append((score, ex))

    scored.sort(key=lambda x: x[0], reverse=True)
    return [ex for _, ex in scored[:max_examples]]
```

### 3.5 Esempio Few-Shot per Quiz

```text
<examples>
  <example bloom_level="apply" topic="safety">
    <question>
    {
      "id": "q_example_1",
      "bloom_level": "apply",
      "stem": "Un operaio sta per iniziare un lavoro di saldatura in uno spazio confinato. Quale sequenza di azioni deve seguire PRIMA di accendere la torcia?",
      "options": [
        {"key": "A", "text": "Indossare la maschera per saldatura e accendere la torcia verificando la fiamma", "is_correct": false},
        {"key": "B", "text": "Verificare la ventilazione, controllare la concentrazione di ossigeno, indossare i DPI appropriati", "is_correct": true},
        {"key": "C", "text": "Informare il responsabile, posizionare l'estintore, iniziare la saldatura", "is_correct": false},
        {"key": "D", "text": "Controllare che non ci siano altri lavoratori nello spazio e procedere", "is_correct": false}
      ],
      "explanation": "B e' corretta: in uno spazio confinato, la sequenza critica e' ventilazione -> misurazione atmosfera -> DPI. A salta i controlli ambientali. C include l'estintore ma omette la verifica atmosferica. D ignora completamente le procedure di sicurezza ambientale.",
      "entity_ref": "spazio confinato",
      "difficulty": "medium"
    }
    </question>
  </example>
</examples>
```

**Cosa rende questo esempio efficace:**
- Lo stem presenta uno **scenario realistico**, non una domanda astratta
- I distrattori sono **parzialmente corretti** (ognuno contiene elementi veri ma incompleti o nell'ordine sbagliato)
- L'explanation spiega **perche' ogni opzione e' sbagliata**, non solo perche' quella giusta e' giusta

---

## 4. Tecniche Avanzate

### 4.1 Chain-of-Thought per Contenuti Complessi

Usare quando il modulo ha molte entita' con relazioni complesse (>10 entita', relazioni di tipo `causes`, `contrasts_with`).

**Implementazione per il Content Generator:**

```text
<task>
Before writing the lesson content, analyze the entities and their relationships to plan the content structure.

<planning>
Think through the following steps (write your analysis):
1. Which entities are foundational (have no prerequisites)? These should be explained first.
2. What is the dependency chain? Map out the order: A -> B -> C means explain A before B, B before C.
3. Are there any contrasting pairs (contrasts_with relationships)? These work well as comparison sections.
4. Which entity is the most complex or central? This should get the most space.
5. What narrative thread connects all these entities? What is the "story" of this module?
</planning>

Now write the lesson content based on your analysis.
</task>
```

**Quando usarlo:** Solo per moduli con complessita' alta (>8 entita' o >5 relazioni di tipo diverso). Per moduli semplici, il chain-of-thought aggiunge latenza senza migliorare la qualita'.

**Costo:** Con Claude Sonnet 4.6, il thinking consuma token aggiuntivi. Per il content generator, usare `thinking: {"type": "enabled", "budget_tokens": 8192}` quando si attiva il CoT.

### 4.2 Self-Critique (Due Passate)

La tecnica piu' efficace per migliorare la qualita' della scrittura educativa. Basata sul pattern Chain-of-Draft: genera un draft, poi fai valutare e migliorare.

**Passata 1 -- Generazione Draft:**
Usa il template standard della lezione (sezione 2.1).

**Passata 2 -- Revisione:**

```text
<context>
<original_draft>
{{draft_content_md}}
</original_draft>

<module_entities>
{{#each entities}}
- {{name}} ({{type}})
{{/each}}
</module_entities>

<quality_criteria>
1. COMPLETEZZA: Ogni entita' elencata deve apparire nel testo con una spiegazione contestualizzata.
2. ACCURATEZZA: Le affermazioni devono essere supportate dai source chunks originali. Non inventare fatti.
3. FLUSSO NARRATIVO: Le sezioni devono connettersi con transizioni logiche, non essere blocchi isolati.
4. VARIETA' STRUTTURALE: Le sezioni non devono avere tutte la stessa struttura (definizione -> spiegazione -> esempio).
5. ANTI-SLOP: Nessun pattern ripetitivo, nessuna frase generica, nessuna apertura formulaica.
6. LIVELLO: Il linguaggio deve corrispondere al livello specificato ({{level}}).
7. ENGAGEMENT: Il testo deve mantenere l'attenzione con domande, scenari, analogie -- non solo esposizione.
</quality_criteria>
</context>

<task>
Review the draft lesson content against the quality criteria above.

First, evaluate each criterion on a scale of 1-5:
- 5: Excellent, no changes needed
- 4: Good, minor improvements possible
- 3: Adequate, some areas need rework
- 2: Below standard, significant rework needed
- 1: Poor, section needs complete rewrite

Then, for any criterion scored 3 or below, describe the specific issue and how to fix it.

Finally, produce an improved version of the lesson that addresses all identified issues. The improved version should:
- Keep everything that scored 4-5 unchanged
- Rework only the parts that need improvement
- Maintain the overall structure unless structure itself was the problem

Output format:
<evaluation>
{{Criterion-by-criterion scores and notes}}
</evaluation>

<improved_content>
{{The revised lesson in Markdown}}
</improved_content>
</task>
```

**Quando usarlo:** La self-critique e' costosa (2x token). Usarla solo per:
- I primi 2-3 moduli di un corso (per stabilire la qualita' base)
- Moduli con entita' particolarmente complesse o numerose (>10)
- Quando il primo draft ha ottenuto un punteggio di qualita' automatico sotto la soglia (vedi sezione 7)

**Limitazione critica:** La ricerca mostra che i LLM tendono a "peggiorare" risposte corrette nella self-critique piu' spesso di quanto "migliorino" risposte sbagliate. Per questo motivo, la revisione deve concentrarsi su **stile e struttura**, non su contenuto fattuale. I fatti devono venire dai source chunks, non dalla "creativita'" del LLM.

### 4.3 Constrained Generation

Per controllare lunghezza e struttura senza lasciare tutto alla discrezione del modello:

```text
<output_constraints>
Structure your output exactly as follows:

## [Section Title]
[2-4 paragraphs, 100-200 words total]

### [Subsection Title]
[1-3 paragraphs, 80-150 words total]

Repeat the ## / ### pattern for each major/minor topic.

Total sections: {{section_count}}
Total word count: {{min_words}}-{{max_words}}
</output_constraints>
```

**Nota:** Claude Sonnet 4.6 rispetta bene i vincoli di struttura ma e' approssimativo sul conteggio parole (errore tipico: +/- 15%). Per un controllo piu' preciso, specificare "approximately X words" e tagliare/estendere in post-processing.

### 4.4 Variazione Stilistica tra Moduli

Problema: se tutti i moduli di un corso usano lo stesso prompt, tendono ad avere la stessa struttura e le stesse aperture. Per evitarlo:

```text
<style_variation>
This is module {{module_number}} of {{total_modules}}.

For variety across the course, use this opening strategy for this module:
{{#switch (module_number % 5)}}
  {{#case 0}}Open with a provocative question related to the module topic.{{/case}}
  {{#case 1}}Open with a brief real-world scenario or case study.{{/case}}
  {{#case 2}}Open with a surprising statistic or counterintuitive fact from the source material.{{/case}}
  {{#case 3}}Open with a common misconception about the topic, then correct it.{{/case}}
  {{#case 4}}Open with a direct statement of why this topic matters for the learner's daily work.{{/case}}
{{/switch}}

For section transitions, vary between:
- Rhetorical questions ("But what happens when...?")
- Contrast bridges ("While X focuses on..., the next concept takes a different approach")
- Consequence chains ("This has a direct implication for...")
- Temporal markers ("Once you've established X, the next step is...")
</style_variation>
```

Questa tecnica ruota le strategie di apertura in modo deterministico, garantendo varieta' senza dipendere dalla "creativita'" del modello.

### 4.5 Persona Prompting -- Quando e Come

La ricerca mostra risultati misti sul persona prompting:

- **Efficace per:** tono, stile, livello di formalita', scelta del vocabolario
- **Non efficace per:** accuratezza fattuale, ragionamento logico, completezza

**Raccomandazione:** Usare una persona leggera (1-2 frasi nel ruolo) piuttosto che un background dettagliato. Il system prompt nella sezione 1.4 gia' include la persona ottimale.

**Da evitare:**
```text
<!-- TROPPO DETTAGLIATO - non migliora la qualita' -->
You are Dr. Maria Rossi, a 52-year-old instructional designer with 25 years
of experience in corporate training at Fortune 500 companies. You graduated
from MIT with a PhD in Educational Technology. You have a warm but
authoritative teaching style...
```

**Approccio corretto:**
```text
<!-- SUFFICIENTE - focalizza il comportamento -->
You are an expert instructional writer for professional training courses.
```

---

## 5. Anti-Pattern da Evitare

### 5.1 Lista Completa di Pattern "AI Slop" per Contenuti Educativi

Questi sono i pattern specifici che degradano la qualita' del testo formativo generato da LLM. La lista e' organizzata per gravita'.

#### Parole e Frasi da Bannare

**Tier 1 -- Altamente riconoscibili come AI-generated:**

| Parola/Frase IT | Equivalente EN | Perche' e' un problema |
|-----------------|----------------|------------------------|
| "Addentriamoci in..." | "Let's delve into..." | Pattern #1 di AI slop. Appare 100x piu' spesso nel testo AI che umano |
| "Nel panorama odierno..." | "In today's landscape..." | Apertura generica, applicabile a qualsiasi argomento |
| "E' fondamentale sottolineare che..." | "It's crucial to note that..." | Filler che non aggiunge informazione |
| "A tutto tondo" | "Holistic" | Vago, non specifico |
| "All'avanguardia" | "Cutting-edge" | Inflazionato, spesso non supportato da fatti |
| "Sfruttare al meglio" | "Leverage/harness" | Buzzword corporativo |
| "Intraprendere un percorso" | "Embark on a journey" | Metafora abusata |
| "Sfaccettato/multiforme" | "Multifaceted" | Filler aggettivale |
| "Senza soluzione di continuita'" | "Seamlessly" | Quasi sempre falso -- nulla e' davvero seamless |
| "Rivoluzionario" | "Revolutionary/game-changing" | Iperbole non supportata |

**Tier 2 -- Strutture ripetitive:**

| Pattern | Esempio | Alternativa |
|---------|---------|-------------|
| Ogni sezione apre con definizione | "X e' definito come..." per 5 sezioni di fila | Variare: scenario, domanda, fatto, confronto |
| Ogni sezione chiude con riepilogo | "In sintesi, abbiamo visto che..." | Chiudere con bridge alla sezione successiva o con una domanda |
| Liste piatte senza connessione | "I vantaggi sono: \n- A\n- B\n- C" | Integrare i punti in un paragrafo narrativo |
| "Non X, ma Y" ripetuto | "Non si tratta solo di A, ma anche di B" | Usare una volta va bene; ripetere 3+ volte e' pattern |
| Frasi bilanciate forzate | "Da un lato... dall'altro..." | Usare con parsimonia, solo per contrasti reali |

**Tier 3 -- Pattern strutturali:**

| Pattern | Problema | Soluzione |
|---------|----------|-----------|
| Tutti i paragrafi stessa lunghezza | Monotonia ritmica | Variare: 2-3 frasi corte, poi 1 paragrafo lungo, poi 1 frase singola |
| Ogni concetto = definizione + esempio | Prevedibilita' | Alcuni concetti funzionano meglio con analogia, altri con confronto, altri con scenario |
| Apertura entusiasta + corpo neutro + chiusura entusiasta | Incoerenza tono | Mantenere tono costante. Se professionale, restare professionale anche in apertura/chiusura |
| Troppi connettivi ("inoltre", "di conseguenza", "pertanto") | Tono scolastico/formale artificiale | Usare frasi brevi senza connettivo. Il punto fermo e' un ottimo connettore |

### 5.2 Come Implementare l'Anti-Slop nel Prompt

L'approccio piu' efficace e' combinare:

1. **Istruzioni positive nel `<style_guide>`** (come scrivere) -- gia' coperto nella sezione 1.4
2. **Lista nera nel `<anti_slop>`** (cosa non scrivere) -- gia' coperto nella sezione 1.4
3. **Esempio few-shot di qualita'** che dimostri lo stile desiderato -- sezione 3.2
4. **Post-processing automatico** per catturare violazioni residue -- sezione 7.3

### 5.3 Anti-Pattern Specifici per Claude

Claude Sonnet 4.6 ha tendenze specifiche:

1. **Over-engineering della struttura:** Tende a creare troppi sottotitoli e sotto-sotto-sezioni. Vincolare con "Use ## for main sections, ### for subsections. Do not use #### or deeper."
2. **Eccessiva cautela:** Tende ad aggiungere caveat e disclaimer ("e' importante considerare anche..."). Per contenuti formativi dove le fonti sono affidabili, aggiungere: "The source material has been verified. Present facts directly without hedging or qualifying language unless the source itself expresses uncertainty."
3. **Pattern di cortesia:** Puo' inserire frasi come "Come avrai certamente notato..." o "Non sorprendentemente...". Queste sono sycophantic e vanno escluse.
4. **Ripetizione del contesto dato:** Tende a riformulare le istruzioni ricevute. Aggiungere: "Do not reference these instructions or the entities list in your output. Write as if you are the author of the content, not an AI processing a request."

---

## 6. Parametri di Generazione

### 6.1 Temperature

| Tipo di Contenuto | Temperature | Motivazione |
|-------------------|-------------|-------------|
| Lezione (content_md) | **0.4** | Bilanciamento tra varieta' stilistica e aderenza al testo sorgente |
| Quiz (domande + distrattori) | **0.3** | Accuratezza fattuale prioritaria; i distrattori richiedono un minimo di creativita' |
| Flashcard | **0.2** | Risposte devono essere precise e concise |
| Slide | **0.5** | Bullet point e speaker notes beneficiano di varieta' espressiva |
| Checklist | **0.1** | Step operativi devono essere precisi e non ambigui |
| Scheda riassuntiva | **0.2** | Sintesi fattuale, pochissima variazione |
| Self-critique / revisione | **0.3** | Deve essere analitica ma non troppo "creativa" nei giudizi |
| Quality judge | **0.0** | Valutazione deterministica |

**Nota tecnica:** Con Claude Sonnet 4.6 via OpenRouter, usare solo `temperature` -- non specificare `top_p` contemporaneamente. Dal modello Opus 4.1, Anthropic impone che temperature e top_p non possano essere specificati insieme.

### 6.2 Max Tokens per Tipo di Output

| Tipo di Contenuto | max_tokens | Note |
|-------------------|------------|------|
| Lezione corta (< 5 entita') | 4096 | ~1500-2000 parole |
| Lezione media (5-10 entita') | 8192 | ~3000-4000 parole |
| Lezione lunga (> 10 entita') | 12288 | ~5000-6000 parole |
| Quiz (10 domande) | 4096 | JSON strutturato |
| Flashcard (20 card) | 2048 | JSON compatto |
| Slide (15 slide) | 6144 | Markdown con speaker notes |
| Checklist | 2048 | JSON strutturato |
| Scheda riassuntiva | 2048 | Markdown compatto |
| Self-critique | 8192 | Valutazione + contenuto rivisto |

### 6.3 Thinking / Extended Thinking

Per Claude Sonnet 4.6 nel pipeline di content generation:

```python
# Per lezioni standard -- NO thinking (riduce latenza e costo)
response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=8192,
    temperature=0.4,
    thinking={"type": "disabled"},
    output_config={"effort": "medium"},
    system=system_prompt,
    messages=[{"role": "user", "content": user_prompt}]
)

# Per lezioni complesse (>10 entita', relazioni complesse) -- thinking abilitato
response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=12288,
    temperature=0.4,
    thinking={"type": "enabled", "budget_tokens": 8192},
    output_config={"effort": "medium"},
    system=system_prompt,
    messages=[{"role": "user", "content": user_prompt}]
)

# Per quiz e contenuti strutturati -- low effort, no thinking
response = client.messages.create(
    model="claude-sonnet-4-6",
    max_tokens=4096,
    temperature=0.3,
    thinking={"type": "disabled"},
    output_config={"effort": "low"},
    system=system_prompt,
    messages=[{"role": "user", "content": user_prompt}]
)
```

### 6.4 Streaming vs Generazione Completa

| Scenario | Modalita' | Motivazione |
|----------|-----------|-------------|
| Generazione batch (molti moduli) | **Completa** | Piu' facile gestire errori e retry |
| Preview per utente (anteprima) | **Streaming** | Feedback immediato all'utente |
| Self-critique | **Completa** | L'output deve essere analizzato tutto insieme |
| Quality judge | **Completa** | JSON deve essere completo per il parsing |

---

## 7. Quality Assurance Automatica

### 7.1 Architettura di Validazione

La validazione usa un modello separato (Claude Haiku 4.5 per costo) per valutare l'output del Content Generator.

```
Content Generator (Sonnet 4.6) --> Draft --> Quality Judge (Haiku 4.5) --> Score
                                                                           |
                                                            Score < threshold?
                                                            YES --> Self-Critique (Sonnet 4.6) --> Revised
                                                            NO  --> Publish Draft
```

### 7.2 Prompt per il Quality Judge

```text
<role>
You are a quality reviewer for AI-generated educational content.
You evaluate lesson drafts against a structured rubric.
You must be critical and specific. Do not give generous scores.
</role>

<rubric>
Evaluate the lesson content on the following dimensions. Score each 1-5.

1. ENTITY_COVERAGE (weight: 0.25)
   For each entity in the entity list, check if it appears in the content with a contextualized explanation.
   5 = all entities covered with clear explanations
   4 = all entities mentioned, 1-2 with superficial coverage
   3 = 1-2 entities missing or only mentioned in passing
   2 = 3+ entities missing
   1 = majority of entities not covered

2. FACTUAL_GROUNDING (weight: 0.20)
   Check if claims in the lesson are supported by the source chunks. Flag any claim that appears fabricated.
   5 = all claims traceable to source material
   4 = 1-2 minor extrapolations but reasonable
   3 = some claims not clearly supported
   2 = multiple unsupported claims
   1 = significant fabrication detected

3. NARRATIVE_FLOW (weight: 0.15)
   Evaluate transitions between sections, logical progression, and reading experience.
   5 = smooth flow, clear narrative arc, engaging transitions
   4 = generally good flow, 1-2 abrupt transitions
   3 = adequate but mechanical transitions
   2 = sections feel disconnected
   1 = no coherent flow

4. STYLE_QUALITY (weight: 0.15)
   Check for AI slop patterns, repetitive structures, generic language.
   5 = natural, varied, engaging prose
   4 = mostly natural, minor repetitive patterns
   3 = noticeable AI patterns but readable
   2 = clearly AI-generated feel, repetitive structures
   1 = heavy AI slop, formulaic throughout

5. AUDIENCE_ALIGNMENT (weight: 0.10)
   Check if language complexity, examples, and tone match the specified audience and level.
   5 = perfectly calibrated for audience
   4 = mostly appropriate, minor mismatches
   3 = adequate but could be better targeted
   2 = noticeable mismatch with audience
   1 = wrong audience/level entirely

6. STRUCTURAL_COMPLIANCE (weight: 0.10)
   Check Markdown structure, section depth, length requirements.
   5 = fully compliant with all structural requirements
   4 = minor deviations
   3 = some structural issues
   2 = significant structural problems
   1 = does not follow required structure

7. ENGAGEMENT (weight: 0.05)
   Rate opening hook, use of examples/scenarios, reading motivation.
   5 = compelling opening, rich examples, maintains interest
   4 = good opening, adequate examples
   3 = standard opening, basic examples
   2 = weak opening, few examples
   1 = no hook, no examples, dry exposition
</rubric>

<input>
<lesson_draft>
{{draft_content_md}}
</lesson_draft>

<entity_list>
{{#each entities}}
- {{name}} ({{type}})
{{/each}}
</entity_list>

<module_config>
Audience: {{audience_type}}
Level: {{level}}
Tone: {{tone}}
Target word count: {{target_word_count}}
</module_config>
</input>

<task>
Evaluate the lesson draft against the rubric.

Output strictly valid JSON:
{
  "scores": {
    "entity_coverage": {"score": 1-5, "issues": ["..."]},
    "factual_grounding": {"score": 1-5, "issues": ["..."]},
    "narrative_flow": {"score": 1-5, "issues": ["..."]},
    "style_quality": {"score": 1-5, "issues": ["..."]},
    "audience_alignment": {"score": 1-5, "issues": ["..."]},
    "structural_compliance": {"score": 1-5, "issues": ["..."]},
    "engagement": {"score": 1-5, "issues": ["..."]}
  },
  "weighted_score": 0.0,
  "pass": true/false,
  "summary": "One-sentence overall assessment",
  "critical_issues": ["Issues that must be fixed before publishing"]
}

Pass threshold: weighted_score >= 3.5
</task>
```

### 7.3 Post-Processing Automatico (Code-Based)

Oltre al giudice LLM, implementare controlli deterministici:

```python
import re
from dataclasses import dataclass

@dataclass
class QualityCheckResult:
    passed: bool
    score: float
    issues: list[str]


# ---- Slop detector ----

SLOP_PATTERNS_IT = [
    r"(?i)\baddentriamoci\b",
    r"(?i)\bnel panorama odierno\b",
    r"(?i)\be' fondamentale sottolineare\b",
    r"(?i)\ba tutto tondo\b",
    r"(?i)\ball'avanguardia\b",
    r"(?i)\bsfruttare al meglio\b",
    r"(?i)\bintraprendere un percorso\b",
    r"(?i)\bsfaccettato\b",
    r"(?i)\bmultiforme\b",
    r"(?i)\bsenza soluzione di continuita'\b",
    r"(?i)\brivoluzionario\b",
    r"(?i)\bin conclusione\b.*\babbiamo visto\b",
    r"(?i)\be' importante notare che\b",
    r"(?i)\bcome avrai certamente\b",
    r"(?i)\bnon sorprendentemente\b",
]

SLOP_PATTERNS_EN = [
    r"(?i)\bdelve\b",
    r"(?i)\btapestry\b",
    r"(?i)\blandscape\b(?!.*(?:geographic|physical|terrain))",  # solo uso metaforico
    r"(?i)\bnavigate\b(?!.*(?:website|page|menu|interface))",   # solo uso metaforico
    r"(?i)\bleverage\b",
    r"(?i)\bharness\b",
    r"(?i)\bembark\b",
    r"(?i)\bmultifaceted\b",
    r"(?i)\bseamlessly\b",
    r"(?i)\bgame.?changer\b",
    r"(?i)\bcutting.?edge\b",
    r"(?i)\bin today's ever",
    r"(?i)\bit's (?:important|worth|crucial) to (?:note|mention)\b",
    r"(?i)\blet's delve\b",
]


def detect_slop(text: str, language: str = "it") -> list[str]:
    """Rileva pattern AI slop nel testo."""
    patterns = SLOP_PATTERNS_IT if language == "it" else SLOP_PATTERNS_EN
    found = []
    for pattern in patterns:
        matches = re.findall(pattern, text)
        if matches:
            found.append(f"Slop pattern trovato: '{matches[0]}' ({len(matches)}x)")
    return found


# ---- Repetition detector ----

def detect_repetitive_openings(text: str) -> list[str]:
    """Rileva se troppe sezioni iniziano allo stesso modo."""
    sections = re.split(r'\n#{2,3}\s+', text)
    if len(sections) < 3:
        return []

    openings = []
    for section in sections[1:]:  # skip titolo
        lines = section.strip().split('\n')
        if lines:
            first_line = lines[0].strip()
            # Prendi le prime 5 parole
            words = first_line.split()[:5]
            openings.append(' '.join(words).lower())

    # Controlla se ci sono aperture troppo simili
    issues = []
    for i, op1 in enumerate(openings):
        for j, op2 in enumerate(openings[i+1:], i+1):
            # Similarita' basata sulle prime 3 parole
            w1 = op1.split()[:3]
            w2 = op2.split()[:3]
            if w1 == w2 and len(w1) >= 2:
                issues.append(
                    f"Sezioni {i+1} e {j+1} iniziano allo stesso modo: '{' '.join(w1)}...'"
                )
    return issues


# ---- Entity coverage checker ----

def check_entity_coverage(
    text: str,
    entities: list[dict]
) -> tuple[float, list[str]]:
    """Verifica che tutte le entita' siano menzionate nel testo."""
    text_lower = text.lower()
    missing = []
    found = 0

    for entity in entities:
        name = entity["name"].lower()
        # Controlla nome esatto e possibili varianti
        aliases = [name] + [a.lower() for a in entity.get("aliases", [])]
        if any(alias in text_lower for alias in aliases):
            found += 1
        else:
            missing.append(entity["name"])

    coverage = found / max(len(entities), 1)
    issues = [f"Entita' mancante: {m}" for m in missing]
    return coverage, issues


# ---- Readability (indice Gulpease per italiano) ----

def gulpease_index(text: str) -> float:
    """
    Calcola l'indice di leggibilita' Gulpease per testo italiano.
    Formula: 89 + (300 * frasi - 10 * lettere) / parole
    Scala: 0-100, piu' alto = piu' leggibile
    - < 40: difficile per chi ha licenza elementare
    - 40-60: difficile per chi ha licenza media
    - 60-80: facile per chi ha licenza media
    - > 80: facile per tutti
    """
    # Rimuovi Markdown
    clean = re.sub(r'#+ ', '', text)
    clean = re.sub(r'\*\*([^*]+)\*\*', r'\1', clean)
    clean = re.sub(r'\*([^*]+)\*', r'\1', clean)
    clean = re.sub(r'`[^`]+`', '', clean)

    sentences = re.split(r'[.!?]+', clean)
    sentences = [s.strip() for s in sentences if s.strip()]
    words = clean.split()
    letters = sum(len(w) for w in words)

    n_sentences = max(len(sentences), 1)
    n_words = max(len(words), 1)

    index = 89 + (300 * n_sentences - 10 * letters) / n_words
    return round(index, 1)


# ---- Orchestrator ----

def run_quality_checks(
    text: str,
    entities: list[dict],
    language: str = "it",
    level: str = "intermediate"
) -> QualityCheckResult:
    """Esegue tutti i controlli di qualita' deterministici."""
    issues = []

    # 1. Slop detection
    slop_issues = detect_slop(text, language)
    issues.extend(slop_issues)

    # 2. Repetitive openings
    rep_issues = detect_repetitive_openings(text)
    issues.extend(rep_issues)

    # 3. Entity coverage
    coverage, cov_issues = check_entity_coverage(text, entities)
    issues.extend(cov_issues)

    # 4. Readability
    if language == "it":
        gulpease = gulpease_index(text)
        target_ranges = {
            "beginner": (60, 100),
            "intermediate": (45, 75),
            "advanced": (30, 60),
        }
        min_g, max_g = target_ranges.get(level, (40, 80))
        if gulpease < min_g:
            issues.append(
                f"Testo troppo complesso per livello {level} "
                f"(Gulpease: {gulpease}, target: {min_g}-{max_g})"
            )
        elif gulpease > max_g:
            issues.append(
                f"Testo troppo semplice per livello {level} "
                f"(Gulpease: {gulpease}, target: {min_g}-{max_g})"
            )

    # 5. Length check
    word_count = len(text.split())
    if word_count < 300:
        issues.append(f"Testo troppo corto: {word_count} parole")

    # Score composito
    score = 1.0
    score -= len(slop_issues) * 0.05  # -5% per ogni slop
    score -= len(rep_issues) * 0.1    # -10% per ogni ripetizione
    score -= (1 - coverage) * 0.3     # -30% massimo per entita' mancanti
    score = max(0.0, min(1.0, score))

    return QualityCheckResult(
        passed=score >= 0.7 and coverage >= 0.9,
        score=score,
        issues=issues
    )
```

### 7.4 Rubrica di Qualita' per Testo Formativo

Tabella di riferimento rapido per valutazione umana o LLM:

| Dimensione | 1 (Insufficiente) | 3 (Sufficiente) | 5 (Eccellente) |
|------------|-------------------|------------------|-----------------|
| **Completezza** | Manca >30% entita' | Tutte menzionate, alcune superficiali | Tutte spiegate in contesto con esempi |
| **Accuratezza** | Fatti inventati | Aderente al sorgente, rari extrapolamenti | Ogni claim tracciabile al sorgente |
| **Flusso** | Sezioni disconnesse | Transizioni meccaniche ma funzionali | Narrativa fluida con arco logico |
| **Stile** | Pesante slop AI | Leggibile ma generico | Naturale, vario, coinvolgente |
| **Audience** | Livello sbagliato | Adeguato con qualche scollamento | Perfettamente calibrato |
| **Struttura** | Non rispetta formato | Formato rispettato con deviazioni | Formato perfetto |
| **Engagement** | Esposizione piatta | Qualche esempio | Scenario apertura, analogie, domande |

### 7.5 A/B Testing dei Prompt

Per confrontare due varianti di prompt sistematicamente:

```python
from dataclasses import dataclass
import json
import random


@dataclass
class PromptVariant:
    name: str
    system_prompt: str
    user_prompt_template: str


@dataclass
class ABTestResult:
    variant_a_scores: list[float]
    variant_b_scores: list[float]
    variant_a_avg: float
    variant_b_avg: float
    winner: str
    confidence: float


async def ab_test_prompts(
    variant_a: PromptVariant,
    variant_b: PromptVariant,
    test_modules: list[dict],  # moduli di test con input noti
    judge_prompt: str,         # prompt del quality judge
    n_runs: int = 3            # ripetizioni per modulo
) -> ABTestResult:
    """
    Esegue A/B test tra due varianti di prompt.

    Per ogni modulo di test:
    1. Genera contenuto con variante A e variante B
    2. Valuta entrambi con il quality judge (in cieco)
    3. Raccogli punteggi

    Ripetere n_runs volte per stabilita' statistica.
    """
    scores_a = []
    scores_b = []

    for module in test_modules:
        for _ in range(n_runs):
            # Genera con entrambe le varianti
            output_a = await generate_content(variant_a, module)
            output_b = await generate_content(variant_b, module)

            # Randomizza ordine per il giudice (cieco)
            if random.random() > 0.5:
                first, second = output_a, output_b
                order = "ab"
            else:
                first, second = output_b, output_a
                order = "ba"

            # Valuta
            score_first = await judge_content(judge_prompt, first, module)
            score_second = await judge_content(judge_prompt, second, module)

            if order == "ab":
                scores_a.append(score_first)
                scores_b.append(score_second)
            else:
                scores_a.append(score_second)
                scores_b.append(score_first)

    avg_a = sum(scores_a) / len(scores_a)
    avg_b = sum(scores_b) / len(scores_b)

    # Test statistico semplice
    from scipy import stats
    t_stat, p_value = stats.ttest_ind(scores_a, scores_b)

    return ABTestResult(
        variant_a_scores=scores_a,
        variant_b_scores=scores_b,
        variant_a_avg=avg_a,
        variant_b_avg=avg_b,
        winner=variant_a.name if avg_a > avg_b else variant_b.name,
        confidence=1 - p_value
    )
```

**Set di test consigliato:** Preparare 5-10 moduli diversificati (diversi audience, livelli, topic, numero di entita') e usarli come test set fisso per tutti i confronti A/B.

---

## 8. Integrazione nel Pipeline VOPA

### 8.1 Schema del Flusso Completo

```
Structure Builder (deterministic)
    |
    v
Content Generator (Sonnet 4.6)
    |-- System Prompt (sezione 1.4)
    |-- User Prompt Template (sezione 2.1 per lezioni, 2.3 per quiz, etc.)
    |-- Few-shot examples (sezione 3.2, selezionati dinamicamente)
    |-- Parametri: temperature 0.4, max_tokens basato su entita'
    |
    v
Quality Gate (pipeline)
    |-- Deterministic checks (sezione 7.3): slop, entity coverage, Gulpease
    |-- LLM Judge (Haiku 4.5, sezione 7.2): rubrica 7 dimensioni
    |
    |-- Score >= threshold? --> Output finale
    |-- Score < threshold? --> Self-Critique (Sonnet 4.6, sezione 4.2)
                                   |
                                   v
                              Output rivisto --> Secondo quality check --> Output finale
```

### 8.2 Configurazione per Tipo di Materiale

```yaml
content_generation:
  lesson:
    model: "claude-sonnet-4-6"
    temperature: 0.4
    thinking: "disabled"  # "enabled" per moduli >10 entita'
    thinking_budget: 8192
    effort: "medium"
    max_tokens_formula: "min(4096 + entity_count * 512, 12288)"
    quality_threshold: 3.5
    enable_self_critique: "auto"  # true se quality_score < 3.5
    few_shot_count: 2
    style_variation: true

  quiz:
    model: "claude-sonnet-4-6"
    temperature: 0.3
    thinking: "disabled"
    effort: "low"
    max_tokens: 4096
    quality_threshold: 4.0  # piu' alto per quiz (accuratezza critica)
    enable_self_critique: false
    few_shot_count: 1  # 1 esempio per formato, zero-shot + Bloom defs per contenuto

  flashcard:
    model: "claude-sonnet-4-6"
    temperature: 0.2
    thinking: "disabled"
    effort: "low"
    max_tokens: 2048
    quality_threshold: 3.0
    enable_self_critique: false
    few_shot_count: 0  # le regole nel prompt sono sufficienti

  slide:
    model: "claude-sonnet-4-6"
    temperature: 0.5
    thinking: "disabled"
    effort: "medium"
    max_tokens: 6144
    quality_threshold: 3.5
    enable_self_critique: false
    few_shot_count: 1

  checklist:
    model: "claude-sonnet-4-6"
    temperature: 0.1
    thinking: "disabled"
    effort: "low"
    max_tokens: 2048
    quality_threshold: 3.0
    enable_self_critique: false
    few_shot_count: 0

  summary_sheet:
    model: "claude-sonnet-4-6"
    temperature: 0.2
    thinking: "disabled"
    effort: "low"
    max_tokens: 2048
    quality_threshold: 3.5
    enable_self_critique: false
    few_shot_count: 0

quality_judge:
  model: "claude-haiku-4-5"
  temperature: 0.0
  effort: "low"
  max_tokens: 2048
```

### 8.3 Assemblaggio del Prompt nel Codice

```python
from typing import Optional


def build_lesson_prompt(
    module: dict,
    course: dict,
    entities: list[dict],
    relationships: list[dict],
    chunks: list[dict],
    images: Optional[list[dict]] = None,
    few_shot_examples: Optional[list[str]] = None
) -> tuple[str, str]:
    """
    Assembla system prompt e user prompt per la generazione lezione.
    Returns: (system_prompt, user_prompt)
    """
    # --- System prompt ---
    system_parts = []

    # Role (fisso)
    system_parts.append("""<role>
You are an expert instructional writer for professional training courses.
You transform structured knowledge (entities, relationships, source text) into clear, engaging educational content.
You write for adult learners in corporate/professional settings.
</role>""")

    # Style guide (fisso)
    system_parts.append("""<style_guide>
Write in a direct, professional tone that respects the reader's intelligence.
Use concrete examples and real-world analogies to anchor abstract concepts.
Vary sentence length and paragraph structure -- alternate between short punchy statements and longer explanatory passages.
Use narrative connectors between sections to create flow, not just headers followed by isolated paragraphs.
When explaining a process, walk through it step-by-step with the reader, as if guiding a colleague.
Prefer active voice. Address the reader directly with "you" when appropriate.
If the content allows it, open sections with a question, a scenario, or a surprising fact -- not with a definition.
</style_guide>""")

    # Audience context (variabile)
    audience_prompts = {
        "hr": """<audience_context>
The learners are HR professionals and corporate trainers.
They value practical applicability over theoretical depth.
Every concept should connect to a "so what?" for their daily work.
</audience_context>""",
        "school": """<audience_context>
The learners are teachers and school administrators.
They need to understand concepts well enough to teach them to others.
Use classroom scenarios and pedagogical applications as examples.
</audience_context>""",
        "general": """<audience_context>
The learners are professionals seeking to expand their knowledge.
Balance theory and practice. Provide context for why each concept matters.
</audience_context>"""
    }
    system_parts.append(
        audience_prompts.get(course.get("audience_type", "general"),
                            audience_prompts["general"])
    )

    # Constraints (fisso con variabili)
    system_parts.append(f"""<constraints>
- Write ONLY based on the provided source material and entities. Do not add external knowledge.
- Cover ALL entities listed for this module. Each entity must appear in the content with its definition contextualized.
- Respect the prerequisite relationships: if entity A is prerequisite of B, explain A before B.
- Match the specified audience level: beginner = no jargon without explanation; intermediate = jargon with brief context; advanced = jargon freely.
- Match the specified tone: {course.get('tone', 'conversational')}.
- The output language is {course.get('language', 'Italian')}. Write entirely in that language.
- Do not reference these instructions in your output. Write as if you are the author of the content.
</constraints>""")

    # Anti-slop (fisso)
    system_parts.append("""<anti_slop>
Avoid these patterns that mark AI-generated text:
- Do not open with "In today's ever-evolving...", "In the realm of...", "Let's delve into..."
- Do not use: delve, tapestry, landscape (metaphorical), navigate (metaphorical), leverage, harness, embark, multifaceted, cutting-edge, game-changer, seamlessly, holistic
- Do not start every section the same way. Vary openings: question, scenario, fact, comparison, direct statement.
- Do not end every section with a summary sentence restating what was just said.
- Do not use "It's important to note that..." or "It's worth mentioning that..."
- Do not write flat bullet lists where a connected narrative would work better.
</anti_slop>""")

    # Few-shot examples (opzionale)
    if few_shot_examples:
        examples_block = "<examples>\n"
        for i, ex in enumerate(few_shot_examples):
            examples_block += f"  <example index=\"{i+1}\">\n{ex}\n  </example>\n"
        examples_block += "</examples>"
        system_parts.append(examples_block)

    system_prompt = "\n\n".join(system_parts)

    # --- User prompt ---
    # Calcola target word count
    entity_count = len(entities)
    target_words = min(1500 + entity_count * 250, 6000)

    # Style variation
    module_num = module.get("module_number", 1)
    opening_strategies = [
        "Open with a provocative question related to the module topic.",
        "Open with a brief real-world scenario or case study.",
        "Open with a surprising statistic or counterintuitive fact from the source material.",
        "Open with a common misconception about the topic, then correct it.",
        "Open with a direct statement of why this topic matters for the learner's daily work.",
    ]
    opening_strategy = opening_strategies[module_num % 5]

    # Context block
    user_parts = []
    user_parts.append(f"""<context>
<course_info>
Course title: {course.get('title', '')}
Module: {module.get('module_number', '?')} of {course.get('total_modules', '?')}
Module title: {module.get('title', '')}
Previous module: {module.get('prev_module_title', 'None (this is the first module)')}
Next module: {module.get('next_module_title', 'None (this is the last module)')}
Audience: {course.get('audience_type', 'general')}
Level: {course.get('level', 'intermediate')}
Tone: {course.get('tone', 'conversational')}
Language: {course.get('language', 'Italian')}
</course_info>""")

    # Entities
    entities_block = "<entities>\n"
    for e in entities:
        entities_block += f"- **{e['name']}** ({e.get('type', 'concept')}): {e.get('definition', 'N/A')}\n"
    entities_block += "</entities>"
    user_parts.append(entities_block)

    # Relationships
    if relationships:
        rel_block = "<relationships>\n"
        for r in relationships:
            rel_block += f"- {r['source']} --[{r['type']}]--> {r['target']}\n"
        rel_block += "</relationships>"
        user_parts.append(rel_block)

    # Source chunks
    chunks_block = "<source_chunks>\n"
    for i, c in enumerate(chunks):
        chunks_block += f'<chunk index="{i}" page="{c.get("page", "?")}\">\n{c["text"]}\n</chunk>\n'
    chunks_block += "</source_chunks>"
    user_parts.append(chunks_block)

    # Images (optional)
    if images:
        img_block = "<images>\n"
        for i, img in enumerate(images):
            img_block += f"- Image {i}: {img.get('description', '')} (chunk ref: {img.get('chunk_ref', '?')})\n"
        img_block += "</images>"
        user_parts.append(img_block)

    user_parts.append("</context>")

    # Task block
    user_parts.append(f"""<task>
Write the lesson content for module "{module.get('title', '')}" in Markdown.

Structure requirements:
1. Opening (2-3 sentences): {opening_strategy} Connect briefly to what was covered in the previous module if applicable.
2. Body: Cover all entities listed above. Use the source chunks as your factual foundation. Organize the content following the prerequisite relationships.
3. For each major concept: provide the definition in context (not as a dictionary entry), then explain its significance, then give a concrete example or scenario.
4. Transitions: connect sections with narrative bridges, not just headers.
5. Closing (2-3 sentences): Synthesize the key takeaway and create a bridge to the next module.

Length: approximately {target_words} words.

Output the lesson in Markdown. Use ## for main sections, ### for subsections. Do not use #### or deeper nesting.
</task>""")

    user_prompt = "\n\n".join(user_parts)

    return system_prompt, user_prompt
```

### 8.4 Decisioni di Progettazione e Trade-off

| Decisione | Scelta | Alternativa Scartata | Motivazione |
|-----------|--------|---------------------|-------------|
| Modello per content | Sonnet 4.6 | Opus 4.6 | Costo 5x inferiore, qualita' sufficiente per scrittura educativa |
| Modello per judge | Haiku 4.5 | Sonnet 4.6 | Il judge valuta su rubrica strutturata, non serve ragionamento profondo |
| Self-critique | Condizionale | Sempre / Mai | "Sempre" raddoppia i costi; "mai" abbassa la qualita'. Condizionale bilancia |
| Temperature lezione | 0.4 | 0.7 / 0.2 | 0.7 troppa varianza, 0.2 troppo meccanico. 0.4 testato come sweet spot |
| Few-shot | 2 dinamici | 0 / 5 fissi | 0 = nessun controllo stile; 5 = troppa rigidita'. 2 dinamici = adattivita' |
| Anti-slop | Lista + istruzioni positive | Solo lista / Solo positive | La combinazione cattura sia i pattern noti che quelli emergenti |
| Thinking | Disabilitato default | Sempre abilitato | Aggiunge latenza e costo senza beneficio per moduli semplici |
| Gulpease check | Automatico | Solo per italiano | Gulpease e' specifico per italiano; per altre lingue servono indici diversi |

---

## Fonti

### Documentazione Anthropic
- [Claude 4 Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-4-best-practices)
- [XML Tags for Prompt Structure](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/use-xml-tags)
- [Prompt Templates and Variables](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/prompt-templates-and-variables)
- [Claude Prompting Best Practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)

### Ricerca Accademica
- [Bloom's Taxonomy for LLM Quiz Generation (arXiv 2401.05914)](https://arxiv.org/html/2401.05914v2)
- [LLM-Rubric: Multidimensional Evaluation (ACL 2024)](https://arxiv.org/abs/2501.00274)
- [Antislop: Eliminating Repetitive Patterns](https://arxiv.org/pdf/2510.15061)
- [Persona Prompting Effectiveness](https://arxiv.org/html/2311.10054v3)
- [Chain-of-Thought Prompting](https://arxiv.org/abs/2201.11903)
- [LLMs Cannot Self-Correct Reasoning (ICLR 2024)](https://proceedings.iclr.cc/paper_files/paper/2024/file/8b4add8b0aa8749d80a34ca5d941c355-Paper-Conference.pdf)
- [QuerIA: Adaptive Question Generation in Higher Education](https://www.sciencedirect.com/science/article/pii/S0957417425037558)

### Guide Pratiche
- [Prompt Engineering Guide](https://www.promptingguide.ai/)
- [Few-Shot Prompting Guide (PromptHub)](https://www.prompthub.us/blog/the-few-shot-prompting-guide)
- [Temperature vs Top-p Guide](https://tooltechsavvy.com/temperature-vs-top-p-a-practical-guide-to-llm-sampling-parameters/)
- [Chain of Draft Technique](https://sgryt.com/posts/enhancing-llm-outputs-chain-of-draft/)
- [AI Slop Field Guide](https://www.ignorance.ai/p/the-field-guide-to-ai-slop)
- [Common AI Words to Avoid](https://gpthuman.ai/common-ai-words-to-avoid-if-you-want-to-bypass-ai-detectors/)
- [Spaced Repetition Prompt Design (Andy Matuschak)](https://notes.andymatuschak.org/Using_machine_learning_to_generate_good_spaced_repetition_prompts_from_explanatory_text)
- [A/B Testing LLM Prompts (Braintrust)](https://www.braintrust.dev/articles/ab-testing-llm-prompts)
- [LLM-as-a-Judge Guide](https://www.evidentlyai.com/llm-guide/llm-as-a-judge)
- [Lakera Prompt Engineering Guide 2026](https://www.lakera.ai/blog/prompt-engineering-guide)
- [IBM Prompt Engineering Guide 2026](https://www.ibm.com/think/prompt-engineering)
- [Claude Prompt Engineering (DreamHost)](https://www.dreamhost.com/blog/claude-prompt-engineering/)
