# VOPA v2 — Architettura Completa

> Documento vivente. Aggiornare ad ogni sessione di lavoro.
> Ultima modifica: 2026-03-02

---

## 1. Visione Prodotto

VOPA trasforma documenti aziendali e scolastici in **materiale didattico completo** attraverso AI.

**Flusso utente:**
1. Upload documenti (PDF, DOCX, MD, HTML)
2. Sistema costruisce Knowledge Graph automaticamente (v15.2.2 KB-first)
3. Utente chatta per definire cosa vuole generare
4. Sistema genera materiale didattico (corsi, quiz, slide, schede, ecc.)
5. Utente modifica/approva in editor visuale
6. Export in formati standard (SCORM, PDF, PPTX, ecc.)

**Target clienti:**
- HR / Learning & Development (formazione aziendale)
- Editori scolastici (libri di testo → materiale digitale)

---

## 2. Knowledge Graph — Architettura

### Decisione: KG per documento, query a livello progetto (no merge pre-computato)

**Perché non KG unico per utente:** contaminazione tra domini diversi, impossibile rimuovere un documento pulitamente.
**Perché non merge layer pre-computato:** complessità enorme (fuzzy matching, sync, ricalcolo), e con 1M token di context window su Claude Sonnet 4.6 il LLM deduplica in contesto senza problemi.

**Soluzione:**
1. **Estrazione** → sempre per documento (v15.2.2 gira su ogni file indipendentemente)
2. **Storage** → ogni documento ha il suo KG con provenance chiara (source of truth immutabile)
3. **Progetto** → seleziona documenti (N:N), nessuna tabella merge
4. **Generazione** → query tutte le entità/relazioni dei doc del progetto, passa al LLM che deduplica implicitamente

```
Documento 1 → KG₁ (80 entità, 40 relazioni, 12 immagini)
Documento 2 → KG₂ (65 entità, 30 relazioni, 8 immagini)
Documento 3 → KG₃ (55 entità, 25 relazioni, 5 immagini)
                    │
         Progetto "Corso Sicurezza"
         seleziona Doc 1 + Doc 2 + Doc 3
                    │
         Query diretta (nessun merge pre-computato):
         SELECT * FROM kg_entities WHERE kg_id IN (KG₁, KG₂, KG₃)
         SELECT * FROM kg_relations WHERE kg_id IN (KG₁, KG₂, KG₃)
                    │
         Al generatore:
         ├── 200 entità raw (con eventuali duplicati cross-doc)
         ├── 95 relazioni (tutte intra-doc)
         ├── 25 immagini
         └── Chunks di testo con embedding (per RAG se servono dettagli)
                    │
         Il LLM vede "DPI" da 3 doc → deduplica naturalmente
         Genera materiale attingendo da tutte le fonti
```

**Cancellare un documento:** elimina KG + rimuovi da project_documents. Nessun ricalcolo merge.

**Perché funziona:** con 1M token di context, filtrare per argomento è un'ottimizzazione (meno costi, meno rumore), non una necessità strutturale.

### Pipeline documento → KG (v15.2.2 KB-first)

```
PDF/DOCX upload
    │
    ├── Text Pipeline (v15.2.2 KB-first, ~5990 righe)
    │   ├── Step 0: Classificazione documento
    │   │   └── Gemini Flash → tipo, dominio, sub_dominio, livello, lingua, confidence
    │   │       (retry con modello diverso se confidence < soglia)
    │   │
    │   ├── Step 1: Estrazione entità (multi-modello × multi-strategia)
    │   │   ├── Modelli: qwen3.5-27b, gemini-2.5-flash, deepseek-v3.2
    │   │   ├── Strategie: per-section, group-2, group-3, group-5, whole-text
    │   │   ├── Parallelo: ThreadPoolExecutor su tutte le combinazioni
    │   │   └── Output: entità raw con provenance (chunk_start/end, page, chapter_id, section_id)
    │   │
    │   ├── Step 2: Pipeline di qualità entità
    │   │   ├── Vote merge (stessa entità da più modelli/strategie → aggregazione)
    │   │   ├── Consolidation (canonical_name + aliases)
    │   │   ├── Similarity resolver v2 (fuzzy matching, soglia > 0.85)
    │   │   ├── Synonym resolver (alias merge)
    │   │   ├── Definition enrichment (grounding su testo sorgente)
    │   │   ├── L1 type normalization → concept|process|actor|artifact|norm|measure|source
    │   │   ├── Filters (min confidence, structural signal)
    │   │   ├── LLM judge (valida entità dubbie)
    │   │   └── Entity cap (limite per documento)
    │   │
    │   ├── Step 3: Relazioni gerarchiche (multi-pass)
    │   │   ├── 3a: Intra-section (entità nella stessa sezione, batch size 12)
    │   │   ├── 3b: Intra-chapter (entità nello stesso capitolo, batch size 18)
    │   │   │   + section context batches (sezioni adiacenti)
    │   │   │   + chapter bridge batches (capitoli consecutivi)
    │   │   ├── 3c: Cross-chapter (top-60 entità strutturali, candidate pairing)
    │   │   ├── 3d: Semantic neighbors (similarity Jaccard, top-5 per entità)
    │   │   └── Chapter context maps (mappa semantica per capitolo con priority_pairs)
    │   │
    │   ├── Step 4: Relazioni globali
    │   │   ├── 4a: Global spine (relazioni strutturali che collegano i capitoli)
    │   │   ├── 4b: Orphan integration (entità isolate → collegate ai hub)
    │   │   └── 4c: External prerequisites (prerequisiti impliciti non nel testo)
    │   │
    │   └── Step 5: Relation judge
    │       ├── Mode single: un giudice valida ogni relazione
    │       └── Mode consensus (C-mode): 3 giudici, majority vote
    │       └── Quality modes: baseline (F1=0.78), b (0.82, default), c (0.88)
    │
    ├── Vision Pipeline (nuovo, da implementare)
    │   ├── Modello visivo scansiona ogni pagina PDF
    │   ├── Identifica immagini (foto, diagrammi, grafici, tabelle)
    │   ├── Ritaglia immagine dal PDF
    │   ├── Genera descrizione testuale (alt-text + contesto didattico)
    │   ├── Collega immagine alle entità del KG
    │   └── Salva: immagine su MinIO + metadata nel KG
    │
    └── Knowledge Graph per documento
        ├── Entità con tassonomia L1:
        │   concept, process, actor, artifact, norm, measure, source
        ├── Relazioni (8 tipi, tutti con evidence_text obbligatoria):
        │   is_a, part_of, prerequisite (hard/soft), causes, uses,
        │   example_of, contrasts_with, related_to
        ├── Provenance per entità:
        │   chunk_start, chunk_end, page, chapter_id, section_id, section_level
        ├── Definition span grounding (evidenza testuale per ogni definizione)
        ├── Chunks di testo (con embedding per similarity search)
        └── Immagini (con descrizione, pagina sorgente, entità collegate)
```

### Checkpoint e resumabilità

La pipeline v15.2.2 salva checkpoint a ogni step (`cp_{tag}_{step}.json`).
Se il worker crasha, può riprendere da dove si era fermato con `--resume-from`.
Steps: `step0 → step1 → step2_merge → step2_consolidate → step2_filter → step2_judge → step2_cap → relations`

### Coverage gap analysis

Dopo l'estrazione, il sistema verifica la copertura del testo:
- Hard fail: >15% del testo non coperto da nessuna entità
- Soft fail: >10%
- Warning: >5%

Questo garantisce che il KG non abbia buchi significativi.

### Nodo immagine nel KG

```json
{
  "type": "image",
  "source_page": 42,
  "source_document_id": "doc_123",
  "minio_path": "images/doc_123/page_42_img_1.png",
  "description": "Diagramma del ciclo di Krebs con le 8 reazioni...",
  "related_entities": ["ciclo_di_krebs", "ATP", "acetil_CoA"],
  "image_type": "diagram",
  "dimensions": {"width": 800, "height": 600}
}
```

### Casi d'uso concreti

**HR carica 5 SOP → 1 corso:** merge automatico, "DPI" presente in 3 documenti diventa un'unica entità forte con contesto da tutte le fonti.

**Editore carica 1 libro → corredo per capitolo:** un solo KG, filtra per sezione/capitolo nella generazione.

**Editore carica libro + guida docente + laboratorio:** merge trova le connessioni (es. "mitosi" nel libro → "esperimento mitosi" nel lab).

---

## 3. Materiale Didattico Generabile

### Principi
- Tutto è modificabile dall'utente dopo la generazione
- Focus sulla **generazione di formazione** basata sulle informazioni estratte dai documenti
- Non siamo un LMS, siamo un **generatore di contenuti formativi** che si integra con LMS esistenti
- Ogni materiale è esportabile in tutti i formati standard

### Generazione immagini
- **Banana Nano 2 Pro** per generare immagini didattiche (supporta testo nelle immagini)
- Immagini estratte dal PDF via vision pipeline (dal KG)
- L'utente può scegliere: immagine dal documento originale, generata da AI, o caricare la propria

### Connessioni strategiche
- Partner ha sviluppato i tutor AI di HUB Scuola (Mondadori Education) — connessione diretta con il più grande editore scolastico italiano
- Possibile integrazione B2B con editori per corredo digitale

---

### 3.1 Catalogo Materiali

Tutti i materiali partono dalla stessa base: il Knowledge Graph costruito dal documento.
La differenza è il **formato di output** e la **struttura pedagogica** applicata.

#### A. Corso E-learning (SCORM)
**Per:** HR, editori, chiunque abbia un LMS
**Cosa è:** Moduli sequenziali con contenuto testuale, immagini, quiz integrati, tracciamento completamento.
**Struttura:**
```
Corso
├── Modulo 1: [titolo]
│   ├── Contenuto (testo + immagini dal KG)
│   ├── Esempio / Caso pratico
│   ├── Quiz di verifica (3-5 domande)
│   └── Riepilogo
├── Modulo 2: [titolo]
│   └── ...
├── Assessment finale
└── Certificato completamento (opzionale)
```
**Export:** SCORM 1.2, SCORM 2004, HTML5

#### B. Verifiche ed Esercizi
**Per:** Editori, docenti
**Cosa è:** Set di domande/esercizi generati dal KG, con griglia di valutazione inclusa.

**Tipi di esercizi:**
- Scelta multipla (con distrattori intelligenti basati su misconception dal KG)
- Vero/Falso (con giustificazione)
- Completamento (fill-the-blank)
- Abbinamento (matching concetto ↔ definizione)
- Risposta aperta (con rubrica di valutazione)
- Ordinamento (metti in sequenza)

**Varianti:**
- **Verifica standard** — su un capitolo/argomento, livello unico
- **Verifica differenziata** — stesso argomento, 3 livelli: base / intermedio / avanzato
- **Verifica di recupero** — su argomenti specifici per studenti insufficienti, livello accessibile ma rigoroso
- **Quiz rapido** — 5-10 domande, formativo (non valutativo), con feedback immediato

**Ogni verifica include:**
- Intestazione (materia, classe, data, argomento, durata)
- Esercizi con punteggio per domanda
- Griglia di valutazione (punteggio → voto)
- Soluzioni per il docente (file separato)

**Export:** PDF, DOCX, SCORM (quiz interattivo), JSON

#### C. Slide / Presentazione
**Per:** HR (trainer in aula), editori (docenti), chiunque faccia formazione blended
**Cosa è:** Deck di slide strutturate per una lezione/sessione formativa.
**Struttura:**
```
Slide deck
├── Titolo + obiettivi della lezione
├── Slide contenuto (concetto + visual)
│   ├── Testo sintetico (bullet point, non muro di testo)
│   ├── Immagine (dal KG o generata)
│   └── Note speaker (testo completo per chi presenta)
├── Slide esercizio / domanda per l'aula
├── Slide riepilogo
└── Slide risorse / approfondimenti
```
**Export:** PPTX, PDF, HTML5

#### D. Mappe Concettuali
**Per:** Editori (corredo digitale), docenti, studenti
**Cosa è:** Visualizzazione strutturata delle relazioni tra concetti chiave.
**Come funziona:** Filtra il KG per capitolo/argomento → layout automatico → nodi = entità, archi = relazioni.
**Export:** SVG, PNG, PDF, HTML interattivo

#### E. Schede / Flashcard
**Per:** Tutti
**Cosa è:** Card sintetiche per ripasso.

**Due formati:**
- **Scheda riassuntiva** — one-pager per argomento: concetti chiave, definizioni, formula/procedura, immagine
- **Flashcard** — fronte (domanda/termine) → retro (risposta/definizione)

**Export:** PDF, JSON (per app di studio), HTML

#### F. Checklist Operative
**Per:** HR (formazione procedurale), aziende
**Cosa è:** Lista step-by-step di una procedura, da usare sul campo.
**Generata da:** Entità di tipo `process` nel KG → sequenza di step con checkbox.
**Export:** PDF, Markdown, HTML

---

### 3.2 Formato Storage — Markdown + JSON

**Principio:** il contenuto che l'utente vede e modifica è **Markdown** (TEXT in PostgreSQL).
I dati strutturati sono **JSON** (JSONB), editati via form UI nel frontend. L'utente non tocca mai JSON raw.

**Perché Markdown:**
- L'utente edita testo formattato naturalmente (heading, bold, liste, immagini)
- Il frontend renderizza un editor WYSIWYG sopra il Markdown
- L'export a PDF/DOCX/HTML parte dal Markdown (conversione banale con librerie standard)
- Il LLM genera Markdown nativamente (zero post-processing)

**Perché JSON per quiz/struttura:**
- Quiz, grading, layout slide → dati strutturati con form-based UI nel frontend
- L'utente aggiunge domande, trascina opzioni, imposta punteggi → il frontend scrive JSON
- Metadata (source entities, timing, bloom level) → gestiti dal sistema, non dall'utente

**Immagini nel Markdown:**
```markdown
![Descrizione immagine](vopa://images/{image_id})
```
Il frontend risolve `vopa://` in presigned URL MinIO. L'utente vede l'immagine inline nell'editor.
Supporta sia immagini estratte dal documento (vision pipeline) che generate da AI (Banana Nano 2 Pro).

**Tre campi per modulo:**
```
material_modules:
├── content_md: TEXT       ← contenuto principale Markdown (lezione, slide, fronte flashcard)
├── notes_md: TEXT         ← contenuto secondario Markdown (note speaker, soluzioni, retro flashcard)
└── assessment: JSONB      ← dati strutturati (quiz, layout, grading) — editato via form UI
```

---

#### 3.2.1 Corso E-learning — Modulo

Ogni modulo = una **lezione completa** con contenuto + quiz di verifica.

**content_md** (ciò che l'utente edita nell'editor):
```markdown
## Dispositivi di Protezione Individuale

I DPI sono attrezzature destinate a essere indossate dal lavoratore
per proteggerlo contro rischi per la sicurezza e la salute.

### Categorie di DPI

Esistono **tre categorie** di DPI, classificate in base al livello
di rischio da cui proteggono:

1. **Categoria I** — Rischi minimi (es. guanti da giardinaggio)
2. **Categoria II** — Rischi significativi (es. casco da cantiere)
3. **Categoria III** — Rischi mortali (es. imbracatura anticaduta)

![Classificazione DPI](vopa://images/img_abc123)

> **Caso pratico:** In un cantiere edile, il capocantiere deve
> verificare che ogni lavoratore indossi DPI di Categoria II o III
> in base alla mansione specifica.

### Punti chiave

- I DPI si dividono in 3 categorie basate sul livello di rischio
- La scelta del DPI dipende dalla valutazione dei rischi (DVR)
- Il datore di lavoro è responsabile della fornitura e formazione
```

**notes_md:** `null` per i corsi (non servono note separate)

**assessment** (quiz di fine modulo — editato via form UI, non come JSON raw):
```json
{
  "questions": [
    {
      "type": "multiple_choice",
      "text_md": "Quale categoria di DPI protegge da **rischi mortali**?",
      "options": [
        "Categoria I — rischi minimi",
        "Categoria II — rischi significativi",
        "Categoria III — rischi mortali"
      ],
      "correct": 2,
      "explanation_md": "La **Categoria III** comprende DPI che proteggono da rischi di morte o danni irreversibili.",
      "points": 2,
      "bloom_level": "remember"
    },
    {
      "type": "true_false",
      "text_md": "Il lavoratore può scegliere di non indossare i DPI se li ritiene scomodi.",
      "correct": false,
      "explanation_md": "L'uso dei DPI è **obbligatorio** (D.Lgs. 81/2008). Il rifiuto è sanzionabile.",
      "points": 1,
      "bloom_level": "understand"
    }
  ]
}
```

Nota: `text_md` e `explanation_md` supportano Markdown inline (bold, italic). Il frontend li renderizza formattati dentro il form editor quiz.

---

#### 3.2.2 Verifiche ed Esercizi

Ogni modulo = una **sezione della verifica** (es. "Sezione A: Scelta multipla").

**content_md** (intestazione e istruzioni della sezione):
```markdown
## Sezione A — Scelta Multipla

Scegli la risposta corretta tra le opzioni proposte.
Ogni domanda vale 2 punti. Tempo consigliato: 15 minuti.
```

**notes_md** (soluzioni per il docente — file separato nell'export):
```markdown
### Soluzioni Sezione A

1. **C** — Categoria III (rischi mortali)
2. **Falso** — L'uso è obbligatorio per legge
3. Abbinamento: guanti→Cat.I, casco→Cat.II, imbracatura→Cat.III
```

**assessment** (domande strutturate):
```json
{
  "questions": [
    {
      "type": "multiple_choice",
      "text_md": "Quale categoria di DPI protegge da **rischi mortali**?",
      "options": ["Categoria I", "Categoria II", "Categoria III"],
      "correct": 2,
      "explanation_md": "...",
      "points": 2
    },
    {
      "type": "fill_blank",
      "text_md": "Il DVR è il documento di _____ dei _____.",
      "blanks": ["valutazione", "rischi"],
      "accept_synonyms": true,
      "points": 1
    },
    {
      "type": "matching",
      "text_md": "Abbina ogni DPI alla sua categoria:",
      "pairs": [
        {"left": "Guanti da giardinaggio", "right": "Categoria I"},
        {"left": "Casco da cantiere", "right": "Categoria II"},
        {"left": "Imbracatura anticaduta", "right": "Categoria III"}
      ],
      "points": 3
    },
    {
      "type": "ordering",
      "text_md": "Metti in ordine le fasi della valutazione dei rischi:",
      "items": ["Identificazione pericoli", "Stima del rischio", "Scelta misure", "Monitoraggio"],
      "correct_order": [0, 1, 2, 3],
      "points": 2
    },
    {
      "type": "open_answer",
      "text_md": "Descrivi le responsabilità del datore di lavoro riguardo ai DPI.",
      "rubric_md": "**Sufficiente (6):** menziona obbligo fornitura.\n**Buono (8):** aggiunge formazione e manutenzione.\n**Ottimo (10):** cita D.Lgs. 81/2008 e sanzioni.",
      "max_points": 10
    }
  ],
  "grading": {
    "total_points": 18,
    "thresholds": [
      {"min_percent": 90, "grade": "10"},
      {"min_percent": 80, "grade": "9"},
      {"min_percent": 70, "grade": "8"},
      {"min_percent": 60, "grade": "7"},
      {"min_percent": 50, "grade": "6"},
      {"min_percent": 0, "grade": "Insufficiente"}
    ]
  }
}
```

**Header della verifica** (nel campo `materials.config`, non nei moduli):
```json
{
  "subject": "Sicurezza sul lavoro",
  "class": "3° anno ITIS",
  "duration_minutes": 60,
  "variant": "standard",
  "generate_solutions": true
}
```

---

#### 3.2.3 Slide / Presentazione

Ogni modulo = una **slide**.

**content_md** (ciò che appare sulla slide):
```markdown
## Categorie di DPI

1. **Categoria I** — Rischi minimi
2. **Categoria II** — Rischi significativi
3. **Categoria III** — Rischi mortali

![Piramide rischi DPI](vopa://images/img_xyz789)
```

**notes_md** (note speaker — visibili solo a chi presenta):
```markdown
Spiegare che la classificazione segue il Regolamento EU 2016/425.

Fare un esempio pratico per ogni categoria chiedendo ai partecipanti
di identificare i DPI che usano quotidianamente.

Tempo stimato per questa slide: 3 minuti.
```

**assessment** (layout e tipo slide):
```json
{
  "layout": "title_and_content",
  "transition": "fade",
  "background": null
}
```

Layout possibili: `title_only`, `title_and_content`, `two_columns`, `image_full`, `quote`, `question`, `recap`.

---

#### 3.2.4 Mappe Concettuali

Le mappe sono **interamente strutturali** — non hanno Markdown perché sono grafi visuali.

**content_md:** `null` (la mappa è definita dai dati strutturati)

**notes_md:** `null`

**assessment** (nodi e archi della mappa):
```json
{
  "nodes": [
    {"id": "n1", "label": "DPI", "type": "concept", "x": 400, "y": 200, "size": "large"},
    {"id": "n2", "label": "Categoria I", "type": "concept", "x": 200, "y": 400},
    {"id": "n3", "label": "Categoria II", "type": "concept", "x": 400, "y": 400},
    {"id": "n4", "label": "Categoria III", "type": "concept", "x": 600, "y": 400}
  ],
  "edges": [
    {"from": "n1", "to": "n2", "label": "include", "type": "is_a"},
    {"from": "n1", "to": "n3", "label": "include", "type": "is_a"},
    {"from": "n1", "to": "n4", "label": "include", "type": "is_a"}
  ],
  "layout": "hierarchical"
}
```

Per le mappe, il modulo è **uno solo** (l'intera mappa). L'editing avviene via editor visuale drag-and-drop, non testo.

---

#### 3.2.5 Schede / Flashcard

Ogni modulo = una **card**.

**Scheda riassuntiva** (one-pager):
```
content_md:  il contenuto completo della scheda (definizioni, formule, immagini)
notes_md:    null
assessment:  null
```

**Flashcard** (fronte/retro):
```
content_md:  fronte (domanda o termine)
notes_md:    retro (risposta o definizione)
assessment:  null
```

Esempio flashcard:
- **content_md:** `Quali sono le tre categorie di DPI?`
- **notes_md:** `**Categoria I** (rischi minimi), **Categoria II** (rischi significativi), **Categoria III** (rischi mortali). Classificazione secondo Regolamento EU 2016/425.`

---

#### 3.2.6 Checklist Operativa

Ogni modulo = uno **step** della procedura.

**content_md** (descrizione dello step):
```markdown
### Step 3 — Verifica integrità DPI

- [ ] Controllare visivamente che il casco non presenti crepe o deformazioni
- [ ] Verificare che le cinghie dell'imbracatura non siano logore
- [ ] Controllare la data di scadenza sul DPI
- [ ] Se il DPI è danneggiato, **sostituirlo immediatamente**
```

**notes_md** (dettagli operativi aggiuntivi):
```markdown
Riferimento normativo: D.Lgs. 81/2008, Art. 77, comma 4.
Frequenza consigliata: prima di ogni utilizzo.
Responsabile: preposto di area.
```

**assessment:** `null`

---

#### 3.2.7 Riepilogo formato per tipo

| Tipo materiale | content_md | notes_md | assessment |
|---|---|---|---|
| **Corso** | Testo lezione | — | Quiz fine modulo |
| **Verifica** | Intestazione sezione | Soluzioni docente | Domande + grading |
| **Slide** | Contenuto slide | Note speaker | Layout slide |
| **Mappa** | — | — | Nodi + archi |
| **Flashcard** | Fronte card | Retro card | — |
| **Checklist** | Step con checkbox | Note operative | — |

---

### 3.3 Knowledge Base Pedagogica — La scienza nel sistema

La ricerca L&D non resta in documenti di riferimento — diventa **configurazione e codice** a 4 livelli.

```
docs/research/                          config/generation/
├── learning-science-retention.md       ├── pedagogical_rules.yaml
├── instructional-design-frameworks.md  ├── bloom_taxonomy.yaml
├── enterprise-ld-assessment.md    →    ├── tone_profiles.yaml
├── educational-copywriting.md          ├── quality_rubric.yaml
└── llm-prompt-patterns-education.md    ├── prompts/
                                        │   ├── base_writer.md
RICERCA (reference)                     │   ├── course_module.md
                                        │   ├── quiz_generator.md
                                        │   ├── slide.md
                                        │   ├── flashcard.md
                                        │   └── checklist.md
                                        └── few_shot_examples/
                                            ├── course_module_gold.md
                                            ├── quiz_gold.json
                                            └── slide_gold.md

                                        SISTEMA (eseguibile)
```

#### Livello 1 — Structure Builder (deterministico, config-driven)

File: `config/generation/pedagogical_rules.yaml`

```yaml
# Regole derivate dalla ricerca — il Structure Builder le legge e le applica

cognitive_load:
  max_entities_per_module: 7          # Miller's 7±2 (Cognitive Load Theory)
  max_new_concepts_per_module: 3      # Germane load: non più di 3 concetti nuovi
  min_review_concepts: 1              # Almeno 1 concetto dal modulo precedente (spacing)

module_duration:
  target_minutes: 8                   # Microlearning: 5-12 min ottimale
  max_minutes: 15                     # Oltre 15 min: attenzione crolla
  min_minutes: 3                      # Sotto 3 min: troppo frammentato

bloom_progression:
  enforce: true                       # Moduli ordinati per livello Bloom crescente
  mapping:                            # Relazione tipo entità → livello Bloom
    definition: remember
    concept: understand
    process: apply
    analysis: analyze
    evaluation: evaluate
    creation: create

scaffolding:
  prerequisite_respect: strict        # Mai un modulo prima dei suoi prerequisiti
  ordering: simple_to_complex         # Entità con meno relazioni → prima
  review_spacing:                     # Ripetizione spaziata tra moduli
    mention_after_1_module: true      # Richiamo nel modulo successivo
    quiz_after_3_modules: true        # Quiz di ripasso ogni 3 moduli

gagne_module_template:                # Gagné's 9 Events → struttura di ogni modulo
  sections:
    - gain_attention                  # Hook: domanda provocatoria, scenario, fatto sorprendente
    - state_objectives                # "In questo modulo imparerai a..."
    - recall_prior                    # Link al modulo precedente, concetti già visti
    - present_content                 # Contenuto principale (testo, immagini, esempi)
    - provide_guidance                # Suggerimenti, mnemoniche, analogie
    - elicit_performance              # Mini-esercizio inline o domanda riflessiva
    - provide_feedback                # Risultato dell'esercizio + spiegazione
    - assess_performance              # Quiz di fine modulo
    - enhance_transfer                # "Come applicare questo nella pratica" + link modulo successivo

constructive_alignment:
  enforce: true                       # Ogni modulo: obiettivo ↔ contenuto ↔ assessment allineati
  objective_verbs_per_bloom:          # Verbi azione per learning objectives
    remember: [elencare, definire, identificare, riconoscere]
    understand: [spiegare, descrivere, confrontare, riassumere]
    apply: [applicare, utilizzare, calcolare, dimostrare]
    analyze: [analizzare, distinguere, classificare, collegare]
    evaluate: [valutare, giudicare, argomentare, criticare]
    create: [progettare, creare, proporre, pianificare]
```

#### Livello 2 — Prompt System (istruzioni per il LLM)

Il LLM riceve prompt costruiti da template + config. Non un prompt fisso — un prompt assemblato.

```
PROMPT FINALE = base_writer.md
             + {material_type}_template.md
             + tone_profile[config.audience]
             + few_shot_example (opzionale)
             + module_context (entità, chunks, posizione)
```

File: `config/generation/prompts/base_writer.md` (personalità base, sempre incluso)

```markdown
You are an expert instructional designer and educational writer.

WRITING RULES:
- Write in {language}, {tone_profile} register
- Use second person ("tu/voi") for direct engagement
- Start every module with a hook: question, scenario, surprising fact
- Use concrete examples from the source material, not generic ones
- Explain WHY before HOW — motivation before procedure
- One idea per paragraph, max 4 lines per paragraph
- Use analogies for abstract concepts
- Vary sentence structure (don't repeat the same pattern)

ANTI-PATTERNS (never do these):
- Never start with "In questo modulo vedremo..." (boring)
- Never use "È fondamentale", "È importante sottolineare", "In conclusione"
- Never write generic lists without connecting narrative
- Never repeat the same paragraph structure across sections
- Never be artificially enthusiastic
- Never explain what the reader already knows from context

MARKDOWN FORMAT:
- Use ## for section titles, ### for subsections
- Use **bold** for key terms (first occurrence only)
- Use > blockquotes for practical examples and case studies
- Use numbered lists only for sequential steps
- Use bullet lists for non-ordered items
- Images: ![description](vopa://images/{id})
```

File: `config/generation/tone_profiles.yaml`

```yaml
profiles:
  corporate_hr:
    register: professionale ma accessibile
    address: "tu" (non "Lei", non impersonale)
    style: diretto, concreto, orientato all'azione
    avoid: burocratese, passivo, gergale
    example_hook: "Immagina di trovarti in questa situazione..."

  compliance:
    register: chiaro e autorevole
    address: "tu"
    style: fatti concreti, riferimenti normativi, conseguenze reali
    avoid: tono minaccioso, eccesso di legalese
    example_hook: "Il 43% degli infortuni sul lavoro accade per..."

  school_secondary:
    register: coinvolgente, adatto a 14-18 anni
    address: "tu"
    style: linguaggio chiaro, analogie quotidiane, domande interattive
    avoid: infantile, troppo accademico, paternalistico
    example_hook: "Ti sei mai chiesto perché..."

  university:
    register: rigoroso ma accessibile
    address: "voi" o impersonale
    style: preciso, citazioni, connessioni interdisciplinari
    avoid: semplificazioni eccessive, tono da manuale superiori
    example_hook: "Consideriamo il seguente problema..."

  onboarding:
    register: caldo, accogliente, motivante
    address: "tu"
    style: benvenuto, orientamento, passi concreti
    avoid: sovraccarico informativo, tono burocratico
    example_hook: "Benvenuto/a! Ecco cosa scoprirai oggi..."
```

#### Livello 3 — Assessment Generator (scienza delle domande)

File: `config/generation/prompts/quiz_generator.md`

```markdown
Generate assessment questions following these research-backed rules:

QUESTION DESIGN (from assessment science research):
- Every question tests ONE concept only
- Stem (question text) contains the full problem — options are short
- All options must be plausible and similar in length
- Correct answer position: randomize (don't always put it as C)

DISTRACTOR DESIGN:
- Use CONTRASTS_WITH entities from the KG as distractors
- Use IS_A siblings (same parent, different concept) as distractors
- Each distractor must represent a real misconception, not an absurd option
- Never use "all of the above" or "none of the above"

BLOOM-LEVEL MATCHING:
- remember → "Which of the following is...?" / "Define..."
- understand → "Explain why..." / "What is the difference between..."
- apply → "Given this scenario, what would you do?"
- analyze → "Which factor best explains...?"
- evaluate → "Which approach is most appropriate for...?"

FEEDBACK:
- Every question has explanation_md
- Explain WHY the correct answer is right
- Explain WHY each distractor is wrong (common misconception)
- Reference the source material when possible
```

#### Livello 4 — Quality Validator (opzionale, seconda chiamata LLM)

File: `config/generation/quality_rubric.yaml`

```yaml
# Il validator ri-legge l'output e verifica questi criteri
# Se il punteggio è sotto soglia, il modulo viene rigenerato

criteria:
  completeness:
    weight: 0.25
    check: "Tutte le entità assegnate al modulo sono trattate nel testo?"

  gagne_compliance:
    weight: 0.20
    check: "Il modulo segue la struttura Gagné? (hook, obiettivi, contenuto, esercizio, recap)"

  readability:
    weight: 0.15
    check: "Il testo è chiaro, paragrafi corti, una idea per paragrafo?"

  engagement:
    weight: 0.15
    check: "C'è un hook iniziale? Ci sono esempi concreti? Domande al lettore?"

  alignment:
    weight: 0.15
    check: "L'assessment è allineato con gli obiettivi e il contenuto del modulo?"

  anti_slop:
    weight: 0.10
    check: "Il testo evita frasi generiche, aperture ripetitive, tono artificiale?"

threshold:
  pass: 0.75            # Sopra 0.75: pubblicabile
  regenerate: 0.50      # Sotto 0.50: rigenera completamente
  # Tra 0.50 e 0.75: rigenera con feedback specifico del validator
```

---

### 3.4 Pipeline di Generazione

La pipeline è divisa in fasi con checkpoint umani espliciti. Il principio fondamentale:
**l'utente guida, il sistema esegue**. Nessun agente autonomo decide struttura o contenuto
senza approvazione umana.

#### 3.4.0 KG Quality Gate — Prima di tutto

Dopo l'estrazione del Knowledge Graph, il sistema verifica la copertura prima di procedere
alla generazione. Un KG incompleto produce materiale incompleto.

```
KG estratto (entità + relazioni + chunks)
    │
    ▼
┌────────────────────────────────────────────────────┐
│ KG QUALITY GATE (deterministico + LLM leggero)     │
│                                                    │
│ 1. Coverage check (deterministico):                │
│    - Entità orfane (nessuna relazione)?            │
│    - Capitoli con < 3 entità?                      │
│    - Relazioni prerequisite incomplete             │
│      (entità che richiedono prerequisiti non       │
│       presenti nel grafo)?                         │
│    - Entità con evidence_text troppo breve (<50ch)?│
│                                                    │
│ 2. Gap detection (LLM Haiku 4.5):                  │
│    "Dato questo KG, ci sono concetti fondamentali  │
│     che mancano per costruire un corso completo    │
│     su [topic]?"                                   │
│    → lista gap con confidenza per ciascuno         │
│                                                    │
│ 3. Coverage score:                                 │
│    ≥ 0.85 → VERDE (procedi)                        │
│    0.60-0.84 → GIALLO (avviso utente, può procedere│
│                 o aggiungere documenti)             │
│    < 0.60 → ROSSO (blocco, serve più materiale)    │
│                                                    │
│ Output: CoverageReport {score, gaps[], warnings[]} │
└──────────────────┬─────────────────────────────────┘
                   │
        ┌──────────┼──────────────┐
        ▼          ▼              ▼
    VERDE       GIALLO          ROSSO
    (procedi)   (utente decide)  (bloccato)
                    │              │
                    ▼              ▼
              ┌──────────┐  ┌──────────────────┐
              │ Opzioni: │  │ Opzioni:         │
              │ • Procedi│  │ • Upload altri   │
              │   così   │  │   documenti      │
              │ • RAG    │  │ • RAG su fonti   │
              │   fallbk │  │   esterne        │
              │ • Upload │  │ • Re-extract con │
              │   altri  │  │   prompt diverso │
              │   docs   │  └──────────────────┘
              └──────────┘
```

**RAG Fallback:** quando il KG ha gap ma l'utente non ha altri documenti:
- Sistema cerca nei chunks originali (embedding search) informazioni non catturate come entità
- Se trova, aggiunge al contesto del Content Generator come materiale supplementare
- Non aggiunge al KG (il grafo resta immutabile post-estrazione) — il contenuto extra va solo nel prompt

#### 3.4.1 Configurazione via Chat — L'AI come Instructional Designer

L'utente NON compila un form. Chatta con l'AI che agisce come un **instructional designer
esperto**: fa le domande giuste, una alla volta, propone opzioni basate sui dati del KG,
e costruisce progressivamente la configurazione.

**Flusso conversazionale tipico — Corso:**

```
Utente: "Voglio creare un corso"

AI:     "Ottimo! Partiamo dalle basi.
         Quali sono gli obiettivi formativi principali?
         Cioè: cosa devono saper FARE i partecipanti alla fine del corso?

         Dal KG dei tuoi documenti, i temi principali sono:
         • Sicurezza sul lavoro (DPI, rischi, procedure)
         • Normativa (D.Lgs 81/08, certificazioni)
         • Gestione emergenze
         Su quali vuoi concentrarti?"

Utente: "Devono saper riconoscere i rischi, usare i DPI e
         sapere cosa fare in caso di emergenza"

AI:     "Perfetto, tre obiettivi chiari.
         A chi è rivolto il corso? Per esempio:
         • Neoassunti (prima formazione)
         • Dipendenti esperti (aggiornamento)
         • Dirigenti/preposti (responsabilità)"

Utente: "Neoassunti"

AI:     "Per neoassunti consiglio un tono pratico e informale,
         con molti esempi concreti.
         Quanto deve durare il corso in totale?"

Utente: "Circa 4 ore"

AI:     "Con 4 ore e contenuti pratici, propongo moduli da 15 minuti
         (la scienza dice che la retention crolla dopo 15 min).
         Sarebbero ~16 moduli. Ogni modulo ha:
         • Contenuto (7-10 min)
         • Esercizio pratico (3-5 min)
         • Quiz di verifica (2-3 min)

         Ecco la struttura che propongo:

         1. Introduzione — perché la sicurezza conta
         2. Il quadro normativo — D.Lgs 81/08 essenziale
         3. Riconoscere i rischi — tipologie e segnali
         4. Rischi fisici — rumore, vibrazioni, ergonomia
         5. Rischi chimici — sostanze, etichette, schede
         6. DPI: cosa sono e quando servono
         7. DPI: uso corretto e manutenzione
         ...
         15. Procedure di emergenza
         16. Riepilogo e test finale

         Vuoi modificare qualcosa? Aggiungere o togliere moduli?
         Cambiare l'ordine?"

Utente: "Togli i rischi chimici, non ci servono. E aggiungi
         un modulo sulla segnaletica"

AI:     "Fatto. Struttura aggiornata (15 moduli):
         [lista aggiornata]

         Tutto ok? Se approvi, genero la struttura dettagliata
         e poi il contenuto."

Utente: "Approva"

→ AI genera la config e avvia Structure Builder
```

**Cosa deve sapere l'AI — checklist per tipo materiale:**

| Domanda | Corso | Quiz | Slide | Flashcard | Checklist | Mappa |
|---------|-------|------|-------|-----------|-----------|-------|
| Obiettivi formativi | **SI** | si | si | no | no | no |
| Target audience | **SI** | si | **SI** | si | si | no |
| Durata totale | **SI** | no | **SI** | no | no | no |
| Durata per modulo | **SI** | no | no | no | no | no |
| Tono/registro | **SI** | si | **SI** | si | si | no |
| Capitoli/topic focus | **SI** | **SI** | **SI** | **SI** | **SI** | **SI** |
| Livello difficoltà | si | **SI** | si | **SI** | no | no |
| Tipi di domanda | no | **SI** | no | no | no | no |
| Versione differenziata | no | si | no | no | no | no |
| Profondità (depth) | no | no | no | no | no | **SI** |
| Layout preset | si | si | si | no | no | no |

(**SI** = domanda fondamentale, **si** = opzionale/con default smart)

**Regole della conversazione:**
1. **Mai più di 2-3 domande alla volta** — la conversazione deve essere naturale
2. **Proponi sempre opzioni concrete** basate sul KG ("I tuoi documenti parlano di X, Y, Z")
3. **Suggerisci default intelligenti** ("Per neoassunti consiglio moduli da 15 min")
4. **Spiega il perché** ("La scienza dice che la retention crolla dopo 15 min")
5. **Mostra la struttura proposta** prima di chiedere l'approvazione finale
6. **Accetta modifiche iterative** — l'utente può cambiare idea quante volte vuole
7. **Il primo messaggio dell'utente può essere vago** ("voglio un corso") o dettagliato ("corso di 4 ore per neoassunti sulla sicurezza") — l'AI si adatta

**Output: generation_config (JSONB, salvato in `materials.config`)**

```json
{
  "material_type": "course",
  "title": "Sicurezza sul Lavoro — Formazione Neoassunti",
  "objectives": [
    "Riconoscere i principali rischi sul posto di lavoro",
    "Utilizzare correttamente i DPI",
    "Gestire le situazioni di emergenza"
  ],
  "audience": {
    "role": "neoassunti",
    "experience_level": "beginner",
    "sector": "manufacturing"
  },
  "duration_total_min": 240,
  "module_duration_min": 15,
  "tone_profile": "onboarding",
  "bloom_distribution": {
    "remember": 0.25,
    "understand": 0.30,
    "apply": 0.35,
    "analyze": 0.10
  },
  "modules": [
    {
      "title": "Introduzione — perché la sicurezza conta",
      "focus_entities": ["sicurezza_lavoro", "infortunio", "prevenzione"],
      "chapter_refs": [1],
      "bloom_target": "understand"
    },
    {
      "title": "Il quadro normativo",
      "focus_entities": ["dlgs_81_08", "obblighi_datore", "obblighi_lavoratore"],
      "chapter_refs": [2],
      "bloom_target": "remember"
    }
  ],
  "layout_preset": "editorial",
  "language": "it",
  "assessment": {
    "per_module": true,
    "final_test": true,
    "question_types": ["mcq", "true_false"]
  }
}
```

**La config è modificabile anche dopo.** L'utente può riaprire la chat, chiedere
modifiche, e rigenerare. La config è il contratto tra utente e sistema.

**Chat session type:** la conversazione di configurazione è taggata come
`session_type: 'configuration'` (vs `'general'` per domande libere sul KG).
Lo stato della configurazione viene tracciato in `chat_sessions.config_state`
(quali informazioni sono state raccolte, quali mancano).

#### 3.4.2 Structure Builder (deterministico) → Approvazione umana

Il Structure Builder legge la config YAML e il KG per produrre lo scheletro dettagliato.
Non usa LLM — è puro algoritmo. L'utente approva prima che il sistema inizi a scrivere.

```
generation_config.yaml + KG
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER (deterministico, zero LLM)       │
│                                                    │
│ 1. Per ogni modulo nella config:                   │
│    a. Seleziona entità da focus_entities + KG      │
│    b. Topological sort prerequisiti → ordine        │
│    c. Cognitive load: max 7 entità, max 3 nuove    │
│    d. Inserisci review entities (spacing ogni 3)   │
│    e. Applica Gagné template (9 Events)            │
│                                                    │
│ 2. Cross-module checks:                            │
│    - Nessuna entità importante non coperta          │
│    - Progressione Bloom coerente con config        │
│    - Durata stimata per modulo ≤ target ±20%       │
│                                                    │
│ 3. Genera transition hints:                         │
│    - "Modulo 3 riprende [entità] da Modulo 1"      │
│    - "Introdurre [entità] come nuovo concetto"     │
│                                                    │
│ Output: CourseStructure {modules: ModuleSpec[]}     │
└──────────────────┬─────────────────────────────────┘
                   │
                   ▼
        ┌──────────────────────┐
        │ CHECKPOINT UMANO #1  │
        │                      │
        │ UI mostra struttura: │
        │ • Lista moduli       │
        │ • Entità per modulo  │
        │ • Progressione Bloom │
        │ • Durata stimata     │
        │ • Connessioni tra    │
        │   moduli             │
        │                      │
        │ Utente può:          │
        │ • Approvare          │
        │ • Spostare moduli    │
        │ • Aggiungere/togliere│
        │ • Tornare alla chat  │
        │   per modifiche      │
        └──────────┬───────────┘
                   │ (approvato)
                   ▼
            Inizio generazione
```

#### 3.4.3 Corso E-learning — Generazione sequenziale

I moduli vengono generati **in sequenza**, non in parallelo. Questo è fondamentale per la
continuità narrativa: ogni modulo conosce cosa è stato scritto prima e può fare riferimenti
("come abbiamo visto nel modulo precedente...", "ricordiamo che...", "torneremo su questo
concetto nel modulo 5").

```
CourseStructure (approvata dall'utente)
    │
    ▼
┌─────────────────────────────────────────────────────────┐
│ MODULO 1 — Content Generator                            │
│                                                         │
│ Prompt assemblato:                                      │
│ • base_writer.md (personalità, anti-pattern)            │
│ • tone_profile (da config: onboarding/corporate/...)    │
│ • ModuleSpec (entità, Gagné template, Bloom level)      │
│ • KG chunks rilevanti (evidence_text delle entità)      │
│ • few-shot examples (selezionati per tipo contenuto)    │
│ • previous_modules_summary: [] (primo modulo)           │
│                                                         │
│ Output:                                                 │
│ • content_md (Markdown della lezione)                   │
│ • module_summary (3-5 righe: cosa è stato trattato,     │
│   concetti chiave, conclusione — per contesto dei       │
│   moduli successivi)                                    │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│ MODULO 1 — Assessment Generator                         │
│                                                         │
│ • Genera quiz JSON basato sul content_md appena scritto │
│ • Tipi: MCQ (3 opzioni), vero/falso, completamento     │
│ Output: assessment (JSONB)                              │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│ MODULO 1 — Quality Validator (opzionale, Haiku 4.5)     │
│                                                         │
│ • Verifica quality_rubric.yaml (7 dimensioni)           │
│ • Score < 0.75? → rigenera content_md (max 1 retry)     │
│ Output: quality_score, pass/fail                        │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼ (module_summary passa al prossimo)
                   │
┌─────────────────────────────────────────────────────────┐
│ MODULO 2 — Content Generator                            │
│                                                         │
│ Prompt assemblato (come sopra) +:                       │
│ • previous_modules_summary: [                           │
│     {module: 1, title: "...", summary: "..."}           │
│   ]                                                     │
│ • transition_hint: "Riprende [entità X] da Modulo 1"   │
│                                                         │
│ → Il writer SA cosa è stato già detto e può:            │
│   - Fare callbacks ("Come abbiamo visto...")             │
│   - Evitare ripetizioni                                 │
│   - Costruire progressione naturale                     │
│   - Anticipare moduli futuri ("vedremo nel dettaglio...│
│     nel Modulo 4")                                      │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
               ... (Assessment + Quality per Modulo 2)
                   │
                   ▼
┌─────────────────────────────────────────────────────────┐
│ MODULO N — Content Generator                            │
│                                                         │
│ • previous_modules_summary: [tutti i moduli precedenti] │
│ • Ultimo modulo: genera anche wrap-up del corso intero  │
└──────────────────┬──────────────────────────────────────┘
                   │
                   ▼
        ┌──────────────────────┐
        │ CHECKPOINT UMANO #2  │
        │                      │
        │ Corso completo in    │
        │ Course Studio:       │
        │ • Modifica content_md│
        │   (editor WYSIWYG)   │
        │ • Modifica quiz      │
        │   (form UI)          │
        │ • Riordina moduli    │
        │ • Aggiungi immagini  │
        │   (scelta manuale)   │
        │ • Rigenera singoli   │
        │   moduli             │
        │                      │
        │ Quando soddisfatto:  │
        │ → Export             │
        └──────────────────────┘
```

**Perché sequenziale e non parallelo:**
- Un corso è un **percorso narrativo**, non un insieme di pezzi indipendenti
- I libri di testo fanno callback ai capitoli precedenti — il nostro corso anche
- "Come abbiamo visto nel Modulo 2" è impossibile se Modulo 2 e Modulo 5 sono scritti in parallelo
- Il costo in velocità è accettabile: ~30s per modulo × 12 moduli = ~6 minuti (con SSE progress)
- La qualità è incomparabilmente superiore

**Ottimizzazione:** Assessment e Quality Validator di Modulo N possono eseguire in parallelo
con il Content Generator di Modulo N+1, dato che l'assessment non modifica il content_md
e il summary è già disponibile.

#### 3.4.4 Verifiche ed Esercizi

Le verifiche non hanno bisogno di sequenzialità — ogni sezione è indipendente per natura.

```
KG + generation_config.yaml {type: assessment, chapters, bloom_levels, variant, question_types}
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER                                  │
│                                                    │
│ 1. Seleziona entità per capitoli richiesti         │
│ 2. Assegna livello Bloom per entità (is_a tree)    │
│ 3. Per variant "differenziata": 3 gruppi           │
│    base (remember/understand)                      │
│    intermedio (apply/analyze)                      │
│    avanzato (evaluate/create)                      │
│ 4. Distribuisci entità in sezioni per tipo domanda │
│ 5. Calcola punteggio totale e griglia              │
│                                                    │
│ Output: SectionSpec[] — scheletro verifica          │
└──────────────────┬─────────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐  (IN PARALLELO — ok qui)
    ▼              ▼              ▼
┌─────────┐  ┌─────────┐  ┌─────────┐
│Sezione A│  │Sezione B│  │Sezione C│
│Scelta   │  │Completa │  │Risposta │
│multipla │  │mento    │  │aperta   │
│         │  │         │  │         │
│→assess  │  │→assess  │  │→assess  │
│ ment    │  │ ment    │  │ ment    │
│(domande)│  │(domande)│  │(domande)│
│         │  │         │  │         │
│→content │  │→content │  │→content │
│ _md     │  │ _md     │  │ _md     │
│(intro)  │  │(intro)  │  │(intro)  │
│         │  │         │  │         │
│→notes   │  │→notes   │  │→notes   │
│ _md     │  │ _md     │  │ _md     │
│(soluz.) │  │(soluz.) │  │(soluz.) │
└─────────┘  └─────────┘  └─────────┘
```

#### 3.4.5 Slide / Presentazione

Slide possono essere parallele (ogni slide è un concetto isolato), ma con un passaggio
iniziale per generare la narrativa intro/outro che le lega.

```
KG + generation_config.yaml {type: slides, chapters, duration_minutes, audience}
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER                                  │
│                                                    │
│ 1. Seleziona entità key (structural_signal alto)   │
│ 2. 1 slide = 1 concetto (Cognitive Load)           │
│ 3. Sequenza: titolo → contenuto → esercizio → recap│
│ 4. Max 6-8 bullet per slide (Miller's law)         │
│ 5. Alterna: contenuto / immagine / domanda         │
│ 6. Stima: ~2 min per slide                         │
│                                                    │
│ Output: SlideSpec[] — scaletta presentazione        │
└──────────────────┬─────────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐  (IN PARALLELO)
    ▼              ▼              ▼
┌────────┐  ┌────────┐  ┌────────┐
│Slide 1 │  │Slide 2 │  │Slide N │
│        │  │        │  │        │
│→content│  │→content│  │→content│
│ _md    │  │ _md    │  │ _md    │
│(bullet)│  │(bullet)│  │(bullet)│
│        │  │        │  │        │
│→notes  │  │→notes  │  │→notes  │
│ _md    │  │ _md    │  │ _md    │
│(speaker│  │(speaker│  │(speaker│
│ notes) │  │ notes) │  │ notes) │
│        │  │        │  │        │
│→assess │  │→assess │  │→assess │
│ ment   │  │ ment   │  │ ment   │
│{layout}│  │{layout}│  │{layout}│
└────────┘  └────────┘  └────────┘
```

#### 3.4.6 Mappa Concettuale

```
KG + generation_config.yaml {type: concept_map, chapters, depth, focus_entities}
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER (100% deterministico, zero LLM)  │
│                                                    │
│ 1. Filtra entità per capitolo/focus                │
│ 2. Seleziona relazioni strutturali                 │
│ 3. Hub detection (entità con più connessioni)      │
│ 4. Layout algorithm (hierarchical/force-directed)  │
│ 5. Posizionamento nodi (x, y, size per importanza) │
│                                                    │
│ Output: {nodes: [...], edges: [...]}                │
└──────────────────┬─────────────────────────────────┘
                   │ (NESSUNA chiamata LLM)
                   ▼
              Pronto per Course Studio
```

#### 3.4.7 Flashcard

```
KG + generation_config.yaml {type: flashcards, chapters, count, bloom_levels}
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER                                  │
│                                                    │
│ 1. Seleziona entità per capitoli richiesti         │
│ 2. Ordina per importanza (structural_signal)       │
│ 3. Tipo card per tipo entità:                      │
│    concept → definizione, process → sequenza,      │
│    norm → requisito                                │
│ 4. Spaced repetition order                         │
│                                                    │
│ Output: CardSpec[]                                  │
└──────────────────┬─────────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐  (IN PARALLELO, batch)
    ▼              ▼              ▼
┌────────┐  ┌────────┐  ┌────────┐
│Card 1  │  │Card 2  │  │Card N  │
│→content│  │→content│  │→content│
│ _md    │  │ _md    │  │ _md    │
│(fronte)│  │(fronte)│  │(fronte)│
│→notes  │  │→notes  │  │→notes  │
│ _md    │  │ _md    │  │ _md    │
│(retro) │  │(retro) │  │(retro) │
└────────┘  └────────┘  └────────┘
```

#### 3.4.8 Checklist Operativa

```
KG + generation_config.yaml {type: checklist, process_entity_ids}
    │
    ▼
┌────────────────────────────────────────────────────┐
│ STRUCTURE BUILDER                                  │
│                                                    │
│ 1. Filtra entità tipo "process"                    │
│ 2. PREREQUISITE → ordine step                      │
│ 3. PART_OF → sotto-step                            │
│ 4. USES → strumenti/DPI                            │
│ 5. NORM → riferimenti normativi                    │
│                                                    │
│ Output: StepSpec[]                                  │
└──────────────────┬─────────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐  (IN PARALLELO)
    ▼              ▼              ▼
┌────────┐  ┌────────┐  ┌────────┐
│Step 1  │  │Step 2  │  │Step N  │
│→content│  │→content│  │→content│
│ _md    │  │ _md    │  │ _md    │
│(azione)│  │(azione)│  │(azione)│
│→notes  │  │→notes  │  │→notes  │
│ _md    │  │ _md    │  │ _md    │
│(note)  │  │(note)  │  │(note)  │
└────────┘  └────────┘  └────────┘
```

#### 3.4.9 Layout Preset — Design editoriale

Tutto il materiale generato viene renderizzato con layout preset curati.
L'utente sceglie un preset nella config; può cambiarlo dopo nel Course Studio.

**Preset "Editorial" (default):**
- Tipografia: font serif per contenuto (Newsreader/Charter), sans-serif per UI (Inter)
- Canvas: sfondo warm stone-grey (#F5F5F3), pannelli bianchi con rounded-3xl
- Ombre: estremamente diffuse (shadow-craft), mai nette
- Margini: generosi (px-20 py-24), max-width 640px per il testo
- Callout: border-left con linea colorata, mai background pieni
- Immagini: con figcaption, angoli arrotondati, ombre leggere
- Animazioni: spring-transition (ease con leggerissimo overshoot)
- Palette colori per tipo materiale:
  - Corso: turquoise accents
  - Verifica: amber/orange accents
  - Slide: neutral/mono
  - Flashcard: violet accents

**Come funziona tecnicamente:**
```yaml
# config/layout_presets/editorial.yaml
name: editorial
description: "Tipografia editoriale, margini generosi, design premium"
fonts:
  content: "Newsreader"
  ui: "Inter"
  monospace: "JetBrains Mono"
colors:
  canvas_base: "#F5F5F3"
  canvas_panel: "#FFFFFF"
  ink_900: "#111111"
  ink_600: "#6B7280"
  ink_400: "#9CA3AF"
  accent: "var(--material-accent)"  # varia per tipo materiale
spacing:
  content_max_width: "640px"
  panel_padding: "px-20 py-24"
  panel_radius: "rounded-3xl"
  shadow: "0 1px 3px rgba(0,0,0,0.04), 0 8px 32px rgba(0,0,0,0.04)"
components:
  callout: "border-l-4 border-accent pl-6"
  heading: "font-serif tracking-tight"
  body: "font-serif text-[16px] leading-[1.75] text-ink-900"
  caption: "text-[12px] text-ink-400 font-sans"
```

Il layout preset viene applicato nel Course Studio (frontend) e nell'Assembler (export).

#### 3.4.10 Immagini — Scelta manuale

Le immagini nel materiale sono **sempre** scelte dall'utente:
- Il KG contiene immagini estratte dai documenti originali (con `vopa://images/{id}`)
- Nel Course Studio, l'utente può inserire immagini dal KG con drag & drop
- L'utente può anche generare nuove immagini (Banana Nano 2 Pro) con un prompt
- L'utente può uploadare immagini proprie
- Il sistema **non** inserisce automaticamente immagini nel contenuto generato

L'AI può **suggerire** dove un'immagine sarebbe utile (placeholder nel content_md:
`<!-- image-suggestion: diagramma del processo di evacuazione -->`), ma non la inserisce.

#### 3.4.11 Riepilogo pipeline per tipo

| Materiale | Config via Chat | KG Quality Gate | Structure Builder | Content Gen | Assessment Gen | Sequenziale? |
|---|---|---|---|---|---|---|
| **Corso** | Moduli, durata, tono, Bloom | Si | Moduli + Gagné | Per modulo (MD) | Per modulo (JSON) | **SI** |
| **Verifica** | Capitoli, difficoltà, tipi | Si | Sezioni × Bloom × tipo | Per sezione (intro) | Per sezione (domande) | No |
| **Slide** | Capitoli, durata, audience | Si | 1 slide = 1 concetto | Per slide (bullet + notes) | — | No |
| **Mappa** | Focus, profondità | Si | Nodi + archi (zero LLM) | — | — | — |
| **Flashcard** | Capitoli, quantità, Bloom | Si | Card per entità | Per card batch | — | No |
| **Checklist** | Processi target | Si | Step da relazioni | Per step | — | No |

**Principi condivisi:**
- La struttura viene SEMPRE dal KG (deterministico) — mai inventata dal LLM
- Il LLM scrive SOLO contenuto, mai struttura
- L'utente configura via chat, approva la struttura, modifica il risultato
- Solo il corso è sequenziale (per continuità narrativa) — gli altri tipi sono parallelizzabili
- Quality check opzionale: il validator può rigenerare i pezzi sotto soglia
- Export è deterministico (Assembler) — nessun LLM coinvolto
- Immagini sempre manuali — AI suggerisce, utente decide

**Multi-documento:** quando il progetto ha più documenti, lo Structure Builder riceve
entità/relazioni da tutti i KG. Le entità duplicate cross-doc (stesso `canonical_name`
in KG diversi) vengono notate e il LLM nel Content Generator le unifica in contesto.

#### 3.4.12 Resilienza Pipeline — Salvataggio progressivo e ripresa

La generazione di un corso da 12 moduli richiede ~6-10 minuti (sequenziale).
Se qualcosa fallisce a metà, non si deve perdere nulla.

**Principio: ogni modulo completato viene salvato subito in DB, indipendentemente.**

```
Generazione Corso (12 moduli, sequenziale):

  Modulo 1 → Content Gen → Assessment → Quality Check
       │
       └─→ SAVE immediato in material_modules (commit DB)
           module_summary salvato in Redis (chiave: material:{id}:summaries)
       │
  Modulo 2 → Content Gen (riceve summary M1 da Redis) → Assessment → Quality Check
       │
       └─→ SAVE immediato in material_modules
           module_summary aggiunto a Redis
       │
  ...
       │
  Modulo 7 → Content Gen → ❌ ERRORE (timeout LLM, 500, rate limit)
       │
       └─→ Moduli 1-6 sono GIÀ salvati in DB ✓
           materials.status = 'generating'
           materials.generation_progress = {
             completed_modules: 6,
             total_modules: 12,
             failed_module: 7,
             error: "LLM timeout after 30s",
             last_summary_index: 6
           }
           job.status = 'failed'
           job.error_message = "Module 7 failed: LLM timeout"

  RIPRESA (automatica o manuale):
       │
  POST /api/v1/materials/{id}/resume
       │
       └─→ Legge generation_progress → sa che deve riprendere da Modulo 7
           Legge summaries da Redis (o li ricostruisce dai content_md in DB)
           Riparte da Modulo 7 con tutto il contesto dei precedenti
```

**Strategia di retry automatico:**
1. **Errore transiente** (timeout, 429 rate limit, 500 server error):
   - Retry immediato dopo 5s, poi 15s, poi 45s (exponential backoff, max 3 tentativi)
   - Se tutti i retry falliscono → salva stato e ferma

2. **Errore permanente** (400 bad request, content policy violation):
   - Salva stato immediatamente, nessun retry
   - L'utente può modificare il ModuleSpec e ritentare

3. **Errore di rete / worker crash:**
   - Il job ARQ ha un timeout heartbeat (60s)
   - Se il worker muore, ARQ lo rileva e marca il job come failed
   - I moduli già salvati in DB restano intatti
   - L'utente clicca "Riprendi" → nuovo job parte da dove si era fermato

**Cosa viene salvato al completamento di ogni modulo:**
- `material_modules` row con content_md, notes_md, assessment
- `module_summary` in Redis (per il contesto dei moduli successivi)
- `materials.generation_progress` aggiornato (current_module, percent)
- SSE event al frontend ({step: "content", module: 7, total: 12, percent: 58})

**Per i tipi paralleli** (quiz, slide, flashcard, checklist):
- Ogni pezzo è indipendente → salvato appena completato
- Se 3 su 10 falliscono, i 7 completati sono in DB
- "Riprendi" rigenera solo i 3 falliti

#### 3.4.13 Versioning Moduli — Cronologia e ripristino

Ogni modulo mantiene la **versione originale generata dall'AI** e una **cronologia
delle modifiche** dell'utente. L'utente può sempre tornare indietro.

**Come funziona:**

```
1. AI genera Modulo 3 → content_md salvato
   → versione automatica: {version: 1, source: "ai", content_md: "...", timestamp}

2. Utente modifica nel Course Studio → salva
   → versione automatica: {version: 2, source: "user", content_md: "...", timestamp}

3. Utente modifica ancora → salva
   → versione automatica: {version: 3, source: "user", content_md: "...", timestamp}

4. Utente clicca "Ripristina versione AI"
   → content_md torna alla versione 1
   → nuova versione: {version: 4, source: "restore", restored_from: 1, ...}

5. Utente clicca "Rigenera modulo" con nuove istruzioni
   → AI riscrive → nuova versione AI
   → {version: 5, source: "ai_regenerate", instructions: "Più pratico", ...}
```

**Limiti:**
- Max 50 versioni per modulo (oltre, le più vecchie user-edit vengono eliminate)
- Le versioni AI (source: "ai" e "ai_regenerate") non vengono mai eliminate
- L'utente vede: "Versione corrente", "Versione AI originale", e la timeline completa

**Storage:** tabella `module_versions` (vedi §6.1 DB Schema).

---

### 3.5 Esportazione

Tutti i materiali esportabili in:

| Formato | Uso principale |
|---------|---------------|
| **SCORM 1.2 / 2004** | LMS aziendali e scolastici (Moodle, Cornerstone, SAP SuccessFactors, Docebo) |
| **PDF** | Stampa, distribuzione universale |
| **PPTX** | Slide editabili per trainer/docenti |
| **DOCX** | Testo editabile (verifiche, schede) |
| **HTML5** | Embed web, attività interattive |
| **JSON** | Integrazione API con sistemi terzi |
| **SVG/PNG** | Mappe concettuali, immagini |

VOPA è una **integrazione per LMS**: genera contenuti per le piattaforme che i clienti già usano.

---

## 4. Stack Tecnologico

### Frontend
- React 19 + Vite + TypeScript
- Tailwind CSS v4
- Zustand (state management)
- React Query (server state)
- Axios (API client)

### Backend
- FastAPI + SQLAlchemy async + Pydantic v2
- PostgreSQL 16 (dati relazionali: utenti, progetti, materiali, export)
- FalkorDB (knowledge graph + vector search, basato su Redis, sub-10ms latency)
- Redis 7 (job queue ARQ + sessioni + Pub/Sub SSE)
- MinIO (file storage: documenti + immagini estratte)
- Alembic (migrations per PostgreSQL)

### Pipeline AI
- v15.2.2 KB-first (estrazione entità/relazioni)
- Modello visivo per estrazione immagini da PDF
- Claude Sonnet 4.6 (`anthropic/claude-sonnet-4.6`) via OpenRouter (chat + generazione contenuti)
- Banana Nano 2 Pro per generazione immagini didattiche (supporta testo in immagine)
- Multi-modello per estrazione (qwen, gemini-flash, deepseek)

### Auth — Zitadel (IAM enterprise-grade)
- Zitadel self-hosted, Go-based, ~100-200 MB RAM
- OIDC/OAuth2 per autenticazione (token verification in FastAPI)
- SAML 2.0 per SSO aziendale (Azure AD, Okta, Google Workspace)
- LDAP / Active Directory per enterprise on-prem
- SCIM 2.0 per provisioning automatico utenti
- Multi-tenant nativo: ogni azienda = organizzazione Zitadel separata
- MFA, Passkeys/FIDO2, audit log event-sourced
- Usa lo stesso PostgreSQL (database `zitadel` separato da `vopa`)
- Frontend delega login/register a Zitadel → backend verifica token OIDC
- Zero codice auth custom: niente session management, niente password hashing

#### Persistenza sessione — "apro un'altra tab e sono già dentro"

```
Flusso OIDC con persistenza cross-tab:

1. PRIMO LOGIN
   Browser → redirect Zitadel → utente si autentica
   Zitadel imposta cookie di sessione sul dominio auth.vopa.io
   Frontend riceve: access_token (JWT, ~5 min TTL) + refresh_token (~30 giorni)

2. STORAGE NEL BROWSER
   access_token  → variabile in memoria (non persiste, sicuro)
   refresh_token → cookie httpOnly, Secure, SameSite=Strict sul dominio app.vopa.io
                   (non accessibile da JS → immune a XSS)

3. NUOVA TAB (stesso browser)
   Frontend si avvia → nessun access_token in memoria
   Ma il refresh_token cookie è presente (il browser lo invia automaticamente)
   Frontend chiama /oauth/token con il refresh_token
   → riceve nuovo access_token → utente è dentro, zero redirect

4. TOKEN SCADUTO (tab già aperta)
   API ritorna 401 → Axios interceptor rileva la scadenza
   Chiama /oauth/token con refresh_token (dal cookie)
   → nuovo access_token → riprova la request originale
   L'utente non vede nulla, tutto trasparente

5. SESSIONE ZITADEL (silent authentication)
   Se anche il refresh_token è scaduto (es. dopo 30 giorni):
   Frontend fa redirect a Zitadel con prompt=none
   Zitadel ha ancora il cookie di sessione → ritorna subito con nuovo token
   L'utente vede un flash di redirect ma non deve inserire credenziali
   Solo se la sessione Zitadel è scaduta → pagina di login

6. LOGOUT
   Frontend cancella refresh_token cookie + chiama Zitadel end_session
   → sessione Zitadel invalidata → tutte le tab diventano non autenticate
```

**Configurazione Zitadel:**
- Access token lifetime: 5 minuti (breve → se compromesso, scade presto)
- Refresh token lifetime: 30 giorni (lunga → l'utente non deve rifare login per settimane)
- Refresh token rotation: abilitata (ogni uso genera un nuovo refresh token, il vecchio muore)
- Session idle timeout: configurabile per organizzazione (default 7 giorni)

**Axios interceptor nel frontend:**
```typescript
// Intercept 401 → refresh silente → retry
api.interceptors.response.use(
  (res) => res,
  async (error) => {
    if (error.response?.status === 401 && !error.config._retry) {
      error.config._retry = true;
      const newToken = await refreshAccessToken(); // usa il cookie httpOnly
      error.config.headers.Authorization = `Bearer ${newToken}`;
      return api(error.config);
    }
    return Promise.reject(error);
  }
);
```

**Risultato:** l'utente fa login una volta. Da quel momento, qualsiasi tab, qualsiasi pagina, è già dentro. Per settimane.

### Deploy
- Docker Compose (frontend, backend, worker, postgres, falkordb, redis, minio, zitadel, caddy)
- GitHub Actions → SSH deploy su VPS (push su main → auto-deploy)
- Caddy per HTTPS automatico (Let's Encrypt)
- Comando `ssh vopa` per accesso rapido (porta SSH non standard)

**VPS (attiva):**
- Provider: Contabo
- OS: Ubuntu 24.04 LTS
- Risorse: 8 vCPU, 62GB RAM, 450GB SSD
- Utente: dedicato (non-root, sudo, gruppo docker)
- Docker: 29.2.1 + Compose v5.1.0
- Sicurezza: UFW (80/443/SSH), fail2ban, CrowdSec WAF, SSH solo key su porta SSH non standard
- Repo: `/home/deploy/vopa/` (git clone da `leowom/vopa`)
- GitHub Actions: `appleboy/ssh-action` → git pull → docker compose up

---

## 4.1 Frontend — Design System & Pagine

### Design System: "Peak Premium"

Riferimento: `workbench/ui_prototypes/hr/hr_ui_peak_premium.html`

Il principio guida è **restraint editoriale**: meno è sempre meglio.
L'interfaccia deve sembrare una rivista di design, non un'app SaaS.

#### Tipografia

| Uso | Font | Peso | Dimensione |
|-----|------|------|------------|
| Titoli contenuto, heading moduli | Newsreader (serif) | 300-400 | 3rem (hero), 1.5rem (section) |
| Corpo contenuto (Markdown viewer) | Newsreader (serif) | 400 | 19px, line-height 1.65 |
| Citazioni/callout | Newsreader (serif italic) | 300 | 20px |
| UI (bottoni, label, nav, caption) | Inter (sans) | 400-600 | 12-14px |
| Section labels (uppercase) | Inter (sans) | 700 | 10-11px, tracking 0.1-0.2em |
| Codice/dati strutturati | JetBrains Mono | 400 | 13px |

**Regola fondamentale:** Il contenuto generato (lezioni, quiz, slide) usa SEMPRE Newsreader.
L'interfaccia applicativa usa SEMPRE Inter. Mai mescolare.

#### Palette Colori

```css
@theme {
  /* Canvas — lo sfondo dell'app */
  --color-canvas-base: #F5F5F3;    /* Warm stone-grey, come carta pregiata */
  --color-canvas-panel: #FFFFFF;    /* Pannelli bianchi puri */
  --color-canvas-border: #EAE9E5;  /* Bordi organici, sottili */

  /* Ink — testo e icone */
  --color-ink-900: #111111;         /* Rich black, per titoli e testo primario */
  --color-ink-600: #666666;         /* Corpo testo, reading gray */
  --color-ink-400: #A1A1A1;         /* Placeholder, elementi inattivi */
  --color-ink-200: #E5E5E5;         /* Divider, bordi molto leggeri */

  /* NESSUN colore primario/secondario di brand.
     Il sistema è monocromatico. L'accento viene dal contenuto, non dal chrome. */
}
```

**Colori funzionali (usati con parsimonia, mai come background):**
- Rosso `#EF4444` — solo per errori e distruttivi
- Verde `#10B981` — solo per successo e "ready"
- Amber `#F59E0B` — solo per warning
- Blu `#3B82F6` — link (mai come accent UI)

#### Spacing & Layout

| Elemento | Valore |
|----------|--------|
| Pannello principale | rounded-3xl, border border-canvas-border, shadow-craft |
| Padding pannello | px-20 py-24 (generoso, come un libro) |
| Larghezza contenuto | max-w-[640px] centrato (leggibilità ottimale) |
| Gap tra sezioni contenuto | space-y-12 |
| Sidebar navigazione | w-16 (64px), icone centrate |
| Ombre | Estremamente diffuse: `0 20px 40px -15px rgba(0,0,0,0.03)` |

#### Componenti Editoriali (Markdown Viewer)

Il viewer Markdown deve replicare ESATTAMENTE lo stile di `hr_ui_peak_premium.html`:

```
CALLOUT / HIGHLIGHT BOX:
┌────────────────────────────────────────────┐
│ ┃  Testo in corsivo serif, con border-left │
│ ┃  nero da 1px. Nessun background colorato.│
│ ┃  Padding-left 24px, py-2.                │
└────────────────────────────────────────────┘
Classe: border-l border-ink-900 pl-6 py-2
Font: font-editorial italic text-xl text-ink-900

IMMAGINE:
┌────────────────────────────────────────────┐
│  ┌──────────────────────────────────────┐  │
│  │                                      │  │
│  │      (immagine con rounded-2xl)      │  │
│  │                                      │  │
│  └──────────────────────────────────────┘  │
│  Fig 1. Descrizione.        ● Vision AI   │
└────────────────────────────────────────────┘
figcaption: font-sans text-[12px] text-ink-400
Immagine: bg-canvas-base rounded-2xl p-10 border border-canvas-border/50

HEADING MODULO:
┌────────────────────────────────────────────┐
│        LEARNING MODULE 01                  │  ← font-sans 11px uppercase tracking-[0.1em]
│                                            │
│   Structural Evacuation Procedures         │  ← font-editorial 3rem font-light
│                                            │
└────────────────────────────────────────────┘

PARAGRAFO:
font-editorial text-[19px] leading-[1.65] text-ink-600

EDIT BUTTON (hover-revealed):
Appare a -left-12 dal contenuto al hover del blocco.
Cerchio bianco 32px con border e shadow-interaction.
opacity-0 → opacity-100 su group-hover.
```

#### Animazioni

```css
.spring-transition {
  transition: all 0.4s cubic-bezier(0.16, 1, 0.3, 1);
}

button:active {
  transform: scale(0.97);
}

/* Scrollbar minimalista */
::-webkit-scrollbar { width: 4px; }
::-webkit-scrollbar-thumb { background: #EAE9E5; border-radius: 4px; }

/* Selezione testo */
::selection { background-color: #EAE9E5; color: #111111; }
```

---

### Pagine dell'Applicazione

#### Pagina 1: Dashboard (route: `/`)

L'hub centrale dell'utente. Due sezioni principali.

```
┌──────┬──────────────────────────────────────────────────┐
│  v   │                                                  │
│      │  Buongiorno, Leo                                 │
│  ◆   │                                                  │
│  ◇   │  ┌──────────────────────────────────────────┐    │
│  ⚙   │  │  + Nuovo progetto                        │    │
│      │  └──────────────────────────────────────────┘    │
│      │                                                  │
│      │  PROGETTI RECENTI                                │
│      │  ┌────────────┐ ┌────────────┐ ┌────────────┐   │
│      │  │ Sicurezza  │ │ Onboarding │ │ GDPR       │   │
│      │  │ 12 moduli  │ │ 8 moduli   │ │ 6 moduli   │   │
│      │  │ 4h • Ready │ │ 2h • Draft │ │ 1h • Ready │   │
│      │  └────────────┘ └────────────┘ └────────────┘   │
│      │                                                  │
│      │  DOCUMENTI RECENTI              Vedi tutti →      │
│      │  ┌──────────────────────────────────────────┐    │
│      │  │ 📄 Manuale_Sicurezza.pdf   • Ready • 2.3MB│   │
│      │  │ 📄 Normativa_81.docx       • Ready • 890KB│   │
│      │  │ 📄 Procedure_DPI.pdf       • Processing...│   │
│      │  └──────────────────────────────────────────┘    │
│      │                                                  │
└──────┴──────────────────────────────────────────────────┘
```

#### Pagina 2: Libreria Documenti (route: `/documents`)

Gestione completa dei documenti con upload drag & drop.

```
┌──────┬──────────────────────────────────────────────────┐
│  v   │                                                  │
│      │  Documenti                    [Carica documento] │
│  ◇   │                                                  │
│  ◆   │  ┌──────────────────────────────────────────┐    │
│  ⚙   │  │                                          │    │
│      │  │    ┌ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┐     │    │
│      │  │    │                                │     │    │
│      │  │    │   Trascina qui i tuoi file     │     │    │
│      │  │    │   PDF, DOCX, MD, HTML          │     │    │
│      │  │    │                                │     │    │
│      │  │    │   oppure clicca per sfogliare  │     │    │
│      │  │    │                                │     │    │
│      │  │    └ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ┘     │    │
│      │  │                                          │    │
│      │  └──────────────────────────────────────────┘    │
│      │                                                  │
│      │  8 DOCUMENTI                                     │
│      │                                                  │
│      │  ┌──────────────────────────────────────────┐    │
│      │  │ Nome               Stato   Entità  Dim.  │    │
│      │  │─────────────────────────────────────────── │   │
│      │  │ 📕 Manuale Sic.    Ready    80     2.3MB │    │
│      │  │ 📘 Normativa 81    Ready    65     890KB │    │
│      │  │ 📗 Procedure DPI   Ready    55     1.1MB │    │
│      │  │ 📙 Emergenze       ⟳ 45%   —      3.2MB │    │
│      │  └──────────────────────────────────────────┘    │
│      │                                                  │
└──────┴──────────────────────────────────────────────────┘
```

**Upload documenti:**
- **Drag & drop**: zona tratteggiata sempre visibile in cima alla pagina
- **Click per sfogliare**: apre il file picker del sistema operativo
- **File picker filtrato**: `accept=".pdf,.docx,.doc,.md,.html,.htm,.txt"`
  Questo fa sì che il Finder (macOS) / Explorer (Windows) mostri SOLO i file compatibili.
  I file non compatibili appaiono grigi e non selezionabili.
- **Multi-file**: l'utente può selezionare più file contemporaneamente
- **Progress per file**: ogni file mostra la sua barra di avanzamento durante l'upload e il processing
- **Stato**: uploaded → processing (con %) → ready → error

**Click su un documento → Preview:**

```
┌──────┬────────────────────┬─────────────────────────────┐
│  v   │  ← Documenti       │                             │
│      │                     │   PREVIEW DOCUMENTO         │
│  ◇   │  📕 Manuale Sic.   │                             │
│  ◆   │                     │  ┌───────────────────────┐  │
│  ⚙   │  Stato: Ready       │  │                       │  │
│      │  80 entità           │  │  (rendering PDF/DOCX  │  │
│      │  40 relazioni        │  │   del documento       │  │
│      │  12 immagini         │  │   originale)          │  │
│      │  Pipeline: v15.2.2   │  │                       │  │
│      │                     │  │  Pagina 1 di 45       │  │
│      │  KNOWLEDGE GRAPH    │  │                       │  │
│      │  ┌───────────────┐  │  │                       │  │
│      │  │  (mini graph  │  │  └───────────────────────┘  │
│      │  │   preview)    │  │                             │
│      │  └───────────────┘  │  Navigazione pagine:        │
│      │                     │  ◀ 1 2 3 ... 45 ▶           │
│      │  [Usa in progetto]  │                             │
│      │  [Elimina]          │                             │
└──────┴────────────────────┴─────────────────────────────┘
```

**Preview documento:**
- Per **PDF**: rendering nativo con `<iframe>` o libreria come `react-pdf` (pdfjs)
- Per **DOCX**: conversione server-side a HTML o PDF per preview
- Per **MD/HTML**: rendering diretto nel browser
- Navigazione pagine per documenti lunghi
- Sidebar con metadati del documento e mini knowledge graph

#### Pagina 3: Progetto (route: `/project/:id`)

Il workspace principale dove l'utente configura e genera materiale.
Layout split: chat a sinistra, canvas a destra.

```
┌──────┬────────────────────┬─────────────────────────────┐
│  v   │  VOPA Engine       │  Draft Saved   [Export]     │
│      │  ●                  │                             │
│  ◆   │                     │  ┌───────────────────────┐  │
│  ◇   │  Ho analizzato i   │  │                       │  │
│  ⚙   │  tuoi 3 documenti. │  │   (Course Studio /    │  │
│      │  Il KG è pronto.   │  │    Preview materiale)  │  │
│      │                     │  │                       │  │
│      │  Cosa vuoi creare? │  │   Rendering con stile  │  │
│      │                     │  │   Peak Premium:        │  │
│      │  > Corso completo  │  │   Newsreader serif,    │  │
│      │  > Quiz/Verifica   │  │   margini generosi,    │  │
│      │  > Slide           │  │   callout border-left  │  │
│      │  > Flashcard       │  │                       │  │
│      │                     │  │                       │  │
│      │  ┃ Utente:          │  │                       │  │
│      │  ┃ "Corso di 4h     │  │                       │  │
│      │  ┃ per neoassunti"  │  └───────────────────────┘  │
│      │                     │                             │
│      │  __________________ │                             │
│      │  Scrivi...      ↑  │                             │
└──────┴────────────────────┴─────────────────────────────┘
```

**Selezione documenti per la generazione:**

Quando l'utente crea un progetto o inizia una chat di configurazione,
deve poter **scegliere quali documenti** usare come fonte. Questo avviene in due modi:

1. **Al momento della creazione del progetto**: seleziona documenti dalla libreria
2. **Nella chat di configurazione**: l'AI può chiedere "Vuoi usare tutti e 3 i documenti
   o solo alcuni?" e l'utente seleziona

```
┌────────────────────────────────────────┐
│  Seleziona documenti per questo progetto│
│                                        │
│  ☑ 📕 Manuale Sicurezza    80 entità   │
│  ☑ 📘 Normativa 81/08      65 entità   │
│  ☐ 📗 Procedure DPI        55 entità   │  ← non selezionato
│  ☐ 📙 Emergenze            ⟳ Processing │  ← disabilitato (non ready)
│                                        │
│  Totale: 145 entità da 2 documenti     │
│                                        │
│  [Conferma]                            │
└────────────────────────────────────────┘
```

- Solo documenti con status "ready" sono selezionabili
- Documenti in "processing" sono visibili ma disabilitati (con icona ⟳ e percentuale)
- Documenti con "error" mostrano un warning e non sono selezionabili
- Il conteggio totale entità si aggiorna in tempo reale alla selezione

#### Pagina 4: I Miei Materiali (route: `/materials`)

Lista di tutti i materiali generati dall'utente, cross-progetto.

```
┌──────┬──────────────────────────────────────────────────┐
│  v   │                                                  │
│      │  I miei materiali                                │
│  ◆   │                                                  │
│  ◇   │  Filtri: [Tutti ▾] [Tutti i progetti ▾]         │
│  ⚙   │                                                  │
│      │  ┌──────────────────────────────────────────┐    │
│      │  │                                          │    │
│      │  │  📚 Sicurezza sul Lavoro — Neoassunti    │    │
│      │  │  Corso • 12 moduli • 4h                  │    │
│      │  │  Progetto: Formazione 2026 • Ready       │    │
│      │  │  Modificato: 2 ore fa                    │    │
│      │  │                                          │    │
│      │  │  📝 Verifica Finale Sicurezza             │    │
│      │  │  Quiz • 30 domande • 3 sezioni           │    │
│      │  │  Progetto: Formazione 2026 • Ready       │    │
│      │  │  Modificato: ieri                        │    │
│      │  │                                          │    │
│      │  │  📊 Presentazione GDPR                    │    │
│      │  │  Slide • 24 slide • 45 min               │    │
│      │  │  Progetto: Compliance • Generating...    │    │
│      │  │  Creato: oggi                            │    │
│      │  │                                          │    │
│      │  └──────────────────────────────────────────┘    │
│      │                                                  │
└──────┴──────────────────────────────────────────────────┘
```

**Filtri:**
- Per tipo: Tutti, Corso, Quiz, Slide, Flashcard, Checklist, Mappa
- Per progetto
- Per stato: Tutti, Ready, Generating, Draft

**Click su un materiale** → apre il Course Studio (Pagina 3) in modalità editing.

#### Pagina 5: Course Studio — Editor (route: `/project/:id/material/:mid`)

L'editor WYSIWYG dove l'utente modifica il materiale generato.
Il content_md viene renderizzato con lo stile Peak Premium.

```
┌──────┬────────────────────┬─────────────────────────────┐
│  v   │  ← Progetto        │  Modulo 3 di 12            │
│      │                     │                             │
│  ◆   │  MODULI             │       LEARNING MODULE 03    │
│  ◇   │                     │                             │
│  ⚙   │  1. Introduzione ✓ │    Dispositivi di           │
│      │  2. Normativa    ✓ │    Protezione Individuale   │
│      │  3. DPI          ● │                             │
│      │  4. Rischi fisici   │    In the event of an      │
│      │  5. Segnaletica     │    emergency, clear        │
│      │  6. ...             │    comprehension of the    │
│      │                     │    architectural layout... │
│      │  ─────────────────  │                             │
│      │                     │    ┃ Sotto nessuna         │
│      │  QUIZ MODULO 3     │    ┃ circostanza gli        │
│      │  5 domande          │    ┃ ascensori centrali... │
│      │  [Modifica quiz]   │                             │
│      │                     │    [Fig 1. Tipologie DPI]  │
│      │  ─────────────────  │                             │
│      │  Bloom: Apply       │    I punti di raccolta...  │
│      │  Durata: 15 min     │                             │
│      │  8 entità           │    ───────────────────      │
│      │                     │    + Aggiungi immagine      │
│      │  [Rigenera modulo] │                             │
└──────┴────────────────────┴─────────────────────────────┘
```

**Principi dell'editor:**
- Il pannello destro è il **Markdown viewer** stile Peak Premium (Newsreader serif, 640px max-width, margini generosi)
- Click su un blocco di testo → diventa editabile inline (WYSIWYG)
- Callout, heading, immagini, liste — tutto renderizzato con lo stile editoriale
- Bottoni di edit **appaiono al hover** a sinistra del blocco (come in hr_ui_peak_premium.html)
- Sidebar sinistra: lista moduli navigabile, metadati, quiz editor
- "Aggiungi immagine" in fondo al contenuto: apre picker con immagini dal KG, upload, o genera AI

---

### Navigazione Sidebar (tutte le pagine)

```
┌────┐
│ v  │ ← Logo, click → Dashboard
│    │
│ ◆  │ ← Dashboard / Progetti       (route: /)
│ 📄 │ ← Documenti                   (route: /documents)
│ 📚 │ ← I miei materiali            (route: /materials)
│ ⚙  │ ← Impostazioni               (route: /settings)
│    │
│    │
│    │
│ ?  │ ← Help (in fondo)
└────┘
```

4 sezioni di navigazione principali (+ help). Active state: `text-ink-900`.
Inactive: `text-ink-400`. Hover: `spring-transition hover:text-ink-900`.

---

### Accessibilità (Keyboard + Screen Reader)

L'applicazione è **desktop-only** e deve supportare navigazione completa da tastiera
e screen reader. Non è un focus v1 il contrasto colori.

**Keyboard navigation:**
- `Tab` / `Shift+Tab` per navigare tra elementi interattivi
- `Enter` / `Space` per attivare bottoni e link
- `Escape` per chiudere modal, drawer, dropdown
- `Arrow keys` per navigare liste (moduli, documenti, versioni)
- Focus indicator visibile su tutti gli elementi interattivi (outline ring)
- Skip-to-content link nascosto (visibile su focus)

**Screen reader:**
- Tutti i bottoni con icona hanno `aria-label` descrittivo
- Sezioni della pagina con `role="region"` e `aria-label`
- Live regions (`aria-live="polite"`) per:
  - Progresso generazione ("Modulo 3 di 12 completato")
  - Upload status ("Documento caricato con successo")
  - Messaggi chat ("Nuova risposta dall'AI")
- Immagini con `alt` text descrittivo
- Form con `<label>` associati e error messages con `aria-describedby`

**Regola implementativa:** ogni componente nuovo deve avere keyboard e ARIA support
come requisito, non come task separato.

### Ricerca Globale

Barra di ricerca accessibile da ogni pagina (shortcut: `Cmd+K` / `Ctrl+K`).

```
┌────────────────────────────────────────────┐
│  🔍 Cerca documenti, materiali, moduli...   │
│                                            │
│  "sicurezza"                               │
│                                            │
│  DOCUMENTI (3)                             │
│  📕 Manuale Sicurezza sul Lavoro           │
│  📘 Normativa D.Lgs 81/08                  │
│  📗 Procedure DPI                          │
│                                            │
│  MATERIALI (2)                             │
│  📚 Corso Sicurezza — Neoassunti           │
│  📝 Verifica Finale Sicurezza              │
│                                            │
│  MODULI (5)                                │
│  "...i dispositivi di protezione..."       │
│  "...procedure di evacuazione..."          │
│  ...                                       │
└────────────────────────────────────────────┘
```

Risultati raggruppati per tipo, ordinati per rilevanza (ts_rank).
Click su un risultato → navigazione diretta alla pagina.

---

## 5. API Routing

Tutte le route richiedono `Authorization: Bearer <token>` (OIDC da Zitadel).
Il middleware estrae `user_id` + `org_id` dal token → ogni query è filtrata per tenant.

```
# ═══════════════════════════════════════
# AUTH (gestita da Zitadel, zero endpoint custom)
# ═══════════════════════════════════════
#
# Login/Register/Logout/MFA/SSO → Zitadel hosted login page
# Flusso OIDC (vedi §4 Auth per dettaglio persistenza sessione):
# 1. Frontend → redirect a Zitadel (Authorization Code + PKCE)
# 2. Utente si autentica (email/pw, Azure AD, Okta, LDAP, passkey)
# 3. Zitadel → redirect al frontend con authorization code
# 4. Frontend scambia code → access_token (memoria) + refresh_token (cookie httpOnly)
# 5. Ogni request: Authorization: Bearer <access_token>
# 6. Backend verifica con JWKS endpoint Zitadel
# 7. Primo login → crea user in PostgreSQL (mirror da Zitadel)
# 8. Nuova tab → refresh_token cookie presente → nuovo access_token silente → già dentro
# 9. Token scaduto → Axios interceptor fa refresh automatico → trasparente per l'utente

# ═══════════════════════════════════════
# USERS
# ═══════════════════════════════════════

GET    /api/v1/users/me                     → profilo utente corrente
PUT    /api/v1/users/me                     → aggiorna profilo (nome, company)
GET    /api/v1/users/me/preferences         → preferenze UI/generazione
PUT    /api/v1/users/me/preferences         → salva preferenze
DELETE /api/v1/users/me                     → cancella account + tutti i dati (GDPR)
GET    /api/v1/users/me/export              → export dati personali in ZIP (GDPR)

# ═══════════════════════════════════════
# ORGANIZATIONS (per org_admin)
# ═══════════════════════════════════════

GET    /api/v1/org                          → info organizzazione corrente
GET    /api/v1/org/members                  → lista membri dell'organizzazione
GET    /api/v1/org/usage                    → statistiche uso (documenti, generazioni, storage)

# ═══════════════════════════════════════
# DOCUMENTS
# ═══════════════════════════════════════

GET    /api/v1/documents                    → lista documenti utente (paginata, filtrabile per status)
POST   /api/v1/documents                    → upload documento (multipart/form-data)
                                               → salva su MinIO
                                               → crea record in PostgreSQL
                                               → lancia job pipeline v15.2.2 (ARQ)
                                               → risponde subito con document_id + job_id
GET    /api/v1/documents/{id}               → dettaglio documento + stato KG + stats
DELETE /api/v1/documents/{id}               → cancella documento + KG in FalkorDB + file su MinIO
POST   /api/v1/documents/{id}/reprocess     → rilancia pipeline (se errore o upgrade pipeline)

# Progresso pipeline (SSE)
GET    /api/v1/documents/{id}/progress      → SSE stream: {step, stage, progress%, message}

# Knowledge Graph del documento (dati da FalkorDB)
GET    /api/v1/documents/{id}/knowledge                → summary: entity_count, relation_count, chapters, classification
GET    /api/v1/documents/{id}/knowledge/entities        → lista entità (paginata, filtrabile per type, chapter, search)
GET    /api/v1/documents/{id}/knowledge/entities/{eid}  → dettaglio entità + relazioni + chunks + immagini
GET    /api/v1/documents/{id}/knowledge/relations       → lista relazioni (filtrabile per tipo)
GET    /api/v1/documents/{id}/knowledge/chapters        → struttura capitoli con entità count per capitolo
GET    /api/v1/documents/{id}/knowledge/graph           → dati per visualizzazione grafo (nodi + archi, per frontend)
GET    /api/v1/documents/{id}/knowledge/images          → immagini estratte
GET    /api/v1/documents/{id}/knowledge/search          → ricerca semantica su chunks (query → vector search FalkorDB)

# ═══════════════════════════════════════
# PROJECTS
# ═══════════════════════════════════════

GET    /api/v1/projects                     → lista progetti utente
POST   /api/v1/projects                     → crea progetto (title, description)
GET    /api/v1/projects/{id}                → dettaglio progetto + documenti + materiali + stats
PUT    /api/v1/projects/{id}                → aggiorna titolo/descrizione
DELETE /api/v1/projects/{id}                → cancella progetto (non cancella documenti)

# Documenti nel progetto
GET    /api/v1/projects/{id}/documents              → lista documenti nel progetto
POST   /api/v1/projects/{id}/documents              → aggiungi documento(i) al progetto {document_ids: [...]}
DELETE /api/v1/projects/{id}/documents/{doc_id}     → rimuovi documento dal progetto

# Knowledge Graph aggregato del progetto (cross-document)
GET    /api/v1/projects/{id}/knowledge              → KG unificato: entità + relazioni da tutti i doc del progetto
GET    /api/v1/projects/{id}/knowledge/graph         → dati visualizzazione grafo aggregato
GET    /api/v1/projects/{id}/knowledge/search        → ricerca semantica cross-document

# ═══════════════════════════════════════
# CHAT (conversazioni per progetto)
# Due tipi: general (domande sul KG) e configuration (costruzione materiale)
# ═══════════════════════════════════════

GET    /api/v1/projects/{id}/chat/sessions           → lista conversazioni del progetto
                                                        ?type=general|configuration (filtro opzionale)
POST   /api/v1/projects/{id}/chat/sessions           → nuova conversazione
                                                        body: {session_type: "general"|"configuration"}
                                                        se configuration → AI inizia con domanda su tipo materiale
GET    /api/v1/chat/sessions/{sid}                   → dettaglio conversazione + messaggi + config_state
DELETE /api/v1/chat/sessions/{sid}                   → cancella conversazione

# Messaggi (il cuore dell'interazione)
POST   /api/v1/chat/sessions/{sid}/messages          → invia messaggio utente (SSE streaming response)
                                                        → AI ha contesto: progetto, documenti, KG, materiali, config_state
                                                        → Per session "configuration":
                                                          • AI fa domande strutturate (obiettivi, audience, durata...)
                                                          • AI propone config (message_type: config_proposal)
                                                          • AI propone struttura moduli (message_type: structure_proposal)
                                                          • Utente approva → message_type: generation_trigger → avvia pipeline
                                                        → Per session "general":
                                                          • Domande libere sul KG, documenti, materiali esistenti

# Stato configurazione (solo per session_type = configuration)
GET    /api/v1/chat/sessions/{sid}/config            → config_state corrente {collected, pending, current_config}
POST   /api/v1/chat/sessions/{sid}/config/approve    → utente approva la config → avvia Structure Builder
                                                        → crea materiale con status "pending"
                                                        → lancia KG Quality Gate + Structure Builder
                                                        → risponde con material_id + job_id

# ═══════════════════════════════════════
# MATERIALS (genera + gestisci tutti i tipi di materiale)
# ═══════════════════════════════════════

# Struttura proposta (dopo Structure Builder, prima della generazione)
GET    /api/v1/materials/{id}/structure              → struttura proposta dal Structure Builder
                                                        {modules: [{title, entities, bloom, duration, transitions}]}
POST   /api/v1/materials/{id}/structure/approve      → utente approva struttura → avvia Content Generation
POST   /api/v1/materials/{id}/structure/modify       → utente modifica struttura {modules: [...aggiornati]}
                                                        → ricalcola e ripropone

# Progresso generazione
GET    /api/v1/materials/{id}/progress               → SSE progresso generazione
                                                        {step: "kg_quality_gate|structure|content|assessment|quality_check",
                                                         module: 3, total: 10, percent: 45, message: "Scrivendo Modulo 3..."}

# KG Quality Gate result
GET    /api/v1/materials/{id}/coverage               → risultato quality gate
                                                        {score: 0.87, level: "green", gaps: [...], warnings: [...]}

# CRUD materiali
GET    /api/v1/projects/{id}/materials               → lista materiali del progetto (filtrabile per tipo, status)
GET    /api/v1/materials/{id}                        → dettaglio materiale completo (con tutti i moduli)
PUT    /api/v1/materials/{id}                        → aggiorna materiale (titolo, config)
DELETE /api/v1/materials/{id}                        → cancella materiale

# Moduli (editing granulare nel Course Studio)
GET    /api/v1/materials/{id}/modules                → lista moduli ordinata
POST   /api/v1/materials/{id}/modules                → aggiungi modulo manuale
GET    /api/v1/materials/{id}/modules/{mid}          → dettaglio singolo modulo (content_md, notes_md, assessment)
PUT    /api/v1/materials/{id}/modules/{mid}          → modifica contenuto modulo (WYSIWYG save)
DELETE /api/v1/materials/{id}/modules/{mid}          → rimuovi modulo
PATCH  /api/v1/materials/{id}/modules/reorder        → riordina moduli {order: [mid1, mid2, ...]}

# Rigenerazione singolo modulo
POST   /api/v1/materials/{id}/modules/{mid}/regenerate → rigenera un modulo
                                                          body: {instructions: "Rendi più pratico, aggiungi un esempio"}

# Versioning moduli
GET    /api/v1/materials/{id}/modules/{mid}/versions     → lista versioni (version_number, source, timestamp)
GET    /api/v1/materials/{id}/modules/{mid}/versions/{v}  → contenuto di una versione specifica
POST   /api/v1/materials/{id}/modules/{mid}/restore       → ripristina versione
                                                            body: {version_number: 1}

# Ripresa generazione (dopo errore)
POST   /api/v1/materials/{id}/resume                     → riprende generazione da dove si è fermata
                                                            legge generation_progress, riparte dal modulo fallito

# ═══════════════════════════════════════
# EXPORT
# ═══════════════════════════════════════

GET    /api/v1/export/formats                        → formati disponibili per tipo materiale
POST   /api/v1/materials/{id}/export                 → avvia export {format: "scorm12|pdf|pptx|docx|html5|svg|json"}
                                                        → job ARQ, risponde con export_id
GET    /api/v1/exports/{id}                          → stato export + metadata
GET    /api/v1/exports/{id}/download                 → download file esportato (redirect a MinIO presigned URL)

# ═══════════════════════════════════════
# JOBS (stato lavori in background)
# ═══════════════════════════════════════

GET    /api/v1/jobs                                  → lista job utente (paginata, filtrabile per tipo/status)
GET    /api/v1/jobs/{id}                             → dettaglio job (tipo, status, progress, started_at, completed_at, error)
POST   /api/v1/jobs/{id}/cancel                      → annulla job in corso

# ═══════════════════════════════════════
# IMAGES (immagini generate da AI)
# ═══════════════════════════════════════

POST   /api/v1/images/generate                       → genera immagine con Banana Nano 2 Pro
                                                        body: {prompt, style, dimensions}
GET    /api/v1/images/{id}                           → metadata immagine
GET    /api/v1/images/{id}/download                  → download immagine (MinIO presigned URL)

# ═══════════════════════════════════════
# SEARCH (ricerca globale)
# ═══════════════════════════════════════

GET    /api/v1/search                                → ricerca globale full-text
                                                        ?q=sicurezza&type=all|documents|materials|modules
                                                        → PostgreSQL tsvector con lingua dinamica per documento
                                                          (detected_language → search_language config)
                                                        → ts_rank per rilevanza, risultati raggruppati per tipo con snippet
                                                        → rispetta filtro user_id/org_id (multi-tenant)

# ═══════════════════════════════════════
# QUOTAS (limiti organizzazione)
# ═══════════════════════════════════════

GET    /api/v1/org/quotas                            → limiti e usage corrente dell'organizzazione
                                                        {max_documents, current_documents, max_storage, current_storage, ...}
                                                        (per ora tutti i max sono NULL = illimitato)

# ═══════════════════════════════════════
# ADMIN (solo ruolo admin)
# ═══════════════════════════════════════

GET    /api/v1/admin/stats                           → statistiche piattaforma (utenti, documenti, generazioni)
GET    /api/v1/admin/users                           → lista utenti (paginata)
GET    /api/v1/admin/jobs                            → lista tutti i job (monitoring)
GET    /api/v1/admin/health                          → health check dettagliato (postgres, falkordb, redis, minio, zitadel)
PUT    /api/v1/admin/org/{org_id}/quotas             → aggiorna limiti di un'organizzazione (solo admin)
```

---

## 6. Database Schema

### 6.1 PostgreSQL — Schema completo

```sql
-- ═══════════════════════════════════════
-- USERS (mirror da Zitadel, no password)
-- Creato/aggiornato automaticamente al primo login via OIDC
-- ═══════════════════════════════════════

CREATE TABLE users (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    zitadel_user_id VARCHAR(255) UNIQUE NOT NULL,
    zitadel_org_id VARCHAR(255),
    email VARCHAR(255) UNIQUE NOT NULL,
    name VARCHAR(100),
    surname VARCHAR(100),
    company VARCHAR(200),
    avatar_url VARCHAR(1000),
    role VARCHAR(20) DEFAULT 'user',      -- user | admin | org_admin
    is_active BOOLEAN DEFAULT TRUE,
    last_login_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_users_org ON users(zitadel_org_id);

-- Preferenze utente (UI, generazione, lingua)
CREATE TABLE user_preferences (
    user_id UUID PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
    language VARCHAR(10) DEFAULT 'it',           -- it | en | es | fr | de
    default_audience VARCHAR(50),                -- HR | school | university
    default_tone VARCHAR(50),                    -- formal | conversational | academic
    default_level VARCHAR(50),                   -- beginner | intermediate | advanced
    ui_theme VARCHAR(20) DEFAULT 'light',        -- light | dark | system
    notifications_enabled BOOLEAN DEFAULT TRUE,
    preferences_json JSONB DEFAULT '{}',         -- estensibile per future preferenze
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- ═══════════════════════════════════════
-- DOCUMENTS
-- ═══════════════════════════════════════

CREATE TABLE documents (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_id VARCHAR(255),                          -- per query multi-tenant veloci
    filename VARCHAR(500) NOT NULL,
    original_filename VARCHAR(500) NOT NULL,       -- nome originale (prima di sanitizzazione)
    mime_type VARCHAR(100) NOT NULL,
    size_bytes BIGINT NOT NULL,
    page_count INT,
    minio_path VARCHAR(1000) NOT NULL,
    status VARCHAR(20) DEFAULT 'uploaded',         -- uploaded | processing | ready | error
    error_message TEXT,
    falkordb_graph_id VARCHAR(100),                -- "kg_{document_id}"
    entity_count INT DEFAULT 0,
    relation_count INT DEFAULT 0,
    chunk_count INT DEFAULT 0,
    image_count INT DEFAULT 0,
    classification JSONB,                          -- {document_type, domain, sub_domain, level, language, confidence}
    detected_language VARCHAR(10),                  -- 'en', 'it', 'es', 'fr', 'de' — estratto dalla pipeline v15.2.2
    search_language VARCHAR(20) DEFAULT 'simple',   -- PostgreSQL text search config: 'english', 'italian', 'spanish', 'french', 'german', 'simple'
    pipeline_version VARCHAR(20),                  -- "v15.2.2"
    uploaded_at TIMESTAMPTZ DEFAULT now(),
    processing_started_at TIMESTAMPTZ,
    processed_at TIMESTAMPTZ
);

CREATE INDEX idx_documents_user ON documents(user_id);
CREATE INDEX idx_documents_org ON documents(org_id);
CREATE INDEX idx_documents_status ON documents(status);

-- ═══════════════════════════════════════
-- PROJECTS
-- ═══════════════════════════════════════

CREATE TABLE projects (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_id VARCHAR(255),
    title VARCHAR(500) NOT NULL,
    description TEXT,
    cover_image_url VARCHAR(1000),
    document_count INT DEFAULT 0,
    material_count INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_projects_user ON projects(user_id);
CREATE INDEX idx_projects_org ON projects(org_id);

-- N:N progetti ↔ documenti
CREATE TABLE project_documents (
    project_id UUID REFERENCES projects(id) ON DELETE CASCADE,
    document_id UUID REFERENCES documents(id) ON DELETE CASCADE,
    added_at TIMESTAMPTZ DEFAULT now(),
    PRIMARY KEY (project_id, document_id)
);

-- ═══════════════════════════════════════
-- CHAT (conversazioni legate a un progetto)
-- Due tipi: general (domande libere) e configuration (costruzione materiale)
-- ═══════════════════════════════════════

CREATE TABLE chat_sessions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title VARCHAR(500),                            -- auto-generato dal primo messaggio
    session_type VARCHAR(30) DEFAULT 'general',    -- general | configuration
    --
    -- SOLO per session_type = 'configuration':
    -- Stato della raccolta informazioni (l'AI sa cosa ha già chiesto e cosa manca)
    config_state JSONB,                            -- {
                                                    --   material_type: "course",
                                                    --   collected: {objectives: true, audience: true, duration: false, ...},
                                                    --   pending_questions: ["duration", "tone"],
                                                    --   current_config: { ... partial config ... }
                                                    -- }
    config_status VARCHAR(20),                     -- NULL | collecting | ready | approved | generating
                                                    -- collecting = AI sta facendo domande
                                                    -- ready = config completa, in attesa approvazione
                                                    -- approved = utente ha approvato
                                                    -- generating = generazione avviata
    material_id UUID REFERENCES materials(id),     -- materiale generato da questa config (set dopo generazione)
    --
    message_count INT DEFAULT 0,
    last_message_at TIMESTAMPTZ,
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_chat_sessions_project ON chat_sessions(project_id);
CREATE INDEX idx_chat_sessions_config ON chat_sessions(project_id, session_type)
    WHERE session_type = 'configuration';

CREATE TABLE chat_messages (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id UUID NOT NULL REFERENCES chat_sessions(id) ON DELETE CASCADE,
    role VARCHAR(20) NOT NULL,                     -- user | assistant | system
    content TEXT NOT NULL,                         -- testo del messaggio (Markdown)
    message_type VARCHAR(30) DEFAULT 'text',       -- text | config_proposal | structure_proposal
                                                    --   | generation_trigger | edit_command
                                                    -- config_proposal: AI mostra config proposta (con JSON in metadata)
                                                    -- structure_proposal: AI mostra struttura moduli proposta
                                                    -- generation_trigger: utente approva → avvia generazione
    metadata JSONB,                                -- {
                                                    --   tokens_in, tokens_out, model,
                                                    --   proposed_config: {...},     // per config_proposal
                                                    --   proposed_structure: {...},  // per structure_proposal
                                                    --   tool_calls: [...],
                                                    -- }
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_chat_messages_session ON chat_messages(session_id, created_at);

-- ═══════════════════════════════════════
-- MATERIALS (tutti i tipi di materiale generato)
-- ═══════════════════════════════════════

CREATE TABLE materials (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    org_id VARCHAR(255),
    material_type VARCHAR(50) NOT NULL,            -- course | quiz | slides | flashcards | checklist | map
    title VARCHAR(500),
    description TEXT,
    --
    -- Config: output della conversazione di configurazione (§3.4.1)
    -- Contiene tutto ciò che serve per generare il materiale:
    -- objectives, audience, duration, tone, bloom_distribution, modules, layout_preset, etc.
    config JSONB NOT NULL,
    --
    -- Flusso stati:
    -- pending → kg_check → structuring → awaiting_approval → generating → ready
    --                                                                    → error (in qualsiasi punto)
    status VARCHAR(30) DEFAULT 'pending',          -- pending: config approvata, in coda
                                                    -- kg_check: KG Quality Gate in corso
                                                    -- structuring: Structure Builder in esecuzione
                                                    -- awaiting_approval: struttura pronta, attende utente
                                                    -- generating: Content/Assessment Generator in corso
                                                    -- ready: generazione completata, pronto per editing
                                                    -- error: errore in qualsiasi fase
    error_message TEXT,
    --
    -- Risultato KG Quality Gate
    coverage_score FLOAT,                          -- 0.0-1.0 dal KG Quality Gate
    coverage_report JSONB,                         -- {score, level, gaps: [...], warnings: [...]}
    --
    -- Struttura proposta (output Structure Builder, prima dell'approvazione)
    proposed_structure JSONB,                      -- {modules: [{title, entities, bloom, duration, transitions}]}
    --
    module_count INT DEFAULT 0,
    total_duration_minutes INT,
    chat_session_id UUID REFERENCES chat_sessions(id), -- conversazione che ha creato la config
    source_document_ids UUID[],                    -- documenti sorgente (snapshot al momento della generazione)
    layout_preset VARCHAR(50) DEFAULT 'editorial', -- preset layout scelto
    generation_stats JSONB,                        -- {tokens_used, generation_time_s, modules_generated,
                                                    --  model, pipeline_version}
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_materials_project ON materials(project_id);
CREATE INDEX idx_materials_user ON materials(user_id);
CREATE INDEX idx_materials_type ON materials(material_type);

-- Moduli (per tutti i tipi di materiale — vedi §3.2 per formato per tipo)
CREATE TABLE material_modules (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    material_id UUID NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    order_index INT NOT NULL,
    title VARCHAR(500) NOT NULL,
    content_md TEXT,                                -- Markdown: contenuto principale editabile dall'utente
                                                    -- Corso: testo lezione | Slide: contenuto slide
                                                    -- Flashcard: fronte | Checklist: step con checkbox
                                                    -- Verifica: intestazione sezione | Mappa: NULL
    notes_md TEXT,                                  -- Markdown: contenuto secondario
                                                    -- Slide: note speaker | Verifica: soluzioni docente
                                                    -- Flashcard: retro card | Checklist: note operative
    assessment JSONB,                              -- Dati strutturati tipo-specifici (editati via form UI):
                                                    -- Corso: {questions: [...]}
                                                    -- Verifica: {questions: [...], grading: {...}}
                                                    -- Slide: {layout, transition}
                                                    -- Mappa: {nodes: [...], edges: [...]}
    source_entity_ids TEXT[],                      -- entità KG usate per generare questo modulo
    source_chunk_ids TEXT[],                       -- chunk usati come contesto
    duration_minutes INT,
    bloom_level VARCHAR(30),                       -- remember | understand | apply | analyze | evaluate | create
    is_manually_edited BOOLEAN DEFAULT FALSE,
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_modules_material ON material_modules(material_id, order_index);

-- ═══════════════════════════════════════
-- MODULE VERSIONS (cronologia modifiche per ripristino)
-- Ogni salvataggio crea una nuova versione. Max 50 per modulo.
-- Le versioni AI non vengono mai eliminate.
-- ═══════════════════════════════════════

CREATE TABLE module_versions (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    module_id UUID NOT NULL REFERENCES material_modules(id) ON DELETE CASCADE,
    version_number INT NOT NULL,
    source VARCHAR(30) NOT NULL,                   -- ai | user | ai_regenerate | restore
    content_md TEXT,
    notes_md TEXT,
    assessment JSONB,
    restored_from INT,                             -- se source = 'restore', da quale version_number
    instructions TEXT,                             -- se source = 'ai_regenerate', istruzioni utente
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_versions_module ON module_versions(module_id, version_number DESC);
-- Versioni AI protette dalla pulizia automatica
CREATE INDEX idx_versions_ai ON module_versions(module_id)
    WHERE source IN ('ai', 'ai_regenerate');

-- ═══════════════════════════════════════
-- ORG QUOTAS (limiti per organizzazione)
-- Per ora tutti impostati a NULL (= illimitato).
-- Il middleware quota controlla prima di ogni operazione.
-- ═══════════════════════════════════════

CREATE TABLE org_quotas (
    org_id VARCHAR(255) PRIMARY KEY,
    -- Limiti storage
    max_documents INT,                             -- NULL = illimitato
    max_storage_bytes BIGINT,                      -- NULL = illimitato
    -- Limiti generazione
    max_generations_per_month INT,                 -- NULL = illimitato
    max_modules_per_generation INT,                -- NULL = illimitato
    -- Limiti AI
    max_tokens_per_month BIGINT,                   -- NULL = illimitato
    allowed_models TEXT[],                          -- NULL = tutti, oppure {'sonnet-4.6', 'haiku-4.5'}
    -- Limiti utenti
    max_users INT,                                 -- NULL = illimitato
    max_projects INT,                              -- NULL = illimitato
    --
    -- Usage counters (aggiornati in tempo reale)
    current_documents INT DEFAULT 0,
    current_storage_bytes BIGINT DEFAULT 0,
    current_generations_this_month INT DEFAULT 0,
    current_tokens_this_month BIGINT DEFAULT 0,
    current_users INT DEFAULT 0,
    --
    -- Reset mensile
    month_reset_at TIMESTAMPTZ,                    -- quando resettare i contatori mensili
    --
    plan_name VARCHAR(50) DEFAULT 'unlimited',     -- unlimited | starter | professional | enterprise
    created_at TIMESTAMPTZ DEFAULT now(),
    updated_at TIMESTAMPTZ DEFAULT now()
);

-- ═══════════════════════════════════════
-- SEARCH (indice full-text per ricerca rapida)
-- PostgreSQL tsvector per search su documenti, materiali, moduli
-- ═══════════════════════════════════════

-- Indice full-text su documenti
ALTER TABLE documents ADD COLUMN search_vector tsvector;
CREATE INDEX idx_documents_search ON documents USING GIN(search_vector);
-- Trigger: aggiorna search_vector su INSERT/UPDATE di filename, original_filename
-- La lingua per tsvector viene dalla classificazione del documento (pipeline v15.2.2)
-- PostgreSQL text search configs: 'italian', 'english', 'spanish', 'french', 'german', 'simple' (fallback)
-- Il trigger legge documents.classification->>'language' e usa la config corrispondente
--
-- search_vector = to_tsvector(doc_language_config, coalesce(filename,'') || ' ' || coalesce(original_filename,''))

-- Indice full-text su materiali (lingua ereditata dal progetto/documenti sorgente)
ALTER TABLE materials ADD COLUMN search_vector tsvector;
ALTER TABLE materials ADD COLUMN search_language VARCHAR(20) DEFAULT 'simple';  -- pg text search config name
CREATE INDEX idx_materials_search ON materials USING GIN(search_vector);
-- search_vector = to_tsvector(search_language, coalesce(title,'') || ' ' || coalesce(description,''))

-- Indice full-text su moduli (lingua ereditata dal materiale)
ALTER TABLE material_modules ADD COLUMN search_vector tsvector;
CREATE INDEX idx_modules_search ON material_modules USING GIN(search_vector);
-- search_vector = to_tsvector(material.search_language, coalesce(title,'') || ' ' || coalesce(content_md,''))

-- ═══════════════════════════════════════
-- EXPORTS
-- ═══════════════════════════════════════

CREATE TABLE exports (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    material_id UUID NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    format VARCHAR(20) NOT NULL,                   -- scorm12 | scorm2004 | pdf | pptx | docx | html5 | json | svg | png
    status VARCHAR(20) DEFAULT 'pending',          -- pending | processing | ready | error
    error_message TEXT,
    minio_path VARCHAR(1000),
    file_size_bytes BIGINT,
    download_count INT DEFAULT 0,
    created_at TIMESTAMPTZ DEFAULT now(),
    completed_at TIMESTAMPTZ
);

CREATE INDEX idx_exports_material ON exports(material_id);

-- ═══════════════════════════════════════
-- JOBS (tracking lavori in background)
-- ═══════════════════════════════════════

CREATE TABLE jobs (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    job_type VARCHAR(50) NOT NULL,                 -- ingest | generate | export | reprocess | image_generate
    status VARCHAR(20) DEFAULT 'queued',           -- queued | running | completed | failed | cancelled
    progress FLOAT DEFAULT 0,                      -- 0.0 → 1.0
    current_step VARCHAR(100),                     -- "step_1_extraction", "module_3_content", ecc.
    message TEXT,                                  -- messaggio human-readable per il frontend
    error_message TEXT,
    -- Riferimenti all'oggetto lavorato
    document_id UUID REFERENCES documents(id) ON DELETE SET NULL,
    material_id UUID REFERENCES materials(id) ON DELETE SET NULL,
    export_id UUID REFERENCES exports(id) ON DELETE SET NULL,
    -- Timing
    queued_at TIMESTAMPTZ DEFAULT now(),
    started_at TIMESTAMPTZ,
    completed_at TIMESTAMPTZ,
    -- Metadata
    metadata JSONB                                 -- {arq_job_id, pipeline_version, ...}
);

CREATE INDEX idx_jobs_user ON jobs(user_id, status);
CREATE INDEX idx_jobs_status ON jobs(status) WHERE status IN ('queued', 'running');

-- ═══════════════════════════════════════
-- AI IMAGES (immagini generate da Banana Nano 2 Pro)
-- ═══════════════════════════════════════

CREATE TABLE ai_images (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    prompt TEXT NOT NULL,
    style VARCHAR(50),                             -- educational | diagram | illustration | icon
    minio_path VARCHAR(1000) NOT NULL,
    width INT,
    height INT,
    file_size_bytes BIGINT,
    material_id UUID REFERENCES materials(id) ON DELETE SET NULL,
    module_id UUID REFERENCES material_modules(id) ON DELETE SET NULL,
    created_at TIMESTAMPTZ DEFAULT now()
);

-- ═══════════════════════════════════════
-- AUDIT LOG (compliance enterprise)
-- ═══════════════════════════════════════

CREATE TABLE audit_logs (
    id BIGSERIAL PRIMARY KEY,                      -- BIGSERIAL, non UUID (performance su high volume)
    user_id UUID REFERENCES users(id) ON DELETE SET NULL,
    org_id VARCHAR(255),
    action VARCHAR(100) NOT NULL,                  -- document.upload | material.generate | export.download | user.delete | ...
    resource_type VARCHAR(50),                     -- document | project | material | export | user
    resource_id UUID,
    ip_address INET,
    user_agent VARCHAR(500),
    details JSONB,                                 -- dettagli extra per azione specifica
    created_at TIMESTAMPTZ DEFAULT now()
);

CREATE INDEX idx_audit_user ON audit_logs(user_id, created_at DESC);
CREATE INDEX idx_audit_org ON audit_logs(org_id, created_at DESC);
CREATE INDEX idx_audit_action ON audit_logs(action, created_at DESC);
-- Partizionamento per mese (per performance su grandi volumi)
-- CREATE TABLE audit_logs ... PARTITION BY RANGE (created_at);
```

### 6.2 FalkorDB — Knowledge Graph

Ogni documento ha un grafo separato in FalkorDB. Nome grafo: `kg_{document_id}`.

```cypher
// ═══════════════════════════════════════
// NODI
// ═══════════════════════════════════════

(:Entity {
    id: STRING,
    canonical_name: STRING,
    entity_type: STRING,           // concept | process | actor | artifact | norm | measure | source
    definition: STRING,
    definition_span: STRING,       // JSON: {text, chapter_id, section_id, chunk_start, chunk_end}
    aliases: [STRING],
    vote_count: INT,
    confidence: FLOAT,
    structural_signal: FLOAT,
    chapter_id: INT,
    section_id: STRING,
    section_level: INT,            // H1=1, H2=2, H3=3
    provenance: STRING,            // JSON array
    user_id: STRING,
    document_id: STRING
})

(:Chunk {
    id: STRING,
    content: STRING,
    section_title: STRING,
    page: INT,
    chapter_id: INT,
    embedding: vecf32(3072),
    user_id: STRING,
    document_id: STRING
})

(:Image {
    id: STRING,
    source_page: INT,
    minio_path: STRING,
    description: STRING,
    image_type: STRING,            // photo | diagram | chart | table | illustration
    user_id: STRING,
    document_id: STRING
})

// ═══════════════════════════════════════
// RELAZIONI (evidence_text obbligatoria)
// ═══════════════════════════════════════

(a)-[:PREREQUISITE     {strength, confidence, evidence, source_step}]->(b)
(a)-[:PART_OF          {confidence, evidence, source_step}]->(b)
(a)-[:IS_A             {confidence, evidence, source_step}]->(b)
(a)-[:CAUSES           {confidence, evidence, source_step}]->(b)
(a)-[:USES             {confidence, evidence, source_step}]->(b)
(a)-[:EXAMPLE_OF       {confidence, evidence, source_step}]->(b)
(a)-[:CONTRASTS_WITH   {confidence, evidence, source_step}]->(b)
(a)-[:RELATED_TO       {confidence, evidence, source_step}]->(b)

(e:Entity)-[:HAS_CHUNK]->(c:Chunk)
(i:Image)-[:ILLUSTRATES]->(e:Entity)

// ═══════════════════════════════════════
// INDICI
// ═══════════════════════════════════════

CREATE VECTOR INDEX FOR (c:Chunk) ON c.embedding
  OPTIONS {dimension: 3072, similarityFunction: 'cosine'}

CREATE INDEX FOR (e:Entity) ON e.canonical_name
CREATE INDEX FOR (e:Entity) ON e.entity_type
CREATE INDEX FOR (e:Entity) ON e.chapter_id
CREATE INDEX FOR (e:Entity) ON e.document_id
CREATE INDEX FOR (c:Chunk) ON c.document_id
CREATE INDEX FOR (c:Chunk) ON c.chapter_id
```

### 6.3 Query FalkorDB — Esempi chiave

```cypher
// ── Structure Builder ──

// Ordine moduli per prerequisiti
MATCH (a:Entity)-[:PREREQUISITE]->(b:Entity)
WHERE a.document_id IN $doc_ids
RETURN a, b ORDER BY a.structural_signal DESC

// Gerarchia part_of → raggruppamento moduli
MATCH (parent:Entity)<-[:PART_OF]-(child:Entity)
WHERE parent.document_id IN $doc_ids
RETURN parent, collect(child) AS children

// Catena prerequisiti completa (profondità N)
MATCH path = (start:Entity)-[:PREREQUISITE*]->(end:Entity)
WHERE start.document_id IN $doc_ids
RETURN path

// ── Content Generator ──

// Contesto completo di un modulo
MATCH (e:Entity)-[:HAS_CHUNK]->(c:Chunk)
WHERE e.id IN $module_entity_ids
OPTIONAL MATCH (img:Image)-[:ILLUSTRATES]->(e)
RETURN e, collect(DISTINCT c) AS chunks, collect(DISTINCT img) AS images

// ── GraphRAG (chat + ricerca semantica) ──

// Query ibrida: vector + grafo
CALL db.idx.vector.queryNodes('Chunk', 'embedding', 20, $query_vector)
YIELD node AS chunk, score
MATCH (e:Entity)-[:HAS_CHUNK]->(chunk)
WHERE e.document_id IN $doc_ids
RETURN e, chunk, score ORDER BY score DESC

// ── Visualizzazione KG ──

// Grafo completo di un documento (per frontend)
MATCH (e:Entity)-[r]->(other:Entity)
WHERE e.document_id = $doc_id
RETURN e AS source, type(r) AS rel_type, properties(r) AS rel_props, other AS target

// Mappa concettuale di un capitolo
MATCH (e:Entity)-[r]->(other:Entity)
WHERE e.document_id = $doc_id AND e.chapter_id = $chapter_id
RETURN e, type(r) AS rel_type, other

// Entità hub (più connesse)
MATCH (e:Entity)-[r]-(connected)
WHERE e.document_id IN $doc_ids
RETURN e, count(r) AS connections ORDER BY connections DESC LIMIT 20

// ── Assessment Generator ──

// Distrattori per quiz: entità che contrastano con il concetto target
MATCH (target:Entity)-[:CONTRASTS_WITH]-(distractor:Entity)
WHERE target.id = $entity_id
RETURN distractor

// Entità simili (stessa is_a) per domande a scelta multipla
MATCH (target:Entity)-[:IS_A]->(parent)<-[:IS_A]-(sibling)
WHERE target.id = $entity_id AND sibling.id <> target.id
RETURN sibling
```

---

## 7. Docker Compose

```yaml
services:
  frontend:
    image: ghcr.io/REPO/vopa-frontend:latest
    ports: ["3000:80"]
    restart: unless-stopped

  backend:
    image: ghcr.io/REPO/vopa-backend:latest
    command: uvicorn backend.main:app --host 0.0.0.0 --port 8001
    ports: ["8001:8001"]
    env_file: .env
    depends_on: [postgres, falkordb, redis, minio]
    restart: unless-stopped

  worker:
    image: ghcr.io/REPO/vopa-backend:latest
    command: arq backend.worker.WorkerSettings
    env_file: .env
    depends_on: [postgres, falkordb, redis, minio]
    restart: unless-stopped

  postgres:
    image: postgres:16-alpine       # no pgvector, i vector sono in FalkorDB
    environment:
      POSTGRES_DB: vopa
      POSTGRES_USER: vopa
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    volumes: [pgdata:/var/lib/postgresql/data]
    ports: ["5432:5432"]
    restart: unless-stopped

  falkordb:
    image: falkordb/falkordb:latest
    ports: ["6380:6379"]             # porta diversa da Redis per evitare conflitti
    volumes: [falkordata:/data]
    restart: unless-stopped

  redis:
    image: redis:7-alpine            # ARQ job queue + Pub/Sub SSE (no più sessioni, gestite da Zitadel)
    ports: ["6379:6379"]
    restart: unless-stopped

  zitadel:
    image: ghcr.io/zitadel/zitadel:latest
    command: start-from-init --masterkey "${ZITADEL_MASTERKEY}" --tlsMode disabled
    environment:
      ZITADEL_DATABASE_POSTGRES_HOST: postgres
      ZITADEL_DATABASE_POSTGRES_PORT: 5432
      ZITADEL_DATABASE_POSTGRES_DATABASE: zitadel
      ZITADEL_DATABASE_POSTGRES_USER_USERNAME: zitadel
      ZITADEL_DATABASE_POSTGRES_USER_PASSWORD: ${ZITADEL_DB_PASSWORD}
      ZITADEL_EXTERNALDOMAIN: auth.vopa.io
      ZITADEL_EXTERNALPORT: 443
      ZITADEL_EXTERNALSECURE: "true"
    ports: ["8080:8080"]
    depends_on: [postgres]
    restart: unless-stopped

  minio:
    image: minio/minio
    command: server /data --console-address ":9001"
    environment:
      MINIO_ROOT_USER: ${MINIO_ROOT_USER}
      MINIO_ROOT_PASSWORD: ${MINIO_ROOT_PASSWORD}
    volumes: [miniodata:/data]
    ports: ["9000:9000", "9001:9001"]
    restart: unless-stopped

  caddy:
    image: caddy:2-alpine
    ports: ["80:80", "443:443"]
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile
      - caddy_data:/data
    restart: unless-stopped

volumes:
  pgdata:
  falkordata:
  miniodata:
  caddy_data:
```

**Note:**
- FalkorDB è basato su Redis ma gira come container separato (porta 6380). Redis base (6379) resta per ARQ e Pub/Sub.
- Zitadel usa lo stesso PostgreSQL (database `zitadel` separato da `vopa`). Servono 2 database nello stesso container postgres.
- Caddy fa reverse proxy: `app.vopa.io` → frontend/backend, `auth.vopa.io` → Zitadel.

---

## 8. Workflow Completo Utente

Tre fasi separate nel tempo. L'utente aspetta solo durante l'upload (fase 1).
Il KG resta pronto e riutilizzabile per generare infiniti materiali.

```
═══════════════════════════════════════════════════════════
  FASE 1: UPLOAD-TIME (asincrono, in background)
  Succede UNA VOLTA per documento. L'utente può fare altro.
═══════════════════════════════════════════════════════════

1. LOGIN (Zitadel)
   → redirect a Zitadel hosted login page
   → email/password, SSO aziendale (SAML/OIDC), LDAP, passkey
   → token OIDC → backend crea/aggiorna user in PostgreSQL al primo login
   → refresh_token in cookie httpOnly → nuove tab già autenticate

2. UPLOAD DOCUMENTI
   → carica PDF/DOCX → file va su MinIO
   → ARQ worker parte automaticamente in background:
     a) v15.2.2 Step 0: classificazione documento
     b) v15.2.2 Step 1: estrazione entità (multi-modello × multi-strategia)
     c) v15.2.2 Step 2: merge + filter + judge + cap
     d) v15.2.2 Step 3-5: relazioni gerarchiche + judge
     e) Pipeline visione: estrae immagini, genera descrizioni
     f) Salva KG in FalkorDB (entità, relazioni, chunks con embedding, immagini)
     g) Aggiorna documents in PostgreSQL (status, entity_count, falkordb_graph_id)
   → frontend mostra progresso real-time via SSE (Redis Pub/Sub)
   → documento diventa "ready" → KG costruito e immutabile
   → tempo: da 2-3 min (doc breve) a 15-20 min (libro 1000 pagine)

═══════════════════════════════════════════════════════════
  FASE 2: CONFIGURAZIONE (conversazione con l'AI)
  L'utente chatta con l'AI che fa da instructional designer.
  L'AI fa domande, propone, l'utente raffina e approva.
═══════════════════════════════════════════════════════════

3. CREA PROGETTO + SELEZIONA DOCUMENTI
   → raggruppa 1 o più documenti (tutti con KG "ready")
   → il progetto è una vista logica, nessun pre-calcolo

4. CHAT DI CONFIGURAZIONE (session_type: configuration)
   → utente: "Voglio creare un corso"
   → AI fa domande strutturate (2-3 alla volta):
     a) Obiettivi formativi: "Cosa devono saper fare dopo il corso?"
     b) Target audience: "A chi è rivolto? Neoassunti, esperti, dirigenti?"
     c) Durata: "Quanto deve durare in totale?"
     d) Topic focus: "I tuoi documenti coprono X, Y, Z. Su quali concentrarsi?"
     e) Tono: AI suggerisce basandosi su audience ("Per neoassunti consiglio...")
     f) Struttura: AI propone lista moduli basata su KG e risposte
   → L'utente può modificare, aggiungere, togliere moduli
   → Quando soddisfatto, approva → config JSON salvata

5. KG QUALITY GATE (automatico)
   → Sistema verifica copertura KG rispetto alla config
   → Score ≥ 0.85: procede
   → Score 0.60-0.84: avvisa utente, può procedere o aggiungere documenti
   → Score < 0.60: blocca, serve più materiale sorgente

6. STRUCTURE BUILDER (deterministico, <1s)
   → Genera struttura dettagliata da config + KG:
     prerequisite → ordine moduli
     part_of → raggruppamento contenuti
     Bloom progression + Cognitive Load limits
     Gagné template per ogni modulo
   → ★ CHECKPOINT UMANO: utente vede struttura e approva

═══════════════════════════════════════════════════════════
  FASE 3: GENERAZIONE + EDITING + EXPORT
  Generazione automatica, editing manuale, export deterministico.
═══════════════════════════════════════════════════════════

7. GENERAZIONE CONTENUTO
   → Per corso: SEQUENZIALE (ogni modulo riceve summary dei precedenti)
     ~30s per modulo × N moduli, con SSE progress per ogni step
   → Per altri tipi: parallelo (ogni pezzo è indipendente)
   → Content Generator (LLM) → content_md
   → Assessment Generator (LLM) → assessment JSON
   → Quality Validator (Haiku 4.5, opzionale) → rigenera se sotto soglia
   → Tempo: ~6-10 min per un corso di 12 moduli

8. EDITING (Course Studio)
   → Utente modifica in editor WYSIWYG (content_md)
   → Modifica quiz via form UI (assessment JSON)
   → Riordina moduli con drag & drop
   → Aggiunge immagini manualmente (dal KG, upload, o genera con AI)
   → Può rigenerare singoli moduli con istruzioni specifiche
   → Può riaprire la chat per modifiche alla config e rigenerare

9. EXPORT (deterministico, nessun LLM)
   → Sceglie formato: SCORM, PDF, PPTX, DOCX, HTML, SVG
   → Assembler applica layout preset (editoriale premium)
   → Download diretto o link condivisibile

10. RIUSO
    → Stesso KG, nuovo materiale → torna al punto 4
    → Non deve ricaricare nulla, il grafo è sempre lì
    → Può generare corso, quiz, slide, flashcard dallo stesso progetto
```

---

## 9. Sicurezza — Enterprise-Grade Self-Hosted

Ogni layer ha la sua protezione. VOPA deve poter essere deployato on-prem da un'azienda con requisiti di sicurezza stringenti.

### 9.1 Rete e Perimetro

```
Internet
    │
    ▼
┌─────────────────────────────────────────┐
│  CrowdSec (IDS/IPS + WAF)              │
│  ├── Blocco IP malevoli (crowd intel)   │
│  ├── Rate limiting globale              │
│  ├── Virtual patching (CVE)             │
│  ├── Bot detection                      │
│  └── Regole ModSecurity compatibili     │
│                                         │
│  Caddy (reverse proxy + TLS)            │
│  ├── HTTPS automatico (Let's Encrypt)   │
│  ├── TLS 1.3 only                       │
│  ├── HSTS header                        │
│  ├── app.vopa.io → frontend/backend     │
│  └── auth.vopa.io → Zitadel            │
└─────────────┬───────────────────────────┘
              │ (rete interna Docker, non esposta)
              ▼
    ┌─────────────────────┐
    │  frontend / backend  │
    │  worker / postgres   │
    │  falkordb / redis    │
    │  minio / zitadel     │
    └─────────────────────┘
```

**CrowdSec:** WAF open source, gira come container Docker accanto a Caddy. Analizza i log in real-time, blocca IP malevoli basandosi su crowd intelligence (64.000+ server contribuenti). Gratuito, enterprise-grade.

**Solo Caddy è esposto** su porta 80/443. Tutti gli altri container comunicano sulla rete Docker interna, non raggiungibili dall'esterno.

### 9.2 Middleware FastAPI — Stack di Sicurezza

Ogni request HTTP passa attraverso questi layer, in ordine:

```python
# main.py — Middleware stack (ordine: ultimo aggiunto = primo eseguito)

app = FastAPI()

# 1. CORS — controlla origini permesse
app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://app.vopa.io"],  # solo il nostro frontend
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
    allow_credentials=True,
)

# 2. Security Headers
@app.middleware("http")
async def security_headers(request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-XSS-Protection"] = "1; mode=block"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = "default-src 'self'"
    return response

# 3. Request Size Limit — blocca upload giganti
@app.middleware("http")
async def limit_request_size(request, call_next):
    MAX_SIZE = 100 * 1024 * 1024  # 100 MB
    if request.headers.get("content-length"):
        if int(request.headers["content-length"]) > MAX_SIZE:
            return JSONResponse(status_code=413, content={"detail": "Request too large"})
    return await call_next(request)

# 4. Rate Limiting (Redis-backed, per user + per IP)
# Usa slowapi o fastapi-limiter con Redis
# - Globale: 100 req/min per IP
# - Auth endpoints: 10 req/min per IP (anti brute-force)
# - Upload: 5 req/min per user
# - Chat/Generate: 20 req/min per user

# 5. OIDC Token Verification — verifica token Zitadel
# Dependency injection su ogni route protetta
async def get_current_user(authorization: str = Header()) -> User:
    token = authorization.replace("Bearer ", "")
    # Verifica firma con JWKS endpoint Zitadel
    # Verifica expiry, audience, issuer
    # Estrai user_id + org_id dal token
    # Crea/aggiorna user in PostgreSQL se primo login
    # Return User con org_id per multi-tenant filtering
    ...

# 6. Multi-Tenant Isolation — ogni query filtrata
# Tutte le query DB hanno WHERE user_id = current_user.id
# Tutte le query FalkorDB hanno WHERE document_id IN (user's documents)
# Impossibile accedere a dati di un altro utente/organizzazione
```

### 9.3 Validazione Input

```
Ogni endpoint:
├── Pydantic v2 per validazione schema (type checking, constraints)
├── Sanitizzazione filename upload (no path traversal)
├── Content-Type enforcement (solo PDF/DOCX/MD/HTML accettati)
├── File magic bytes check (non fidarsi dell'estensione)
├── SQL injection: impossibile con SQLAlchemy ORM (parametrizzato)
├── Cypher injection: query FalkorDB parametrizzate ($param, mai string concat)
├── XSS: output sempre escaped, CSP header
└── SSRF: nessun endpoint accetta URL esterni da processare
```

### 9.4 Encryption

```
In transito:
├── TLS 1.3 su tutte le connessioni esterne (Caddy)
├── Rete Docker interna (non esposta, ma mTLS possibile per paranoia)
└── Connessione a OpenRouter API: HTTPS

A riposo:
├── PostgreSQL: LUKS/dm-crypt a livello disco sulla VPS
├── FalkorDB: stessa VPS, stesso disco cifrato
├── MinIO: server-side encryption (SSE-S3) per ogni oggetto
├── Backup: cifrati con age/GPG prima dell'upload
└── Zitadel: password hashing con bcrypt (gestito da Zitadel)
```

### 9.5 Secrets Management

```
Sviluppo locale:
├── .env file (in .gitignore, MAI committato)
└── Docker Compose secrets per valori sensibili

Produzione (VPS):
├── Docker secrets (montati come file in /run/secrets/)
├── Niente env vars per secrets (visibili in docker inspect)
├── Secrets:
│   ├── POSTGRES_PASSWORD
│   ├── ZITADEL_MASTERKEY
│   ├── ZITADEL_DB_PASSWORD
│   ├── MINIO_ROOT_PASSWORD
│   ├── OPENROUTER_API_KEY
│   └── FALKORDB_PASSWORD (se abilitato)
└── Rotazione: script periodico per ruotare API keys

Futuro (enterprise on-prem):
└── HashiCorp Vault per secrets management centralizzato
```

### 9.6 Container Hardening

```yaml
# Ogni container in docker-compose.yml:
services:
  backend:
    security_opt:
      - no-new-privileges:true       # blocca privilege escalation
    read_only: true                   # filesystem read-only
    tmpfs:
      - /tmp                          # solo /tmp scrivibile
    deploy:
      resources:
        limits:
          memory: 1G                  # limiti memoria
          cpus: "2.0"                 # limiti CPU
    user: "1000:1000"                 # non-root
    cap_drop:
      - ALL                           # rimuovi tutte le capabilities Linux
```

### 9.7 Audit Log

```
Ogni azione tracciata:
├── Auth: gestito da Zitadel (event-sourced, ogni azione è un evento)
├── API: middleware che logga ogni request
│   ├── timestamp, user_id, org_id, method, path, status_code, duration_ms
│   ├── IP address (da X-Forwarded-For via Caddy)
│   └── NO body logging (contiene dati sensibili)
├── Documenti: chi ha caricato/cancellato cosa, quando
├── Generazione: chi ha generato cosa, con quale config, quando
├── Export: chi ha esportato cosa, in che formato, quando
└── Storage: structured JSON logs → stdout → Docker logging driver

Log aggregation:
├── Fase 1: Docker logging driver → file JSON su disco
├── Fase 2: Loki + Grafana (quando servono dashboard)
└── Enterprise: Elasticsearch/OpenSearch se il cliente lo richiede
```

### 9.8 Backup e Disaster Recovery

```
Automatizzato via cron sulla VPS:

PostgreSQL:
├── pg_dump giornaliero (full) + WAL archiving (point-in-time recovery)
├── Cifrato con age prima dell'upload
├── Upload su storage esterno (S3/Backblaze B2)
└── Retention: 30 giorni giornalieri, 12 mesi mensili

FalkorDB:
├── RDB snapshot periodico (è Redis-based)
├── Backup del volume Docker
└── Stesso storage esterno cifrato

MinIO:
├── mc mirror periodico verso storage esterno
├── O replicazione MinIO site-to-site per enterprise
└── Versioning abilitato sui bucket

Test di recovery:
├── Script automatico mensile che ripristina un backup su ambiente di test
└── Verifica integrità dati dopo ripristino
```

### 9.9 GDPR e Privacy

```
Requisiti per clienti EU (obbligatorio):
├── Data residency: VPS in EU (OVH, Hetzner, Scaleway)
├── Right to deletion: DELETE /api/v1/users/me cancella tutto
│   ├── User record in PostgreSQL
│   ├── Tutti i documenti su MinIO
│   ├── Tutti i KG in FalkorDB
│   ├── Tutti i materiali generati
│   └── Audit log: anonimizzato (user_id → "deleted_user")
├── Data export: GET /api/v1/users/me/export → ZIP con tutti i dati
├── Consenso: gestito via Zitadel (terms of service flow)
├── DPA (Data Processing Agreement): template pronto per clienti enterprise
└── Nessun dato inviato a terzi tranne OpenRouter (per LLM)
    └── OpenRouter: data processing addendum disponibile
```

### 9.10 Riepilogo Stack Sicurezza

```
Layer              Componente              Protezione
─────────────────────────────────────────────────────────────────
Perimetro          CrowdSec               WAF, IDS/IPS, bot detection, crowd IP intel
TLS                Caddy                   HTTPS auto, TLS 1.3, HSTS
Auth               Zitadel                OIDC, SAML, LDAP, MFA, SCIM, audit
API                FastAPI middleware      CORS, headers, rate limit, size limit
Validazione        Pydantic v2            Schema validation, type safety
Multi-tenant       Query filtering        user_id / org_id isolation
Encryption rest    LUKS + MinIO SSE       Disco cifrato, oggetti cifrati
Encryption transit TLS 1.3               Tutto in HTTPS
Secrets            Docker secrets          File-based, no env vars in prod
Containers         Hardening              Non-root, read-only, caps dropped
Logging            Structured JSON        Audit trail completo
Backup             pg_dump + age + S3     Cifrato, off-site, testato
Privacy            GDPR compliance        Deletion, export, residency EU
```

---

## 10. Decisioni Tecniche Congelate (33 decisioni)

> Le sezioni precedenti (Workflow = §8, Sicurezza = §9) sono state aggiornate.

1. **Chat model:** Claude Sonnet 4.6 (`anthropic/claude-sonnet-4.6`) via OpenRouter
2. **Image generation:** Banana Nano 2 Pro (supporta testo nelle immagini)
3. **Extraction pipeline:** v15.2.2 KB-first (no-YAML) come default
4. **Auth:** Zitadel self-hosted (OIDC + SAML + LDAP + SCIM, multi-tenant nativo, zero codice auth custom)
5. **Storage:** PostgreSQL per dati relazionali, FalkorDB per KG + vector search, MinIO per file
6. **Job queue:** ARQ + Redis
7. **Progress:** Redis Pub/Sub → SSE
8. **Deploy:** Docker Compose + GitHub Actions → SSH deploy su VPS (porta SSH non standard) + Caddy
9. **Multi-tenant:** ogni query filtrata per user_id
10. **LMS-first:** VOPA è un'integrazione per LMS, non un LMS. Output in formati standard.
11. **Tutto modificabile:** ogni materiale generato è editabile dall'utente prima dell'export
12. **Graph-first generation:** la struttura del materiale viene dal grafo (deterministico), il LLM scrive solo il contenuto modulo per modulo
13. **Mai one-shot:** generazione sempre modulare e parallelizzabile, mai mandare tutto il KG in una chiamata
14. **No merge layer pre-computato:** query diretta sui KG dei documenti del progetto, il LLM deduplica in contesto
15. **Context window:** Claude Sonnet 4.6 ha 1M token — filtrare è un'ottimizzazione di costo, non una necessità
16. **FalkorDB per KG:** graph DB basato su Redis, sub-10ms latency, vector search nativo, Cypher query, multi-tenant
17. **Sicurezza enterprise:** CrowdSec WAF + Caddy TLS 1.3 + Zitadel auth + FastAPI middleware (CORS, rate limit, headers, size limit) + container hardening + Docker secrets + GDPR compliance
18. **Scienza L&D nel sistema:** la ricerca sulla formazione diventa configurazione eseguibile (pedagogical_rules.yaml, tone_profiles.yaml, quality_rubric.yaml, prompt templates per tipo materiale). Non è un riferimento — è codice.
19. **Pipeline per tipo materiale:** ogni materiale ha la sua pipeline specifica (§3.4). Struttura dal grafo (deterministico), contenuto dal LLM (per pezzo), quality check opzionale.
20. **Gagné's 9 Events come template:** ogni modulo di corso segue la struttura di Gagné (hook → obiettivi → recall → contenuto → guida → esercizio → feedback → quiz → transfer)
21. **Prompt assemblati, non fissi:** il prompt al LLM è costruito da template (base_writer + material_type + tone_profile + few_shot + context), non è una stringa hardcoded
22. **Corso sequenziale, non parallelo:** i moduli di un corso vengono generati uno dopo l'altro. Ogni modulo riceve il summary dei precedenti per garantire continuità narrativa (callbacks, riferimenti, progressione). Solo il corso è sequenziale — gli altri tipi sono parallelizzabili.
23. **Configurazione via chat:** l'utente configura il materiale chattando con l'AI, che propone e raffina. Output: JSON config (salvato in `materials.config`). L'utente non è un agente autonomo — è il pilota.
24. **KG Quality Gate:** prima di generare, il sistema verifica la copertura del KG (coverage score). Gap troppo grandi → RAG fallback, re-extract, o upload di altri documenti.
25. **Immagini manuali:** il sistema suggerisce dove servono immagini (placeholder nel MD), ma l'utente le sceglie e inserisce manualmente nel Course Studio.
26. **Export deterministico:** l'Assembler è puro codice (template rendering), nessun LLM coinvolto. Layout preset curati (stile editoriale premium).
27. **Layout preset:** design editoriale con font serif per contenuto, sans per UI, margini generosi, ombre diffuse, palette per tipo materiale. Riferimento: Peak Premium design system.
28. **Pipeline resiliente:** ogni modulo completato viene salvato subito in DB. Se la generazione fallisce a metà, i moduli completati restano. Retry automatico con exponential backoff (5s, 15s, 45s). Ripresa manuale con `/resume`.
29. **Versioning moduli:** ogni salvataggio crea una versione. Le versioni AI non vengono mai eliminate. Max 50 versioni per modulo. L'utente può ripristinare qualsiasi versione, inclusa l'originale AI.
30. **Quotas per organizzazione:** tabella `org_quotas` con limiti su documenti, storage, generazioni/mese, token/mese, utenti. Per ora tutti NULL (illimitato). Middleware controlla prima di ogni operazione costosa.
31. **Ricerca full-text:** PostgreSQL tsvector con lingua **dinamica** (estratta dal documento dalla pipeline v15.2.2). Supporto: english, italian, spanish, french, german, simple (fallback). Endpoint `/search` con risultati raggruppati per tipo.
32. **Desktop-only:** nessun supporto mobile. L'applicazione è enterprise, usata solo da desktop.
33. **Accessibilità (keyboard + screen reader):** navigazione completa da tastiera, supporto screen reader con ARIA labels. No focus su contrasti colore per v1.

---

## 11. Prossimi Step (ordine di implementazione)

### Fase 0 — Infrastruttura (COMPLETATA)
1. [x] Definire materiali didattici nel dettaglio (struttura output per ogni tipo) — §3.2
2. [x] Formato storage MD + JSON — §3.2
3. [x] Knowledge Base Pedagogica (5 file di ricerca, config YAML, prompt templates) — §3.3
4. [x] Pipeline di generazione completa (KG Quality Gate, chat config, sequenziale, resilienza, versioning) — §3.4
5. [x] Frontend Design System Peak Premium + 5 pagine — §4.1
6. [x] API Routing completo (60+ endpoint) — §5
7. [x] DB Schema (PostgreSQL 15 tabelle + FalkorDB + indici search) — §6
8. [x] Sicurezza enterprise (9 sotto-sezioni) — §9
9. [x] VPS setup: Ubuntu 24.04, Docker 29.2.1, UFW, fail2ban, CrowdSec, utente dedicato, porta SSH non standard
10. [x] GitHub repo `leowom/vopa` + Actions auto-deploy workflow
11. [x] 33 decisioni tecniche congelate — §10

### Fase 1 — Fondamenta (Docker + DB + Auth)
12. [ ] Docker Compose v2 (postgres, falkordb, redis, minio, zitadel, caddy) — sostituisce il vecchio PCVM compose
13. [ ] PostgreSQL schema + Alembic migrations (tutte le 15 tabelle da §6.1)
14. [ ] FalkorDB schema + helper Python per CRUD grafi
15. [ ] Zitadel setup (organizzazione, progetto OIDC, redirect URIs, session config)
16. [ ] OIDC middleware FastAPI (verifica token, crea user al primo login, persistenza sessione)
17. [ ] MinIO integration (upload documenti, presigned URLs per immagini)
18. [ ] Pulizia backend → nuova struttura /api/v1/ (da PCVM a VOPA)

### Fase 2 — Pipeline Ingest
19. [ ] ARQ worker con pipeline v15.2.2 → output in FalkorDB
20. [ ] Pipeline visione per estrazione immagini
21. [ ] KG Quality Gate (coverage check + gap detection con Haiku 4.5)
22. [ ] SSE progress per pipeline ingest (Redis Pub/Sub)

### Fase 3 — Chat + Configurazione
23. [ ] Chat backend (streaming SSE, contesto KG, session_type general/configuration)
24. [ ] Chat di configurazione — AI instructional designer (domande strutturate → JSON config)
25. [ ] Config state machine (collecting → ready → approved → generating)

### Fase 4 — Generazione Materiale
26. [ ] Structure Builder (graph traversal FalkorDB → scheletro deterministico)
27. [ ] Content Generator (LLM per modulo, SEQUENZIALE per corso, con module_summary chain)
28. [ ] Assessment Generator (quiz JSON per modulo)
29. [ ] Quality Validator (Haiku 4.5, rubric check, conditional regen)
30. [ ] Pipeline resilience (salvataggio progressivo, retry, resume)
31. [ ] SSE progress per generazione (per modulo)

### Fase 5 — Frontend
32. [ ] Design system Peak Premium (Tailwind theme, componenti base, font)
33. [ ] Dashboard page (/, progetti recenti, documenti recenti)
34. [ ] Libreria Documenti (/documents, drag & drop upload, file picker filtrato, preview)
35. [ ] Progetto (/project/:id, split layout chat + canvas, selezione documenti)
36. [ ] Chat panel (streaming, configurazione interattiva, proposte struttura)
37. [ ] Course Studio (/project/:id/material/:mid, editor WYSIWYG Peak Premium, versioning)
38. [ ] I Miei Materiali (/materials, lista filtri)
39. [ ] Ricerca globale (Cmd+K, full-text tsvector)
40. [ ] Accessibilità (keyboard nav, ARIA labels, screen reader)

### Fase 6 — Export + Produzione
41. [ ] Assembler export (SCORM 1.2/2004, PDF, PPTX, DOCX, HTML5)
42. [ ] Module versioning (cronologia, ripristino, protezione versioni AI)
43. [ ] Quotas middleware (org_quotas check, per ora tutti illimitato)
44. [ ] Security middleware (CORS, headers, rate limit, request size)
45. [ ] Caddy + CrowdSec integration in Docker Compose
46. [ ] Container hardening (non-root, read-only, caps drop, resource limits)
47. [ ] Docker secrets setup per produzione
48. [ ] Backup automatizzato (pg_dump + FalkorDB snapshot + MinIO mirror)
49. [ ] GDPR endpoints (data export, account deletion)
50. [ ] Deploy produzione su VPS
