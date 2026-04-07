# VOPA v15.2 — Architettura Completa del Knowledge Graph Pipeline

> Documento di riferimento per l'evoluzione del sistema di estrazione e costruzione del knowledge graph.
> Copre: analisi del sistema attuale (v15.1), architettura target (v15.2), catalogo problemi, decisioni architetturali, specifiche tecniche.

---

## Indice

1. [Sistema Attuale: v15.1 "Judge"](#1-sistema-attuale-v151-judge)
2. [Architettura Target: v15.2](#2-architettura-target-v152)
3. [Catalogo Problemi](#3-catalogo-problemi)
4. [Decisioni Architetturali](#4-decisioni-architetturali)
5. [Specifiche Tecniche](#5-specifiche-tecniche)
6. [Pipeline di Generazione Corso](#6-pipeline-di-generazione-corso)
7. [Metriche di Qualita e Testing](#7-metriche-di-qualita-e-testing)
8. [Roadmap di Implementazione](#8-roadmap-di-implementazione)

---

## 1. Sistema Attuale: v15.1 "Judge"

### 1.1 Overview

Il sistema v15.1 e uno script sperimentale (`scripts/experiments/vopa15/extract.py`, 1432 righe) che implementa un pipeline di estrazione entita multi-modello con filtraggio LLM. Testato su 8 articoli Wikipedia (391K chars, 8 domini diversi) con risultato di 3693 entita e 0.35% di rumore reale.

Il pipeline v15.1 NON fa parte del codice v14 in produzione (`src/vopa/v14/`). E un prototipo sperimentale che dovra essere integrato nel sistema principale.

### 1.2 Modelli Utilizzati

| Alias | Modello OpenRouter | Context Window | Uso |
|-------|-------------------|----------------|-----|
| `qwen` | `qwen/qwen3-30b-a3b-instruct-2507` | ~32K tokens | Estrazione entita |
| `gemini-flash` | `google/gemini-2.5-flash` | 1M tokens | Estrazione entita + Classificazione |
| `deepseek` | `deepseek/deepseek-chat-v3-0324` | 128K tokens | Estrazione entita + Judge + Relazioni |

Tutti i modelli sono chiamati tramite OpenRouter (`OPENROUTER_API_KEY`). Non ci sono rate limit su OpenRouter, quindi si usa massimo parallelismo con `ThreadPoolExecutor`.

### 1.3 Step 0 — Classificazione Documento

**Input**: primi 8000 caratteri del documento.
**Modello**: Gemini Flash.
**Output**: JSON con `document_type`, `domain`, `sub_domain`, `level`, `language`, `key_topics`, `summary`.

Tipi documento supportati: `textbook`, `sop`, `regulation`, `training_material`, `reference`, `article`, `report`, `other`.
Livelli: `elementary`, `middle_school`, `high_school`, `university`, `professional`, `expert`.

La classificazione viene passata come contesto al relation extractor per migliorare la qualita delle relazioni estratte.

### 1.4 Step 1 — Estrazione Entita (Multi-Modello x Multi-Strategia)

#### 1.4.1 Strategie di Chunking

Il testo viene diviso in sezioni usando 4-5 strategie diverse:

| Strategia | Descrizione | Quando |
|-----------|-------------|--------|
| `per-section` | Split su heading markdown (## e ###), fallback a paragrafi di ~3000 chars | Sempre |
| `group-2` | Raggruppa 2 sezioni consecutive | Sempre |
| `group-3` | Raggruppa 3 sezioni consecutive | Sempre |
| `group-5` | Raggruppa 5 sezioni consecutive | Sempre |
| `whole-text` | Testo intero come singolo chunk | Solo se testo < 10K chars |

La selezione automatica dipende dalla lunghezza del testo:
- < 10K chars: tutte e 5 le strategie
- 10-25K chars: 4 strategie (senza whole-text)
- > 25K chars: 4 strategie (senza whole-text)

#### 1.4.2 Combinazioni di Run

Per ogni documento si eseguono `N_modelli x N_strategie` run in parallelo. Con 3 modelli e 4 strategie = 12 run. Con testi corti (< 10K) e 5 strategie = 15 run.

Ogni run estrae entita dalla stessa sorgente con chunking e modello diversi. La diversita di prospettive e il vantaggio principale: ogni combinazione "vede" il testo da angolazioni diverse.

#### 1.4.3 Tipi di Entita

8 tipi universali (funzionano su qualsiasi dominio):

| Tipo | Descrizione | Esempi |
|------|-------------|--------|
| `concept` | Concetto teorico, principio, fenomeno, teoria | Fotosintesi, Legge di Newton |
| `procedure` | Processo, workflow, metodo, algoritmo | Sanificazione, Analisi dei rischi |
| `term` | Termine tecnico, definizione, acronimo, formula | ATP, pH, HACCP |
| `role` | Ruolo professionale, figura storica, persona | RSPP, Darwin |
| `tool` | Strumento, software, attrezzatura | Microscopio, Excel |
| `policy` | Normativa, regolamento, standard, legge | D.Lgs. 81/2008, Reg. CE 852/2004 |
| `metric` | Indicatore, KPI, misura, formula quantitativa | BMI, resa energetica |
| `reference` | Documento, opera, pubblicazione citata | Origine delle Specie |

Mapping per retrocompatibilita con tipi vecchi: `person` -> `role`, `institution` -> `role`, `event` -> `concept`, `movement` -> `concept`, `genre` -> `concept`, `work` -> `reference`, `place` -> `concept`.

#### 1.4.4 Prompt di Estrazione (SYSTEM_PROMPT)

Il prompt (righe 277-334 di extract.py) e strutturato in 4 sezioni:

1. **Vincoli di contesto**: solo evidenza testuale, nessuna inferenza, output compatto.
2. **Regole di COMPLETEZZA**: estrai OGNI istanza per categoria. Enfasi su massima copertura — "meglio qualcuna in piu che perderne una importante". Massimo 40 entita per sezione.
3. **Regole di QUALITA**: definizione breve basata sul contesto, alias (max 3), confidence score, entita distinte.
4. **Regole di ESCLUSIONE**: NO titoli di sezione, NO date/secoli, NO parole generiche (processo, sistema, documento). Eccezione: parole tecniche specifiche del dominio (osmosi, firewall) vanno estratte anche se brevi.

Output: array JSON con `canonical_name`, `entity_type`, `definition`, `aliases`, `confidence`.

#### 1.4.5 Parallelizzazione

- `ThreadPoolExecutor(max_workers=6)` per i run di estrazione (modello x strategia)
- `ThreadPoolExecutor(max_workers=10)` per le sezioni dentro ogni run
- Nessun throttling, nessun delay — massimo parallelismo su OpenRouter

### 1.5 Step 2 — Entity Resolution (Vote Merge + Filtering)

Il cuore della deduplicazione. Prende N run (tipicamente 12-15) e produce una lista unificata di entita.

#### 1.5.1 Fase 1 — Exact Name Grouping

Per ogni run, ogni entita viene raggruppata per nome normalizzato (lowercase + strip). Si traccia in quale `run_index` appare ogni nome. Un'entita che appare nella stessa run due volte conta come un solo voto.

#### 1.5.2 Fase 2a — Substring Merge

Per nomi dove uno e sottostringa dell'altro (es. "HACCP" contenuto in "Sistema HACCP"):

- Il nome corto deve avere >= 4 caratteri
- Il match deve essere su word boundary (prima/dopo non alfanumerico)
- Rapporto lunghezza minimo: 65% per nomi multi-parola, 40% per singola parola
- Si sceglie il "best target" con il rapporto piu alto

Quando si fa merge, i `run_indices` vengono uniti — il nome piu lungo eredita i voti del piu corto.

#### 1.5.3 Fase 2b — Token Overlap Merge

Per varianti non-sottostringa (es. "principi HACCP" + "sette principi del sistema HACCP"):

- Entrambi i nomi devono avere >= 2 token significativi (>= 3 chars)
- Overlap di token >= 80%
- Rapporto lunghezza >= 65%
- I token vengono filtrati per lunghezza (>= 3 chars) per ignorare articoli/preposizioni

#### 1.5.4 Fase 3 — Vote Threshold + Model Consensus

Un'entita passa se soddisfa UNO dei due criteri:

1. **Vote threshold**: appare in >= `min_votes` run (default: 3 su 12-15)
2. **Model consensus**: appare in run di >= 2 modelli diversi (anche se i voti totali sono < min_votes)

Il model consensus e il meccanismo di sicurezza: se sia Qwen che DeepSeek estraggono un'entita, anche se Gemini la ignora e i voti totali sono solo 2, l'entita passa. Questo previene che entita legittime ma "di nicchia" vengano perse.

#### 1.5.5 Consolidation (Post-Merge)

Dopo il vote merge, un secondo passaggio di consolidamento (funzione `consolidate_entities`) fa merge di substring su nomi canonici:

- Usa normalizzazione Unicode (NFKD, strip accenti) + morphological stemming
- Rapporto minimo 70% per tipi non-persona
- Le persone (role type) vengono sempre fuse su name containment (Dante -> Dante Alighieri)
- Protezione per entita ben stabilite: se entrambe hanno vote_count >= 4 e il rapporto lunghezza < 75%, non fondere

#### 1.5.6 Post-Processing Filters

Dopo il consolidamento, 6 filtri sequenziali:

1. **filter_example_entities**: rimuove entita con definizione che inizia con "esempio" o contiene "esempio tipico/di"
2. **filter_verbose_names**: rimuove nomi con > 10 parole (esclusi reference, role, procedure, policy)
3. **filter_metadata**: regex su pattern di metadata — ISBN, Creative Commons, URL, email, social media, numeri telefonici, riferimenti a figure/tabelle/capitoli, anni nudi, formati file, percorsi menu UI (3+ livelli con >)
4. **llm_judge**: LLM Judge semantico (vedi sotto)
5. **cap_entities**: tetto massimo basato su lunghezza testo
6. **structural_extraction**: supplemento con entita da struttura del documento (liste con trattino, bullet point corti)

### 1.6 LLM Judge

**Modello**: DeepSeek.
**Batch size**: 40 entita per chiamata.
**Parallelismo**: `ThreadPoolExecutor(max_workers=4)`.

Il Judge riceve nome + tipo di ogni entita e risponde "keep" o "drop" basandosi su una singola regola:

> "L'entita e un concetto, termine, persona, strumento, procedura o normativa che uno studente dovrebbe imparare dal documento? Se si -> keep. Se e metadata, rumore, struttura del documento, piattaforma esterna, o frase generica -> drop."

**Esempi di DROP**: nomi di piattaforme web (Wikipedia, YouTube), titoli di sezione, frasi generiche, metadati (ISBN, date di pubblicazione), nomi di editori.

**Esempi di KEEP**: termini tecnici del dominio, persone storiche soggetto del testo, normative trattate come argomento, strumenti specifici del dominio.

### 1.7 Capping

Formula basata sulla lunghezza del testo:

| Lunghezza testo | Max entita |
|-----------------|------------|
| < 10K chars | max(80, text_length / 80) |
| 10-25K chars | max(150, text_length / 100) |
| > 25K chars | max(350, text_length / 100) |

Le entita vengono ordinate per vote_count (desc) poi confidence (desc), e si tengono le top N.

### 1.8 Structural Extraction (Supplemento)

Dopo il capping, si estraggono entita dalla struttura del documento:

- **Liste con trattino**: "A - B - C - D" con >= 3 elementi, ogni elemento 1-35 chars e inizia con maiuscola
- **Bullet point**: pattern `- testo` con 2-4 parole, <= 30 chars, inizia con maiuscola, non termina con punteggiatura

Queste entita hanno confidence bassa (0.4) e tipo "term". Vengono aggiunte solo se non gia presenti nella lista LLM-estratta.

### 1.9 Relation Extraction v1 (Entity-Only)

Il sistema v15.1 include una prima versione dell'estrazione relazioni, ma e entity-only — non manda il testo sorgente.

**Modello**: DeepSeek.
**Batch size**: 30 entita con overlap di 5.
**Parallelismo**: `ThreadPoolExecutor(max_workers=4)`.

#### 1.9.1 Input al LLM

Per ogni batch, il LLM riceve:
- System prompt con contesto del documento (dalla classificazione Step 0)
- Lista di entita: `nome (tipo): definizione[:80]`

Il LLM NON riceve il testo sorgente. Deve inferire le relazioni dalle definizioni e dalla sua conoscenza parametrica.

#### 1.9.2 Tipi di Relazione

| Tipo | Descrizione | Esempio |
|------|-------------|---------|
| `is_a` | Tassonomia/sottotipo | "neuroni sensoriali" is_a "Neuroni" |
| `part_of` | Componente/fase | "mesencefalo" part_of "encefalo" |
| `prerequisite` | Dipendenza di apprendimento (hard/soft) | "cellula" prerequisite "fotosintesi" |
| `causes` | Causalita | "fotosintesi" causes "produzione di ossigeno" |
| `uses` | Utilizzo/richiesta | "ciclo di Calvin" uses "ATP" |
| `contrasts_with` | Opposizione/alternativa | "fotosintesi" contrasts_with "respirazione" |
| `related_to` | Correlazione generica (ultima risorsa) | - |

Nota: `is_a` e stato aggiunto in v15.1. Il sistema v14 (`enums.py`) ha `example_of` ma non `is_a`.

#### 1.9.3 Validazione e Dedup

Ogni relazione viene validata:
- `source_name` e `target_name` devono esistere nella lista di entita (match case-insensitive)
- `relation_type` deve essere uno dei 7 tipi validi
- Deduplicazione per tupla (source_name.lower(), target_name.lower(), relation_type)

#### 1.9.4 Risultati su Fotosintesi

129 entita -> 66 relazioni:
- 19 is_a, 16 part_of, 14 uses, 7 causes, 7 contrasts_with, 3 related_to
- Qualita alta, quasi tutte corrette
- Zero relazioni prerequisite (il modello entity-only non le individua bene senza testo)

### 1.10 Limiti del Sistema v15.1

1. **Relazioni entity-only**: senza il testo sorgente, il LLM deve inferire relazioni dalla conoscenza parametrica. Funziona per fotosintesi (dominio noto) ma fallisce per documenti aziendali proprietari.
2. **Nessun Synonym Resolver**: vote_merge cattura varianti di stringa ma non sinonimi semantici ("Fissazione del carbonio" != "Organicazione della CO2").
3. **Chunk piccoli per relazioni**: il vecchio pipeline v14 usa chunk da 4000 chars, assurdo con context window di 32K-1M tokens.
4. **Co-occorrenza cieca**: il pipeline v14 crea relazioni RELATED_TO O(n^2) per ogni coppia di entita nello stesso chunk. Crea "hairball" inutili.
5. **Nessuna validazione delle relazioni**: non c'e un Judge per le relazioni.
6. **Nessun Global Sweep**: le relazioni cross-capitolo non vengono catturate.
7. **Nessun DAG check**: i prerequisiti possono avere cicli.

---

## 2. Architettura Target: v15.2

### 2.1 Pipeline Completo

```
Step 0:   Classification (Gemini Flash)                    [DONE in v15.1]
Step 1:   Entity Extraction (3 LLM x 4-5 strategies)      [DONE in v15.1]
Step 2:   Entity Resolution (vote merge + Judge)           [DONE in v15.1]
Step 2.5: Synonym Resolver (LLM semantic clustering)       [NEW]
Step 2.7: Definition Enrichment (fix definizioni scadenti) [NEW]
Step 3:   Local Relation Extraction (chunk grandi + testo) [REWRITE]
Step 4.A: Global Sweep — Spina Dorsale (prerequisiti Hub)  [NEW]
Step 4.B: Global Sweep — Integrazione Orfani               [NEW]
Step 4.C: Target Audience Profiling (prerequisiti esterni)  [NEW]
Step 5:   Relation Judge + DAG Checker                     [NEW]
Step 6.A: Community Detection -> Capitoli                  [NEW]
Step 6.B: Topological Sort -> Ordine Capitoli              [NEW]
Step 6.C: Ordine Interno ai Capitoli                       [NEW]
Step 6.D: Blueprint JSON Output                            [NEW]
```

### 2.2 Step 2.5 — Synonym Resolver

**Obiettivo**: fondere entita semanticamente identiche che hanno nomi completamente diversi.

**Problema**: il vote_merge cattura varianti di stringa (token overlap, substring) ma non sinonimi semantici. "Fissazione del carbonio" e "Organicazione della CO2" sono lo stesso concetto ma non vengono fusi.

**Approccio**: Semantic Clustering in batch. Si manda l'intera lista di entita (nomi + definizioni) a un LLM veloce e si chiede di raggruppare i sinonimi.

**Input**: lista completa di entita con nome e definizione.

**Regola d'oro del prompt**: "Unisci due entita SOLO se la probabilita che siano lo stesso identico concetto e del 100%. Se hai il minimo dubbio (es. Pianta C3 e Pianta C4), LASCIALE SEPARATE."

**Eccezione**: acronimi con la loro espansione vengono sempre fusi (es. DPI = Dispositivi di Protezione Individuale).

**Output per ogni gruppo**:
- `canonical_name`: il nome piu chiaro e completo
- `aliases`: lista degli altri nomi
- `merged_definition`: definizione unificata

**Decisione critica**: un false merge e peggio di un false split. Il false merge distrugge informazione permanentemente. Il false split crea un nodo in piu nel grafo ma non rompe nulla. Quindi il prompt deve essere paranoicamente conservativo.

### 2.3 Step 2.7 — Definition Enrichment

**Obiettivo**: migliorare le definizioni scadenti senza toccare il prompt di Step 1 (validato a 0.35% noise).

**Trigger**: una definizione viene riscritta solo se:
- E piu corta di 30 caratteri
- Contiene il nome stesso dell'entita (circolarita: "ATP: molecola di ATP")
- Inizia con parole vuote ("E una cosa che...")

**Input**: nome entita + definizione scadente + chunk di testo dove l'entita appare.
**Output**: definizione riscritta, ancorata al testo originale.

**Principio**: non toccare cio che funziona. Step 1 produce buone entita. Step 2.7 corregge solo le definizioni che impedirebbero al Global Sweep (Step 4) di ragionare correttamente.

### 2.4 Step 3 — Local Relation Extraction (Rewrite Completo)

#### 2.4.1 Differenze rispetto a v15.1

| Aspetto | v15.1 | v15.2 |
|---------|-------|-------|
| Input al LLM | Solo entita (nome + tipo + definizione) | Testo grande + entita presenti in quel testo |
| Dimensione chunk | N/A (entity-only) | 10-25K chars (dinamico, basato su provenance) |
| text_evidence | Non richiesta | Obbligatoria |
| IS_A/PART_OF | Prompt generico | Test di sostituzione + test di rimozione |
| PREREQUISITE | Prompt generico | Test di Indipendenza Pedagogica |
| Co-occorrenza | Cieca, O(n^2) | Eliminata completamente |

#### 2.4.2 Entity-Chunk Alignment via Provenance

Le entita vengono mappate ai chunk grandi tramite provenance (indici di posizione nel testo), NON tramite string matching.

Nello Step 1, ogni entita viene estratta da chunk con posizioni note (es. caratteri 2000-4000). Quando si costruiscono i chunk grandi per Step 3 (es. caratteri 0-25000), si calcola matematicamente: "quali chunk piccoli sono contenuti in questo chunk grande?" e si prende l'unione delle entita estratte da quei chunk piccoli.

**Scope Filter**: le entita che appaiono SOLO in strategie poco granulari (group-5, whole-text) e mai in strategie granulari (per-section, group-2) vengono classificate come GLOBAL. Saltano Step 3 e vanno direttamente a Step 4.

#### 2.4.3 Sotto-Batching con Sliding Window

Un chunk da 25K chars puo contenere 40-50 entita. Mandarne troppe al LLM causa cognitive overload (trova 5 relazioni ovvie e ignora le altre 45).

**Soluzione**: sotto-batch di 15 entita per chiamata, con overlap del 30%.

Le entita vengono ordinate per posizione di apparizione nel testo (dalla provenance). I batch "scivolano" su questa lista:
- Batch 1: entita 1-15
- Batch 2: entita 10-25 (le 10-15 sono overlap)
- Batch 3: entita 20-35

Questo garantisce che entita vicine nel testo finiscano nello stesso prompt, massimizzando le relazioni trovabili.

#### 2.4.4 Testo Dinamico

Invece di mandare l'intero chunk da 25K per ogni sotto-batch, si manda solo il testo che copre le posizioni delle entita nel batch. Se il Batch 1 contiene entita tra il carattere 0 e il 10000, si manda solo quei 10000 caratteri.

Questo riduce il consumo di token e aggira la dipendenza dal prompt caching di OpenRouter (che cachea output, non input).

#### 2.4.5 Prompt per IS_A vs PART_OF

Il prompt include test espliciti:

**IS_A — Test di Sostituzione**: "X is_a Y" significa che X e un sottotipo di Y. Se dici "X fa Z", anche "Y fa Z" deve avere senso.
- CORRETTO: "Pianta C4" IS_A "Pianta" (se una Pianta C4 fa fotosintesi, anche una Pianta fa fotosintesi)
- ERRATO: "Luce" IS_A "Fotone" (il fotone e la particella, non il macro-concetto)

**PART_OF — Test di Rimozione**: "X part_of Y" significa che se rimuovi X, Y e fisicamente, logicamente o temporalmente incompleto.
- CORRETTO: "Reazioni luminose" PART_OF "Fotosintesi" (senza reazioni luminose, la fotosintesi e incompleta)
- ERRATO: "Ruota" IS_A "Macchina" (la ruota e PART_OF, non un tipo di macchina)

#### 2.4.6 Prompt per PREREQUISITE

**Test di Indipendenza Pedagogica**: "Per decidere la direzione di un PREREQUISITE, usa questo test: Posso spiegare A in modo comprensibile a uno studente che non ha mai sentito nominare B? Se SI -> B NON e prerequisito di A. Se NO (per spiegare A devo usare il vocabolario di B) -> B e PREREQUISITE_OF A."

Esempio: Posso spiegare cos'e un Detergente senza parlare del Risciacquo? Si. Posso spiegare il Risciacquo senza menzionare che serve un Detergente? No. Quindi: Detergente -> PREREQUISITE_OF -> Risciacquo.

#### 2.4.7 text_evidence Obbligatoria

Ogni relazione locale DEVE includere una citazione dal testo che la giustifica. Se il LLM non riesce a trovare una frase che supporta la relazione, non la restituisce. Questo e il meccanismo anti-allucinazione piu potente dello Step 3.

### 2.5 Step 4 — Global Sweep

Lo Step 4 e diviso in tre sotto-fasi.

#### 2.5.1 Step 4.A — Spina Dorsale (Prerequisiti tra Hub)

**Input**: top 20% delle entita per degree centrality (Hub) + entita classificate GLOBAL dal Scope Filter.
**Obiettivo**: tracciare i PREREQUISITE macroscopici tra i concetti fondamentali.
**Prompt**: "Basandoti sulle definizioni, traccia i PREREQUISITE macroscopici tra questi concetti fondamentali. Quale macro-argomento va spiegato prima degli altri?"

Output: archi PREREQUISITE tra Hub. Questi formano la "spina dorsale" del corso — l'indice dei capitoli.

#### 2.5.2 Step 4.B — Integrazione Orfani

**Input**: entita con grado 0 o 1 dopo Step 3 (orfani) + Hub + loro definizioni.
**Obiettivo**: connettere le entita isolate al grafo.

**Ordine di priorita rigoroso**:
1. Prima cercare relazioni orfano <-> orfano (CONTRASTS_WITH, RELATED_TO, PART_OF)
2. Solo se un orfano non ha relazioni con altri orfani, cercare un collegamento con gli Hub

Questo previene la "gravita degli Hub" — la tendenza del LLM a collegare tutto ai nodi centrali, creando un grafo a stella invece che una rete.

**Vincolo per documenti aziendali**: ragionare ESCLUSIVAMENTE sulle definizioni fornite, non usare conoscenze esterne. Per documenti proprietari (SOP, manuali interni), il LLM non ha conoscenza parametrica utile.

**text_evidence**: NON richiesta nello Step 4. Le relazioni qui sono inferite logicamente, non ancorate al testo. Passeranno comunque dal Relation Judge.

#### 2.5.3 Step 4.C — Target Audience Profiling (Prerequisiti Esterni)

**Input**: lista degli Hub.
**Obiettivo**: identificare concetti fondamentali NON presenti nel grafo che lo studente deve conoscere prima di iniziare il corso.

**Prompt**: "Quali concetti base, NON presenti in questa lista, uno studente deve assolutamente conoscere prima di aprire questo corso?"

**Output**: va in una sezione del Blueprint chiamata "Prerequisiti Esterni Richiesti", NON nel grafo. Il corso iniziera dicendo: "Prima di iniziare, assicurati di sapere cos'e una cellula e l'energia metabolica."

**Principio**: non inquinare il grafo con entita non estratte dal testo. Il grafo resta fedele al documento sorgente. I prerequisiti fantasma vivono fuori dal grafo, nel metadata del corso.

### 2.6 Step 5 — Relation Judge + DAG Checker

#### 2.6.1 Relation Judge (LLM)

**Modello**: Gemini Flash (veloce, economico).
**Batch size**: 50 relazioni per chiamata.

Il Judge controlla:
- **Inversioni di dipendenza**: Termodinamica PREREQUISITE_OF Energia? Errato, e il contrario.
- **Errori tassonomici**: Fotosintesi IS_A Reazione Luminosa? Errato, semmai PART_OF.
- **Tautologie**: ATP RELATED_TO ATP.
- **Direzione PART_OF**: Cloroplasto PART_OF Fotosintesi? Errato (la fotosintesi avviene NEL cloroplasto, il cloroplasto non e una PARTE della fotosintesi).
- **PREREQUISITE senza logica**: due concetti indipendenti collegati come prerequisito.

**Output**: lista filtrata (solo relazioni valide).

#### 2.6.2 DAG Checker (Python, no LLM)

Usa NetworkX per verificare che il sottografo dei PREREQUISITE sia un DAG (Directed Acyclic Graph):

1. Estrarre tutti gli archi PREREQUISITE
2. Costruire un DiGraph con NetworkX
3. Cercare cicli con `nx.find_cycle()`
4. Se trova un ciclo (es. A->B->C->A), chiama il LLM con le definizioni e chiede: "Hai creato un paradosso di apprendimento tra A, B e C. Chi deve venire prima logicamente?"
5. Il LLM rimuove l'arco che rompe il ciclo

### 2.7 Step 6 — Graph Engine (Grafo -> Corso)

#### 2.7.1 Step 6.A — Community Detection -> Capitoli

**Obiettivo**: raggruppare le entita in cluster tematici che diventano capitoli del corso.

**Grafo Proiettato (Pedagogical Cohesion Graph)**: non si usa il grafo completo. Si crea una proiezione con pesi diversi per tipo di arco:

| Tipo Relazione | Peso nel Clustering | Rationale |
|----------------|---------------------|-----------|
| PART_OF | +1.0 | Forte attrazione — le parti stanno col tutto |
| IS_A | +1.0 | Forte attrazione — tassonomia = stesso argomento |
| USES | +1.0 | Attrazione — chi usa cosa sta insieme |
| CAUSES | +0.8 | Attrazione moderata — causa-effetto |
| CONTRASTS_WITH | +1.5 (condizionale) | Se condividono un vicino: +1.5 (insegnare in antitesi). Se no: 0.0 |
| PREREQUISITE | 0.0 (escluso) | Indica ordine temporale, non vicinanza tematica |
| RELATED_TO | +0.3 | Debole attrazione |

**Determinismo**: Louvain e non-deterministico. Per la v1 si usa Louvain con `random_state=42` fisso. Se il determinismo non e sufficiente, alternative:
- Spectral Clustering con seed fisso (deterministico, K configurabile)
- Agglomerative Hierarchical Clustering (deterministico ma richiede matrice di similarita)

**Numero di capitoli**: parametro `target_chapters` configurabile (default: 5-8). Si sale/scende nel dendrogramma gerarchico di Louvain fino a raggiungere il target.

**Fallback LLM**: se l'algoritmo produce troppi micro-cluster (es. 15), si passa il JSON compatto a Gemini Flash: "Raggruppa questi 15 micro-argomenti in 5 Macro-Capitoli logici."

#### 2.7.2 Step 6.B — Topological Sort -> Ordine Capitoli

Prende i cluster e fa topological sort sugli archi PREREQUISITE tra cluster.

**Come si calcola il prerequisito tra cluster**: se almeno un'entita nel Cluster A ha un arco PREREQUISITE verso un'entita nel Cluster B, allora Cluster A e prerequisito di Cluster B.

**Tiebreaker a due stadi** (per cluster senza relazione di prerequisito tra loro):
1. **Primario — Out-degree nel DAG dei prerequisiti**: il cluster che sblocca piu capitoli futuri viene prima (getta piu fondamenta)
2. **Secondario — Ordine di apparizione**: indice del primo chunk del cluster nel documento originale (rispetta il flusso narrativo dell'autore)

Niente chiamate LLM per il tiebreaking — la topologia e sufficiente.

#### 2.7.3 Step 6.C — Ordine Interno ai Capitoli

Dentro ogni cluster, le entita vengono ordinate:
1. Per prerequisiti interni (topological sort locale)
2. Per degree centrality (Hub prima, dettagli dopo)
3. Per ordine di apparizione nel testo (tiebreaker)

#### 2.7.4 Step 6.D — Blueprint JSON Output

Il grafo viene convertito in un JSON strutturato che mappa direttamente sul blueprint del generation pipeline:

```json
{
  "course_title": "...",
  "target_audience_prerequisites": ["cellula", "energia metabolica"],
  "chapters": [
    {
      "chapter_number": 1,
      "entities_to_teach": ["Entita A", "Entita B", "Entita C"],
      "referenced_entities": [],
      "prerequisites_from": []
    },
    {
      "chapter_number": 2,
      "entities_to_teach": ["Entita D", "Entita E"],
      "referenced_entities": [
        {"name": "Entita A", "home_chapter": 1, "distance": 1}
      ],
      "prerequisites_from": [1]
    }
  ]
}
```

**Home Chapter vs Referenced Entity**: ogni entita ha una sola "home" (il cluster dove la community detection l'ha messa). Nei capitoli successivi, appare come Referenced Entity. Il content generator sa che puo menzionarla ma non deve spiegarla di nuovo.

**Distanza tra capitoli**: la distanza influenza il livello di recap. Cap 2 che referenzia Cap 1: "l'ATP, vista nel capitolo precedente". Cap 8 che referenzia Cap 1: refresher di 1-2 frasi.

---

## 3. Catalogo Problemi

### P1 — Entity-Chunk Alignment

**Descrizione**: le entita sono estratte con 4 strategie di chunking diverse. Per Step 3 servono chunk NUOVI da 20-30K chars. Come sapere quali entita "vivono" in quale chunk grande?

**Perche non si puo fare string matching**: il testo potrebbe dire "questa molecola" riferendosi all'ATP. Il nome canonico potrebbe essere "Dispositivi di Protezione Individuale" ma nel testo c'e solo "DPI". Varianti morfologiche.

**Soluzione**: Provenance tracking per indici di posizione (vedere Step 3, sezione 2.4.2). Entita solo da strategie poco granulari -> classificate GLOBAL -> saltano Step 3.

### P2 — Synonym Resolver: Merge Irreversibili

**Descrizione**: un false merge e peggio di un false split. Se fondi "Pianta C3" con "Pianta C4" perche il LLM pensa siano sinonimi, hai perso informazione per sempre.

**Soluzione**: prompt paranoicamente conservativo ("100% certezza"), eccezione solo per acronimi. Nessun Judge separato per i sinonimi — il prompt conservativo e sufficiente.

### P3 — Relation Explosion nei Chunk Grandi

**Descrizione**: un chunk da 25K chars puo contenere 40-50 entita. Le coppie possibili sono ~1000. Il LLM va in cognitive overload.

**Soluzione**: sotto-batching di 15 entita con sliding window e overlap 30%, ordinate per posizione nel testo (vedere Step 3, sezione 2.4.3).

### P4 — Prerequisite Directionality

**Descrizione**: "Per capire A devi prima sapere B" — in molti casi e ambiguo. ATP e Ciclo di Calvin: chi viene prima? Il LLM potrebbe assegnare direzioni arbitrarie.

**Soluzione**: Test di Indipendenza Pedagogica nel prompt (vedere sezione 2.4.6). DAG Checker (Step 5) cattura cicli ma non inversioni senza ciclo.

**Rischio residuo**: se la direzione e sbagliata senza creare un ciclo, il DAG Checker non lo cattura. Il Relation Judge (LLM) e l'unica difesa.

### P5 — Qualita delle Definizioni

**Descrizione**: tutto il pipeline (soprattutto Step 4 per documenti corporate) dipende dalle definizioni. Se sono circolari, vaghe, o copiate dal contesto sbagliato, il Global Sweep fallisce.

**Soluzione**: Step 2.7 — Definition Enrichment chirurgico (vedere sezione 2.3). Non toccare Step 1.

### P6 — Multi-Documento e Polisemia

**Descrizione**: "Validazione" nel documento HACCP = verifica del piano HACCP. "Validazione" nel documento Qualita = verifica degli standard ISO. Sono concetti correlati ma distinti.

**Soluzione**: il Synonym Resolver fonde solo se le definizioni sono identiche E il contesto operativo e lo stesso. Per omonimi cross-dominio: nodi separati (Validazione_HACCP, Validazione_Qualita) + arco RELATED_TO con tag `cross_domain_homonym`.

**Vantaggio RAG**: il sistema puo fare disambiguazione: "Ti riferisci alla Validazione nel contesto della Sicurezza Alimentare (HACCP) o degli Standard ISO (Qualita)?"

### P7 — Louvain Non-Deterministico

**Descrizione**: Louvain e non-deterministico. Lo stesso documento genera strutture di corso diverse su run successive. Inaccettabile per un prodotto.

**Soluzione v1**: Louvain con `random_state=42`. Se non sufficiente: Spectral Clustering con seed fisso, o Agglomerative Hierarchical Clustering.

### P8 — Peso Semantico degli Archi nel Clustering

**Descrizione**: CONTRASTS_WITH, PREREQUISITE, IS_A hanno semantiche diverse per il clustering. Trattarli uguali produce cluster senza senso.

**Soluzione**: Grafo Proiettato con pesi differenziati (vedere Step 6.A, sezione 2.7.1). PREREQUISITE escluso, CONTRASTS_WITH condizionale (+1.5 se condividono vicino, 0.0 altrimenti).

**Rischio residuo sul peso di CONTRASTS_WITH**: "Teoria Geocentrica" CONTRASTS_WITH "Teoria Eliocentrica" — dovrebbero stare insieme o in capitoli separati? Dipende dal contesto. La regola del "vicino condiviso" mitiga ma non risolve al 100%.

### P9 — Topological Sort: Ordine Parziale

**Descrizione**: topological sort da un ordine parziale, non totale. Se Cap A e Cap B non hanno prerequisiti reciproci, quale viene prima?

**Soluzione**: tiebreaker a due stadi — out-degree nel DAG dei prerequisiti (chi sblocca di piu viene prima), poi ordine di apparizione nel documento (vedere sezione 2.7.2).

### P10 — Concetto Fantasma (Prerequisiti Impliciti)

**Descrizione**: un textbook universitario non definisce mai "cellula" o "energia" — li da per scontati. Il grafo non ha nodi per questi concetti ma sono prerequisiti fondamentali.

**Soluzione**: Step 4.C — Target Audience Profiling (vedere sezione 2.5.3). I prerequisiti fantasma non entrano nel grafo, vanno in una sezione separata del Blueprint.

**Rischio**: il LLM potrebbe allucinare prerequisiti assurdi ("Prima di studiare fotosintesi, conosci la meccanica quantistica" — vero a livello profondo, assurdo per un corso di scuola superiore). Il livello dalla classificazione (Step 0) deve vincolare il LLM.

### P11 — Bridge Entity

**Descrizione**: alcune entita connettono due comunita altrimenti separate. "ATP" e il ponte tra "Biochimica cellulare" e "Fotosintesi". La community detection lo mette in un solo cluster, e l'altro cluster perde un concetto critico.

**Soluzione**: Home Chapter + Referenced Entity (vedere sezione 2.7.4). L'ATP viene definita nel Cap 1 (home) e referenziata nel Cap 2+ con livello di recap proporzionale alla distanza.

### P12 — Prompt Coherence (9+ Prompt da Mantenere)

**Descrizione**: se modifichiamo la definizione di IS_A nello Step 3 ma dimentichiamo di aggiornarla nello Step 5 (Judge), il Judge butta via relazioni corrette.

**Soluzione**: file centralizzato `ontology_definitions.yaml` con le definizioni dei tipi di relazione, i test (sostituzione, rimozione, indipendenza), e gli esempi. Ogni prompt importa le definizioni da li tramite templating (Jinja2 o sostituzione stringa). Una sola fonte di verita.

### P13 — Error Propagation (Pipeline Feedforward)

**Descrizione**: ogni step dipende dal precedente. Un'entita estratta male propaga attraverso sinonimi, relazioni, clustering, e finisce nel corso. Non c'e feedback loop.

**Esempio**: Step 1 estrae "Fotosintesi clorofilliana" e "Fotosintesi" come entita separate. Il Synonym Resolver paranoico non le fonde. Risultato: due Hub, due capitoli sullo stesso argomento.

**Soluzione**: sanity check post-Step 6. Un LLM veloce revisiona l'indice generato e segnala anomalie ("Capitolo 3 e Capitolo 5 sembrano coprire lo stesso argomento"). Se trovato, ricicla nel Synonym Resolver con una hint esplicita.

### P14 — Thin Document (< 25 entita)

**Descrizione**: per un documento di 2 pagine con 15 entita e 8 relazioni, il pipeline pesante (community detection, topological sort, global sweep) e overkill.

**Soluzione**: threshold detector dopo Step 2. Se entita < 25, bypass Steps 3-6 e generazione diretta di un corso sequenziale semplice (ordine di apparizione nel testo).

### P15 — User Override (il Designer Vuole Cambiare l'Ordine)

**Descrizione**: il course designer dice "Voglio Cap 3 prima di Cap 2". Se lo permettiamo, violiamo potenzialmente i prerequisiti.

**Soluzione**: override permesso MA con warning esplicito: "Attenzione: spostando il Cap 3 prima del Cap 2, gli studenti vedranno il concetto X senza aver prima studiato Y (prerequisito hard)." Il designer decide consapevolmente. Richiede visualizzazione del grafo dei prerequisiti nel frontend.

### P16 — Narrative Flow

**Descrizione**: il grafo cattura concetti e relazioni ma perde la narrativa dell'autore — analogie, storie, transizioni. Il corso rischia di essere un elenco enciclopedico.

**Soluzione**: tre meccanismi:
1. Salvare i "transitional passages" dal testo originale e iniettarli tra i capitoli
2. Dare al content generator lo stile del documento (formale, divulgativo, tecnico) rilevato dallo Step 0
3. Campo `narrative_context` per entita: la frase del testo originale che introduce quel concetto in modo piu efficace

### P17 — Versioning del Pipeline

**Descrizione**: quando miglioriamo i prompt o aggiungiamo uno step, tutti i corsi precedenti diventano "obsoleti".

**Soluzione**: versione del pipeline salvata nei metadati del corso. Possibilita di rigenerare con la stessa versione (pin dei prompt). Diff tra versioni.

### P18 — OpenRouter Prompt Caching

**Descrizione**: OpenRouter fa output caching (risposte identiche per prompt simili), non input caching. Mandare lo stesso testo da 25K chars 4 volte costa il quadruplo.

**Soluzione**: testo dinamico (vedere sezione 2.4.4). Ogni sotto-batch riceve solo il testo necessario. Se in futuro si usano API dirette (Gemini, DeepSeek), il prompt caching di input diventa disponibile e i costi crollano.

### P19 — Course Length Control (La Fisarmonica)

**Descrizione**: lo stesso documento deve generare un "corso rapido 30 minuti" o un "corso approfondito 8 ore".

**Soluzione**: Graph Coarsening tramite IS_A e PART_OF. Per il corso corto, si collassano le foglie dell'albero PART_OF nei loro genitori. L'entita foglia (es. "RuBisCO") non diventa un capitolo a se ma la sua definizione viene iniettata come frase breve dentro "Fase Oscura". I macro-prerequisiti restano intatti.

Tre categorie di entita nel blueprint:
- **Entities to Teach**: spiegazione completa (corso lungo include tutto)
- **Referenced Entities**: menzione con recap (ponti tra capitoli)
- **Entities to Mention Briefly**: una frase, non spiegazione (foglie collassate nel corso corto)

### P20 — Confidence Score Non Calibrati

**Descrizione**: un 0.85 da DeepSeek significa qualcosa di diverso da un 0.85 da Qwen. Dopo vote_merge, la confidence e max(all), che non riflette certezza reale.

**Soluzione v1**: usare il vote_count come proxy di confidenza (quanti run indipendenti hanno trovato l'entita), non il confidence score del singolo modello. Per v2: calibrazione statistica dei punteggi per modello.

### P21 — Relation Type Coverage

**Descrizione**: abbiamo 7 tipi + IS_A. Mancano tipi potenzialmente utili?

**Analisi**:
- `EXAMPLE_OF` esiste gia nel v14 ma non in v15.1 — va reintrodotto. Cruciale per content generation (esempi concreti).
- `IS_A` aggiunto in v15.1 ma mancante dal v14 `RelationType` enum — va sincronizzato.
- `DEFINED_BY`, `APPLIED_IN`: troppo specifici, coperti da USES e RELATED_TO.

**Decisione**: 8 tipi finali: `is_a`, `part_of`, `prerequisite`, `causes`, `uses`, `example_of`, `contrasts_with`, `related_to`. Allineare v14 enum e v15.2 pipeline.

---

## 4. Decisioni Architetturali

### D1 — Tech Stack

| Componente | Tecnologia | Motivazione |
|------------|-----------|-------------|
| Grafo in-memoria | NetworkX `MultiDiGraph` | Supporta multigraph (relazioni multiple tra stessa coppia), topological sort, community detection, cycle detection, PageRank |
| Persistenza | PostgreSQL (esistente, con pgvector) | Tabelle `entities`, `relations`. Niente infrastruttura nuova |
| Formato scambio | JSON | Output Step 6 -> input Generation Pipeline |
| Graph database | **NO** (Neo4j, Memgraph) | Overkill per grafo build-time. Non servono query Cypher. Il grafo viene costruito, usato per generare il corso, e poi serializzato |

### D2 — MultiGraph

Si ammettono N relazioni di **tipo diverso** tra la stessa coppia di entita. ATP puo avere contemporaneamente USES (dal testo, Step 3) e PREREQUISITE (pedagogico, Step 4) verso il Ciclo di Calvin.

NON si ammettono relazioni duplicate dello stesso tipo tra la stessa coppia. Il Relation Judge (Step 5) le deduplica tenendo quella con confidence piu alta.

### D3 — Incremental Ingestion

**V1 (produzione iniziale)**: Burn & Rebuild completo. Le aziende aggiornano SOPs ogni 3-6 mesi. Il costo di rigenerare e accettabile.

**V2 (ottimizzazione)**: Burn & Rebuild a livello di documento. Ogni entita/relazione ha `source_docs: [doc_a, doc_b]`. Quando arriva SOP v2.0: rimuovere `doc_v1` dalla lista `source_docs`, eliminare nodi con `source_docs: []`, estrarre da v2.0, ri-eseguire Steps 2.5-5 solo sul delta.

### D4 — Co-occorrenza

**Decisione**: eliminare completamente la co-occorrenza cieca. Un grafo sparso con relazioni di alta qualita e superiore a un hairball denso. Le entita orfane vengono gestite da Step 4.

### D5 — Prerequisite Violation Rate come Hard Gate

Dopo Step 6, se un'entita viene usata nel Cap N ma la sua "home" e nel Cap M > N, il sistema lancia un'eccezione. O il grafo ha un arco invertito (chiama il Judge), o il clustering ha fallito. Non va in produzione un corso con violation > 0.

### D6 — Ruolo del LLM nella Generazione del Blueprint

Il grafo **sostituisce** la logica strutturale del blueprint. L'LLM mantiene solo il ruolo **editoriale**: scrivere titoli accattivanti per i capitoli, redigere Learning Outcomes basati sulle entita, scrivere intro. L'ordine dei capitoli dal topological sort e non negoziabile per il LLM.

### D7 — Assessment Guidato dal Grafo

Il generatore di assessment riceve non solo le entita del capitolo corrente, ma anche i loro "Direct Prerequisites" dai capitoli precedenti. Genera due tipi di domande:

- **Domande di Competenza**: "Cos'e il Ciclo di Calvin?" (testa l'entita corrente)
- **Domande Diagnostiche**: "Perche l'ATP e fondamentale nel Ciclo di Calvin?" (testa l'arco di prerequisito)

Se lo studente sbaglia la prima: deve ripassare il capitolo corrente. Se sbaglia la seconda: il sistema dice "Il tuo problema non e il Ciclo di Calvin, hai una lacuna sull'ATP. Torniamo al Capitolo 1."

---

## 5. Specifiche Tecniche

### 5.1 Data Model — Entity (post-Step 2.7)

```
Entity:
  id: str (UUID)
  canonical_name: str
  entity_type: str (concept|procedure|term|role|tool|policy|metric|reference)
  definition: str (arricchita da Step 2.7 se necessario)
  aliases: list[str] (max 7)
  confidence: float (0.0-1.0)
  vote_count: int (quanti run indipendenti l'hanno trovata)
  source_docs: list[str] (doc_id di ogni documento sorgente)
  provenance: list[ProvenanceEntry]
  scope: str (LOCAL | GLOBAL) — calcolato dal Scope Filter
  enriched: bool — True se la definizione e stata riscritta da Step 2.7
```

```
ProvenanceEntry:
  doc_id: str
  strategy: str (per-section|group-2|group-3|group-5|whole-text)
  chunk_start: int (indice carattere inizio nel testo)
  chunk_end: int (indice carattere fine nel testo)
  model: str (qwen|gemini-flash|deepseek)
```

### 5.2 Data Model — Relation (post-Step 5)

```
Relation:
  id: str (UUID)
  source_entity_id: str
  target_entity_id: str
  relation_type: str (is_a|part_of|prerequisite|causes|uses|example_of|contrasts_with|related_to)
  confidence: float (0.0-1.0)
  evidence_text: str (obbligatoria per Step 3, vuota per Step 4)
  prerequisite_strength: str|null (hard|soft, solo per prerequisite)
  source_step: str (step_3_local|step_4a_spine|step_4b_orphan)
  source_doc_id: str
  judge_validated: bool — True se passata dal Relation Judge
```

### 5.3 Data Model — CourseBlueprint (output Step 6)

```
CourseBlueprint:
  course_title: str
  pipeline_version: str
  classification: DocumentClassification
  target_audience_prerequisites: list[str] (da Step 4.C)
  chapters: list[Chapter]
  graph_stats: GraphStats

Chapter:
  chapter_number: int
  cluster_id: int
  title: str|null (generato dal LLM editoriale)
  entities_to_teach: list[EntityRef] (ordinate per prerequisito interno + degree)
  referenced_entities: list[ReferencedEntityRef]
  prerequisite_chapters: list[int] (numeri dei capitoli prerequisiti)

EntityRef:
  entity_id: str
  name: str
  type: str
  definition: str
  bloom_level_hint: str|null

ReferencedEntityRef:
  entity_id: str
  name: str
  home_chapter: int
  distance: int (capitoli di distanza)
  recap_level: str (mention|brief|detailed) — basato sulla distanza

GraphStats:
  total_entities: int
  total_relations: int
  relations_by_type: dict[str, int]
  orphan_count: int (prima di Step 4)
  orphan_count_after: int (dopo Step 4)
  prerequisite_violation_rate: float (deve essere 0.0)
  dag_cycles_found: int
  dag_cycles_resolved: int
```

### 5.4 Ontology Definitions (Source of Truth)

File centralizzato `ontology_definitions.yaml` importato da tutti i prompt:

```yaml
relation_types:
  is_a:
    name: "IS_A"
    description: "A e un tipo/sottotipo di B (tassonomia)"
    test: "Test di Sostituzione: se dici 'A fa Z', anche 'B fa Z' deve avere senso"
    examples:
      correct: "'Pianta C4' IS_A 'Pianta'"
      incorrect: "'Luce' IS_A 'Fotone'"

  part_of:
    name: "PART_OF"
    description: "A e una parte/componente/fase di B"
    test: "Test di Rimozione: se rimuovi A, B e fisicamente o logicamente incompleto"
    examples:
      correct: "'Reazioni luminose' PART_OF 'Fotosintesi'"
      incorrect: "'Ruota' IS_A 'Macchina' (dovrebbe essere PART_OF)"

  prerequisite:
    name: "PREREQUISITE"
    description: "Per capire B bisogna prima sapere A"
    test: "Test di Indipendenza: posso spiegare B a chi non conosce A? Se no, A e prerequisito"
    strengths:
      hard: "Senza conoscere A, B e incomprensibile"
      soft: "Conoscere A aiuta a capire B, ma B puo essere spiegato indipendentemente"
    examples:
      correct: "'Detergente' PREREQUISITE 'Risciacquo' (hard)"

  causes:
    name: "CAUSES"
    description: "A causa, determina, o porta a B"
    examples:
      correct: "'Fotosintesi' CAUSES 'Produzione di ossigeno'"

  uses:
    name: "USES"
    description: "A utilizza/richiede B come strumento o risorsa"
    examples:
      correct: "'Ciclo di Calvin' USES 'ATP'"

  example_of:
    name: "EXAMPLE_OF"
    description: "A e un esempio concreto/caso specifico di B"
    examples:
      correct: "'Ferrari' EXAMPLE_OF 'Macchina sportiva'"

  contrasts_with:
    name: "CONTRASTS_WITH"
    description: "A e B sono opposti, alternativi, o contrastanti"
    examples:
      correct: "'Fotosintesi' CONTRASTS_WITH 'Respirazione cellulare'"

  related_to:
    name: "RELATED_TO"
    description: "Correlazione generica (SOLO se nessun altro tipo e appropriato)"
    note: "Ultima risorsa. Preferire sempre un tipo piu specifico."
```

### 5.5 Metodi NetworkX Richiesti

```python
import networkx as nx
from community import community_louvain  # python-louvain

# Step 5: DAG Check
G_prereq = nx.DiGraph()
G_prereq.add_edges_from([(r.source, r.target) for r in relations if r.type == "prerequisite"])
try:
    cycle = nx.find_cycle(G_prereq)
    # Chiama LLM per risolvere il ciclo
except nx.NetworkXNoCycle:
    pass  # Nessun ciclo, tutto ok

# Step 6.A: Community Detection
G_cohesion = nx.Graph()  # Non-diretto per clustering
# Aggiungere archi con pesi dal Grafo Proiettato
partitions = community_louvain.best_partition(G_cohesion, random_state=42, resolution=1.0)
# Regolare `resolution` per ottenere target_chapters

# Step 6.B: Topological Sort
G_chapter_prereq = nx.DiGraph()
# Archi tra cluster (non tra entita)
chapter_order = list(nx.topological_sort(G_chapter_prereq))

# Step 6.C: Ordine interno
for cluster in clusters:
    G_local = nx.DiGraph()
    # Solo prerequisiti interni al cluster
    local_order = list(nx.topological_sort(G_local))

# Metriche
pagerank = nx.pagerank(G_full, weight="confidence")
degree_centrality = nx.degree_centrality(G_full)
```

---

## 6. Pipeline di Generazione Corso

### 6.1 Come il Grafo si Integra con il Generation Pipeline Esistente

Il generation pipeline v14 (`src/vopa/v14/generation/pipeline.py`) ha 6 fasi: Scope Resolution -> Module Clustering -> Blueprint -> Skeleton -> Assessment -> Package.

Con v15.2, le prime 3 fasi cambiano radicalmente:

| Fase | v14 (attuale) | v15.2 (target) |
|------|---------------|-----------------|
| Scope Resolution | LLM seleziona entita dal CKB | Il grafo include gia tutte le entita rilevanti. Skip. |
| Module Clustering | `ModuleClusterer` con community detection su CKB | Step 6.A del grafo engine (gia fatto). Skip. |
| Blueprint | LLM genera struttura moduli + obiettivi | Step 6.D produce Strict JSON. LLM solo editoriale (titoli, learning outcomes). |
| Skeleton | Invariato | Riceve entita ordinate dal grafo + referenced entities + prerequisiti |
| Assessment | Invariato | Riceve anche i PREREQUISITE per generare domande diagnostiche |
| Package | Invariato | Riceve target_audience_prerequisites da Step 4.C |

### 6.2 Flusso Dati End-to-End

```
Documento (PDF/DOCX/MD)
    |
    v
Step 0: Classification (Gemini Flash) -> DocumentClassification
    |
    v
Step 1: Entity Extraction (3 LLM x 4 strategies) -> list[RawEntity] x N_runs
    |
    v
Step 2: Vote Merge + Filters + LLM Judge -> list[Entity]
    |
    v
Step 2.5: Synonym Resolver -> list[Entity] (merged)
    |
    v
Step 2.7: Definition Enrichment -> list[Entity] (enriched)
    |
    v
Step 3: Local Relations (chunk grandi + testo) -> list[Relation]
    |
    v
Step 4.A: Global Spine (prerequisiti Hub) -> list[Relation]
Step 4.B: Orphan Integration -> list[Relation]
Step 4.C: Target Audience Profiling -> list[str] (prerequisiti esterni)
    |
    v
Step 5: Relation Judge + DAG Checker -> list[Relation] (validated)
    |
    v
Step 6.A: Community Detection -> clusters
Step 6.B: Topological Sort -> ordered clusters
Step 6.C: Internal ordering -> ordered entities per cluster
Step 6.D: Blueprint JSON -> CourseBlueprint
    |
    v
Generation Pipeline (Skeleton -> Assessment -> Package)
    |
    v
CoursePackage (JSON) -> Delivery Platform
```

---

## 7. Metriche di Qualita e Testing

### 7.1 Proxy Metrics Automatiche (Hard Gates)

| Metrica | Target | Descrizione |
|---------|--------|-------------|
| **Prerequisite Violation Rate** | 0% | Entita usate in un capitolo prima che il loro home chapter sia stato presentato. HARD GATE: se > 0, il corso non va in produzione. |
| **DAG Cycles** | 0 | Cicli nel sottografo dei prerequisiti. Devono essere tutti risolti da Step 5. |
| **Entity Coverage** | > 95% | Percentuale di entita del grafo che appaiono nel corso. |
| **Orphan Chapters** | 0 | Capitoli con una sola entita (errore di clustering). |
| **Relation Density** | 1.0-3.0 rel/entita | Sotto 1.0: grafo troppo sparso. Sopra 3.0: probabilmente rumore. |

### 7.2 Metriche Informative (Soft Metrics)

| Metrica | Range Ideale | Descrizione |
|---------|-------------|-------------|
| **Cross-Reference Density** | 0.5-2.0 per capitolo | Quante referenced entities per capitolo. Troppo = capitoli non autonomi. Troppo poco = disconnessione. |
| **Prerequisite Chain Length** | 1-5 | Catena massima di prerequisiti. Se > 5, il corso e troppo sequenziale. |
| **Hub Concentration** | < 30% | Percentuale di relazioni che coinvolgono i top 5 Hub. Se > 30%, il grafo e una stella. |
| **related_to Ratio** | < 15% | Percentuale di relazioni di tipo related_to. Se alta, il pipeline non sta trovando relazioni specifiche. |

### 7.3 Testing Strategy

**Unit tests per step**: ogni step ha test isolati con input/output noti.

**Integration test**: pipeline completo su documenti di riferimento:
- `fotosintesi` (textbook, biologia, high_school) — gia testato in v15.1
- `haccp` (sop, sicurezza alimentare, professional) — fixture italiana esistente
- `sicurezza` (regulation, sicurezza sul lavoro, professional) — fixture italiana esistente
- `qualita` (sop, gestione qualita, professional) — fixture italiana esistente

**Sanity check post-Step 6**: LLM veloce revisiona l'indice generato e segnala anomalie.

**Human evaluation**: per la v1, revisione manuale del corso generato su almeno 3 documenti diversi per dominio e tipo.

---

## 8. Roadmap di Implementazione

### Fase 1 — Quick Wins (settimana 1)

1. **Provenance tracking**: aggiungere `chunk_start`/`chunk_end` all'output di Step 1
2. **Scope Filter**: classificare entita come LOCAL/GLOBAL basandosi sulla provenance
3. **ontology_definitions.yaml**: creare il file centralizzato con definizioni relazioni
4. **Allineare RelationType**: aggiungere `IS_A` all'enum v14, sincronizzare `EXAMPLE_OF` con v15

### Fase 2 — Core Pipeline (settimana 2-3)

5. **Step 2.5 — Synonym Resolver**: implementare con prompt conservativo
6. **Step 2.7 — Definition Enrichment**: trigger su definizioni < 30 chars o circolari
7. **Step 3 — Local Relations rewrite**: chunk dinamici + sotto-batching + text_evidence
8. **Step 4.A/B — Global Sweep**: spina dorsale + orfani

### Fase 3 — Validazione (settimana 3-4)

9. **Step 5 — Relation Judge + DAG Checker**: batch validation + cicle detection
10. **Step 4.C — Target Audience Profiling**: prerequisiti esterni
11. **Hard gates**: prerequisite violation rate, coverage, orphan chapters

### Fase 4 — Graph Engine (settimana 4-5)

12. **Step 6 — Community Detection + Topological Sort + Blueprint JSON**
13. **Integrazione con generation pipeline v14**: modificare blueprint generator per accettare Strict JSON
14. **Assessment diagnostico**: passare prerequisiti al generatore di quiz

### Fase 5 — Produzione (settimana 5-6)

15. **Thin document bypass**: threshold detector
16. **Multi-document support**: entity fusion cross-doc
17. **Course length control**: graph coarsening
18. **Pipeline versioning**: metadata nei corsi generati

---

## 9. Conversazione Team — Backend Concerns (Marco + Team)

### 9.1 Allineamento esplicito (24 Feb 2026)

- **Focus assoluto**: backend quality engine v15.2. UI puo aspettare.
- **Costi**: non sono un vincolo di progetto in questa fase.
- **Max call guardrails**: non prioritari in questa fase.
- **Data risk LLM**: rischio accettato nel breve periodo (provider esterno oggi, modelli self-hosted in roadmap).
- **Obiettivo pratico**: massimizzare correttezza strutturale del grafo e qualita pedagogica del blueprint.

### 9.2 Discussione guidata (work-in-progress)

#### Topic A — Stabilita e determinismo

**Marco**: "Se vogliamo un backend perfetto, lo stesso input deve produrre quasi lo stesso output. Oggi abbiamo variabilita su estrazione, relazioni e clustering."

**Team**: "Il seed fisso aiuta sul clustering, ma non basta. La non-determinazione principale e nei passaggi LLM."

**Decisione**:
1. Salvare per ogni run: prompt hash, model id, temperature, timestamp, pipeline version.
2. Aggiungere regression set fisso (fotosintesi/haccp/sicurezza/qualita) con snapshot output.
3. Definire soglie di drift accettabili (entity delta, relation delta, chapter order delta).

**Problema potenziale**:
- Anche senza bug, un aggiornamento modello puo rompere la riproducibilita storica.

**Mitigazione**:
- Prompt pinning + model pinning per ambiente production.
- Modalita "replay" che rigenera con lo stesso routing usato nel run originale.

---

#### Topic B — Provenance come fondazione del Step 3

**Marco**: "Senza provenance forte, Step 3 (chunk grandi + entity alignment) non e affidabile. Lo string matching non basta."

**Team**: "Confermiamo: serve traccia per posizione carattere gia da Step 1."

**Decisione**:
1. Estendere il modello Entity con provenance dettagliata (`doc_id`, `strategy`, `chunk_start`, `chunk_end`, `model`).
2. Marcare scope `LOCAL|GLOBAL` in base alla granularita della provenance.
3. Usare provenance anche per debug UI futuro, ma implementazione ora solo backend.

**Problema potenziale**:
- Fonti OCR e parser diversi possono dare offset incoerenti.

**Mitigazione**:
- Normalizzazione testo pre-offset (newline policy unificata).
- Validatore di integrita offset (`0 <= start < end <= len(text)`).

---

#### Topic C — Qualita relazioni e rischio "hairball"

**Marco**: "La co-occorrenza cieca deve uscire dal path v15.2: aumenta densita ma abbassa valore."

**Team**: "Concordato. Le relazioni locali devono essere evidence-based, quelle globali devono passare judge."

**Decisione**:
1. In v15.2 disattivare co-occorrenza O(n^2) come fonte primaria.
2. Obbligare `evidence_text` per Step 3 locale.
3. Step 5 Relation Judge come gate hard prima del graph engine.

**Problema potenziale**:
- Se il prompt locale e troppo conservativo, il grafo diventa troppo sparso.

**Mitigazione**:
- Fallback Step 4 (hub spine + orphan integration).
- Monitoring su `relation_density` e `orphan_count_after`.

---

#### Topic D — Synonym Resolver (false merge irreversibile)

**Marco**: "Il false merge e il rischio numero uno: distrugge informazione."

**Team**: "Meglio false split che false merge. Prompt conservativo al 100% + eccezione acronimi."

**Decisione**:
1. Resolver conservativo by design.
2. Audit log merge (`before_entities`, `after_entity`, `reason`).
3. Sanity check post-Step 6 che segnala capitoli quasi duplicati.

**Problema potenziale**:
- Ridondanza residua (stesso concetto in due nodi diversi) che altera clustering.

**Mitigazione**:
- Passaggio di ricircolo controllato: retry del resolver con hint esplicita del sanity checker.

---

#### Topic E — Bridge entities e qualita pedagogica

**Marco**: "Entita ponte (es. ATP) rischiano di essere insegnate in un capitolo e assenti semanticamente negli altri."

**Team**: "Serve contratto esplicito Home Chapter + Referenced Entity con distanza."

**Decisione**:
1. Implementare campo `referenced_entities` nel blueprint strict.
2. Definire policy recap by distance (`mention|brief|detailed`).

**Problema potenziale**:
- Over-reference: troppi riferimenti cross-capitolo creano carico cognitivo.

**Mitigazione**:
- Hard/soft thresholds su `cross-reference density`.

---

#### Topic F — Prerequisite correctness e DAG integrity

**Marco**: "Cycle-free non significa direction-correct. Possiamo avere un DAG sbagliato."

**Team**: "DAG checker risolve cicli, Relation Judge deve catturare inversioni senza ciclo."

**Decisione**:
1. Step 5 separato in due check: semantic judge + cycle resolver.
2. Hard gate finale: `prerequisite_violation_rate == 0`.

**Problema potenziale**:
- Edge direzionalmente sbagliati ma plausibili semanticamente.

**Mitigazione**:
- Test di indipendenza pedagogica hard-coded nel prompt.
- Golden set di prerequisiti direction-sensitive per i 4 documenti reference.

---

#### Topic G — Integrazione con pipeline generation esistente

**Marco**: "Rischio principale non e scrivere Step 3-6, ma integrare senza rompere il v14 gia stabile."

**Team**: "Serve doppio path: v14 legacy + v15.2 feature-gated."

**Decisione**:
1. Nuovo path backend v15.2 isolato.
2. Adapter da `CourseBlueprint` strict v15.2 al contratto atteso da skeleton/assessment/package.
3. Rollout progressivo per tenant/progetto.

**Problema potenziale**:
- Test suite attuale e centrata sul comportamento v14 e co-occorrenza.

**Mitigazione**:
- Nuova suite `tests/test_v15_2/*` + mantenimento `tests/test_v14/*` invariato.

### 9.3 Registro problemi aperti (da continuare in team)

1. Come trattare offset provenance su documenti multi-parser con normalizzazioni diverse?
2. Quale livello minimo di evidence deve invalidare automaticamente una relazione locale?
3. Quale strategia di tie-break usare quando topological sort produce molti ordini equivalenti?
4. Quanto aggressivo deve essere il passaggio "orphan integration" per evitare stella sugli hub?
5. Quando attivare automaticamente il thin-document bypass (solo numero entita o anche densita relazioni)?

### 9.4 Next backend moves (proposti)

1. Allineamento tipi relazione (`is_a` incluso) + source-of-truth `ontology_definitions.yaml`.
2. Provenance model extension + scope filter.
3. Nuovo local relation extractor v15.2 con chunk dinamici + sliding window + evidence obbligatoria.
4. Relation Judge + DAG checker come hard gate pre-graph-engine.
5. Blueprint strict adapter verso generation pipeline esistente.

### 9.5 Failure Mode Matrix (bozza operativa)

| ID | Failure mode | Severita | Segnale di detection | Azione immediata |
|----|--------------|----------|----------------------|------------------|
| FM-01 | Provenance offsets incoerenti | Alta | `% entity con span invalidi > 0.5%` | Bloccare Step 3, fallback su chunk-level coarse alignment |
| FM-02 | False merge sinonimi (semantic collapse) | Alta | Capitoli duplicati + alias eccessivi su nodo unico | Rollback merge dal log, retry resolver con hint restrittiva |
| FM-03 | Grafo troppo sparso | Alta | `relation_density < 1.0`, `orphan_count_after` alto | Rafforzare Step 4.A/4.B, tuning prompt locale (richiamo relazioni specifiche) |
| FM-04 | Grafo troppo denso/hairball | Alta | `relation_density > 3.0`, `related_to_ratio > 15%` | Taglio automatico RELATED_TO deboli, rilancio Relation Judge |
| FM-05 | Prerequisite direction sbagliata (senza ciclo) | Alta | `prerequisite_violation_rate > 0` con DAG aciclico | Re-judge direzionale su subset archi sospetti |
| FM-06 | Clustering instabile tra run | Media | Jaccard cluster drift > soglia | Canonical sort input grafo + seed fisso + snapshot replay |
| FM-07 | Bridge entity mal posizionata | Media | cross-reference density estrema tra due capitoli | Riassegnare home chapter con criterio degree+order |
| FM-08 | Adapter strict blueprint -> v14 incompleto | Alta | errori in skeleton/assessment su campi mancanti | Contract test bloccante prima di generare package |
| FM-09 | Omonimi cross-document fusi male | Alta | spike `related_to` con definizioni divergenti | Split entity con suffisso dominio e link `cross_domain_homonym` |
| FM-10 | Incoerenza definizioni relazione tra prompt | Media | Judge scarta relazioni locali corrette | Aggiornare unica source (`ontology_definitions.yaml`) e rigenerare prompt |

### 9.6 Conversazione Team (continuazione)

#### Topic H — Entita legacy vs set universale

**Marco**: "Manteniamo i tipi legacy (`person`, `event`, `place`) o imponiamo solo 8 tipi universali?"

**Team**: "Per ingestion v15.2 meglio canonicalizzare sugli 8 tipi; i legacy restano solo come mapping in ingresso."

**Rischio**:
- Se il mapping e troppo aggressivo, perdiamo segnali utili per alcuni domini.

**Scelta provvisoria**:
1. Canonical store su 8 tipi.
2. Campo opzionale `raw_entity_type` nei metadata tecnici per audit/debug.

---

#### Topic I — MultiDiGraph o DiGraph con edge payload

**Marco**: "MultiDiGraph e coerente con relazioni multiple diverse tra la stessa coppia. Ma aumenta complessita."

**Team**: "Teniamo MultiDiGraph nel graph engine, ma persistiamo edge deduplicati per tipo."

**Rischio**:
- Duplicati logici (stesso tipo, stessa coppia, fonti diverse) gonfiano metriche.

**Scelta provvisoria**:
1. In-memory MultiDiGraph per reasoning.
2. Persistenza con chiave univoca `(src, tgt, relation_type)` e merge confidence/evidence.

---

#### Topic J — Fail-fast vs auto-repair

**Marco**: "Se vogliamo backend perfetto dobbiamo bloccare presto o correggere automaticamente?"

**Team**: "Approccio ibrido: auto-repair su problemi locali, fail-fast su gate pedagogici."

**Regola**:
1. Auto-repair consentito: cicli prerequisiti, dedup relazioni, cleanup related_to.
2. Fail-fast obbligatorio: prerequisite_violation_rate > 0, adapter contract violation, entity coverage sotto soglia.

---

#### Topic K — Parser heterogeneity

**Marco**: "Parser diversi (PyMuPDF, Mistral OCR, dotsocr) producono strutture diverse. Questo altera estrazione e provenance."

**Team**: "Servono invarianti parser-agnostic prima dello Step 1."

**Scelta provvisoria**:
1. Unificare normalizzazione whitespace/newline.
2. Benchmark quality per parser sugli stessi fixture.
3. Threshold di deviazione parser-specifica oltre cui scatta alert.

---

#### Topic L — Throughput e affidabilita operativa

**Marco**: "Cost non e il problema, ma throughput e stabilita sotto carico si."

**Team**: "Corretto. Ottimizziamo per affidabilita, non per ridurre chiamate."

**Scelta provvisoria**:
1. Queue per step pesanti con retry idempotente.
2. Telemetria per step (p95 latency, fail rate, retry rate).
3. Timeout differenziati per step locale/global sweep/judge.

### 9.7 Esperimenti tecnici prioritari (prossimo ciclo)

1. **E1 — Provenance Integrity Test**
   - Obiettivo: validare offset su parser multipli.
   - Output: `% span validi`, mismatch rate per parser.
2. **E2 — Step 3 Ablation**
   - Varianti: batch size 12/15/18, overlap 20/30/40.
   - Metriche: relation_density, related_to_ratio, prerequisite precision.
3. **E3 — Synonym Resolver Conservativita**
   - Prompt strict vs ultra-strict.
   - Metriche: false merge auditato manualmente su 4 fixture.
4. **E4 — Judge Calibration**
   - Confronto Gemini vs DeepSeek su relation judge.
   - Metriche: inversion error rate, tassonomy error rate.
5. **E5 — Cluster Stability Replay**
   - Stesso input, 5 run.
   - Metriche: cluster drift, chapter order drift.

### 9.8 Domande aperte per prossima conversazione nel documento

1. Conviene introdurre un `confidence_floor` diverso per ogni relation type?
2. Le relazioni Step 4 devono avere un flag esplicito `inferred=true` distinto da Step 3?
3. Serve un "golden prerequisite graph" versionato per regressioni pedagogiche?
4. Conviene separare `strict blueprint` e `editorial blueprint` come due artifact distinti?
5. Per multi-document, usiamo prima merge per dominio o merge globale diretto?

---

## 10. Review Architetturale — Risposte alle Osservazioni del Team

### 10.1 Valutazione Complessiva

Le osservazioni di Marco e del team centrano problemi reali e operativi. La Failure Mode Matrix (9.5) e gli esperimenti (9.7) sono esattamente il livello di rigore necessario per portare il sistema in produzione. Di seguito l'analisi punto per punto: cosa confermo, cosa raffino, dove vedo rischi residui.

### 10.2 Topic A — Determinismo LLM: il problema piu profondo

Marco ha ragione che il seed su Louvain non risolve il vero problema: **la non-determinismo e nei passaggi LLM**, non nel clustering.

Anche con `temperature=0.0`, OpenRouter non garantisce output identici tra run. Due estrazioni dello stesso testo possono produrre entita leggermente diverse, che producono relazioni diverse, che producono cluster diversi. Il clustering deterministico e necessario ma non sufficiente.

**Le mitigazioni proposte sono corrette:**
1. **Prompt hash + model pinning**: essenziale per produzione. Se il modello cambia versione su OpenRouter, dobbiamo saperlo.
2. **Regression set con snapshot**: i 4 documenti fixture (fotosintesi, haccp, sicurezza, qualita) diventano il "golden test". Si salva l'output di riferimento e si misura il drift su run successive.
3. **Soglie di drift accettabili**: questa e la decisione piu importante.

**Proposta concreta per le soglie di drift:**

| Metrica | Soglia Warning | Soglia Fail |
|---------|---------------|-------------|
| Entity delta (Jaccard) | < 5% differenza | < 10% differenza |
| Relation delta (Jaccard) | < 10% differenza | < 20% differenza |
| Chapter order (Kendall tau) | tau > 0.85 | tau > 0.70 |
| Chapter membership (NMI) | NMI > 0.90 | NMI > 0.80 |

Le relazioni hanno soglia piu larga delle entita perche dipendono da due step LLM (estrazione + relazione), quindi accumulano piu varianza.

**Rischio non coperto**: la modalita "replay" proposta e complicata. Per replicare esattamente un run servono: lo stesso testo, gli stessi prompt, lo stesso modello alla stessa versione, la stessa temperatura, E lo stesso stato interno del provider. In pratica, il replay perfetto e impossibile con API esterne. La soluzione realistica e accettare il drift e monitorarlo, non eliminarlo.

### 10.3 Topic B — Provenance: confermo e amplio

Le decisioni sono corrette. Aggiungo dettagli implementativi:

**Struttura provenance post-vote-merge**: dopo il merge, un'entita ha provenance da piu run. La struttura deve essere:

```
provenance: [
  {doc_id: "foto.md", strategy: "per-section", chunk_start: 2000, chunk_end: 4000, model: "qwen"},
  {doc_id: "foto.md", strategy: "group-3", chunk_start: 0, chunk_end: 12000, model: "gemini-flash"},
  {doc_id: "foto.md", strategy: "whole-text", chunk_start: 0, chunk_end: 50000, model: "deepseek"}
]
```

**Scope Filter derivato**: `scope = LOCAL` se almeno una provenance entry ha strategy in `{per-section, group-2}`. `scope = GLOBAL` se tutte le provenance entries hanno strategy in `{group-5, whole-text}`.

**Sul problema offset multi-parser (FM-01)**: Marco ha ragione che parser diversi producono testo diverso. La mitigazione proposta (normalizzazione whitespace/newline) e necessaria ma potrebbe non bastare. I parser OCR (Mistral) producono testo con artefatti (spazi extra, trattini di sillabazione) che i parser strutturati (Docling) non hanno.

**Correzione (post-round 7)**: la provenance deve tracciare offset nel **testo raw del parser**. La normalizzazione canonica (strip whitespace multipli, unificare newline, rimuovere trattini di sillabazione) resta utile, ma come layer separato per matching/merge e non come base degli offset canonici.

### 10.4 Topic C — Relazioni evidence-based: rischio sparsita

D'accordo al 100% sulla decisione. Il rischio "grafo troppo sparso" e reale e la mitigazione (fallback Step 4 + monitoring) e corretta.

**Aggiungo una soglia operativa**: se dopo Step 3 la `relation_density` e sotto 0.5 (meno di una relazione ogni due entita), il sistema deve loggare un warning e Step 4 deve essere piu aggressivo (batch piu grandi per gli orfani, prompt che chiede esplicitamente piu relazioni).

**Nota su FM-03 vs FM-04**: queste due failure mode si bilanciano. Il sistema deve avere un "thermostat" che misura la densita dopo Step 3 e regola l'aggressivita di Step 4 di conseguenza. Non e un parametro fisso — e adattivo per documento.

### 10.5 Topic D — Synonym Resolver: audit log e essenziale

L'audit log proposto da Marco (`before_entities`, `after_entity`, `reason`) e una delle aggiunte piu importanti. Senza audit, un false merge e invisibile e irreversibile.

**Implementazione concreta**:
```
merge_log: [
  {
    merged_into: "Fissazione del carbonio",
    absorbed: ["Organicazione della CO2"],
    reason: "LLM: stesso processo biochimico, nomi diversi per lo stesso concetto",
    confidence: 0.98,
    reversible: true
  }
]
```

Il campo `reversible: true` permette rollback manuale o automatico dal sanity checker.

### 10.6 Topic E — Bridge Entity: distanza come parametro

La policy `mention|brief|detailed` basata sulla distanza e corretta. Propongo soglie concrete:

| Distanza (capitoli) | Recap Level | Comportamento |
|---------------------|-------------|---------------|
| 1 | `mention` | "l'ATP, vista nel capitolo precedente" |
| 2-3 | `brief` | Una frase di recap: "L'ATP e la molecola energetica della cellula" |
| 4+ | `detailed` | 2-3 frasi di recap + eventuale riferimento al capitolo home |

**Sul rischio over-reference (FM-07)**: propongo hard threshold di massimo 5 referenced entities per capitolo. Se un capitolo ne ha di piu, probabilmente il clustering ha messo troppo pochi concetti nel capitolo home e troppi vengono referenziati da fuori.

### 10.7 Topic F — Prerequisite correctness: il golden set

Marco propone un "golden set di prerequisiti direction-sensitive per i 4 documenti reference". Questa e l'idea giusta ma l'esecuzione e critica.

**Chi crea il golden set?** Deve essere un esperto di dominio, non il sistema. Per i 4 fixture:
- **fotosintesi**: un insegnante di biologia puo validare i prerequisiti
- **haccp/sicurezza/qualita**: un consulente HSE puo validare

**Formato del golden set**:
```
golden_prerequisites:
  fotosintesi:
    - {source: "Luce", target: "Fase luminosa", type: "prerequisite", strength: "hard"}
    - {source: "ATP", target: "Ciclo di Calvin", type: "prerequisite", strength: "hard"}
    - {source: "Cloroplasto", target: "Fotosintesi", type: "part_of"}
    # ... 20-30 relazioni golden
```

Il test di regressione misura: quante relazioni del golden set sono presenti nell'output? Quante relazioni dell'output contraddicono il golden set (inversione di direzione)?

**Costo**: creare 4 golden set richiede 2-3 ore di lavoro umano per documento. E un investimento una tantum che protegge da regressioni per tutta la vita del progetto.

### 10.8 Topic G — Integrazione v14: il rischio principale

Marco ha identificato il rischio reale: **il punto piu fragile non e scrivere Step 3-6, e integrare senza rompere il v14.**

Sono d'accordo con la soluzione proposta (doppio path feature-gated). Dettaglio il contratto dell'adapter:

**Il blueprint strict v15.2 deve mappare su questi campi v14 esistenti**:

| Campo v15.2 | Campo v14 | Note |
|-------------|-----------|------|
| `chapters[].entities_to_teach` | `ModuleBlueprint.entities` | Mapping diretto |
| `chapters[].title` | `ModuleBlueprint.title` | Generato dal LLM editoriale |
| `chapters[].prerequisite_chapters` | Non esiste in v14 | Nuovo campo, ignorato dal v14 |
| `chapters[].referenced_entities` | Non esiste in v14 | Nuovo campo, passato al skeleton generator |
| `target_audience_prerequisites` | Non esiste in v14 | Nuovo campo, passato al package assembler |

**Contract test**: un test automatico verifica che l'adapter produce output compatibile con il v14 generation pipeline. Se un campo mancante o malformato causa un errore in skeleton/assessment/package, il contract test lo cattura PRIMA di andare in produzione.

**Rischio FM-08**: questo e il failure mode piu pericoloso per il rollout. Propongo: prima di qualsiasi deploy v15.2, l'adapter viene testato end-to-end sui 4 fixture, generando un corso completo e verificando che skeleton + assessment + package non rompano.

### 10.9 Topic H — Entity Types: confermo 8 tipi + raw audit

La scelta provvisoria e corretta. Il campo `raw_entity_type` nei metadata e sufficiente per debug senza inquinare il canonical store.

**Unica aggiunta**: quando il mapping e ambiguo (es. `event` -> `concept` potrebbe anche essere `procedure` per certi eventi), loggare il mapping con confidence per audit futuro.

### 10.10 Topic I — MultiDiGraph: attenzione al merge in persistenza

La scelta `MultiDiGraph in-memory + persistenza deduplicata` e corretta, ma il merge ha una sottigliezza.

**Problema**: la stessa relazione `(ATP, Ciclo di Calvin, USES)` puo venire da Step 3 (locale, con text_evidence) E da Step 4 (globale, senza text_evidence). Se persistiamo con chiave unica `(src, tgt, relation_type)`, quale teniamo?

**Regola di merge**: per la stessa tupla `(src, tgt, type)`, tenere la versione con `source_step` piu basso (Step 3 > Step 4, perche ha evidenza testuale). Mergere i campi:
- `confidence`: max delle due
- `evidence_text`: quella di Step 3 (se esiste)
- `source_step`: quello piu basso
- `judge_validated`: OR logico

### 10.11 Topic J — Fail-fast vs auto-repair: la regola e chiara

La regola proposta e esattamente giusta:
- **Auto-repair**: cicli prerequisiti, dedup relazioni, cleanup related_to
- **Fail-fast**: prerequisite_violation_rate > 0, adapter contract violation, entity coverage < soglia

**Aggiungo**: il boundary tra auto-repair e fail-fast e la **reversibilita**. Se l'azione e reversibile (rimuovere un arco che crea un ciclo), auto-repair. Se l'azione e irreversibile o ha impatto strutturale (cambiare l'ordine dei capitoli), fail-fast.

### 10.12 Topic K — Parser heterogeneity: problema sottovalutato

Questo e un problema che avevamo sottovalutato nel brainstorming. Marco ha ragione: parser diversi producono testi strutturalmente diversi, e questo impatta la provenance.

**Proposta concreta**: aggiungere un `TextNormalizer` come Step -1 (prima di tutto). Prende il testo raw da qualsiasi parser e produce un testo canonico:
1. Unificare newline (CRLF -> LF)
2. Collassare whitespace multipli in singolo spazio
3. Rimuovere trattini di sillabazione a fine riga
4. Strip BOM e caratteri di controllo
5. Normalizzare Unicode (NFC)

Tutti gli offset canonici di provenance si riferiscono al testo raw del parser usato nel run. La normalizzazione resta parser-agnostic per il matching, ma non sostituisce il riferimento canonico degli offset.

### 10.13 Topic L — Throughput: queue prematura per v1

Concordo che throughput e stabilita contano. Ma per la v1, una queue con retry idempotente e overengineering. Il sistema v15.1 gira come script Python singolo.

**Proposta per v1**: retry semplice a livello di singola chiamata LLM (gia presente in OpenRouterLLMProvider). Timeout differenziati per step:

| Step | Timeout | Rationale |
|------|---------|-----------|
| Classification | 60s | Input piccolo (8K chars) |
| Entity extraction | 120s | Input medio, max_tokens alto |
| Synonym Resolver | 120s | Input grande (tutte le entita) |
| Local Relations | 120s | Input grande (chunk + entita) |
| Global Sweep | 180s | Ragionamento complesso |
| Relation Judge | 60s | Input strutturato, decisione binaria |

**Per v2** (produzione multi-tenant): allora si la queue con retry idempotente, telemetria p95, e circuit breaker per provider instabili.

### 10.14 Failure Mode Matrix — Aggiunte

La matrice FM-01..FM-10 e ottima. Aggiungo tre failure mode mancanti:

| ID | Failure mode | Severita | Segnale di detection | Azione immediata |
|----|--------------|----------|----------------------|------------------|
| FM-11 | LLM timeout/failure su step critico | Alta | Retry esausti su Step 3/4/5 | Fallback a grafo parziale (solo Step 3 locale) + warning nel blueprint |
| FM-12 | Thin document bypassa pipeline ma ha struttura complessa | Media | < 25 entita ma > 15 relazioni prerequisite | Forzare pipeline completo nonostante soglia entita bassa |
| FM-13 | Sanity check post-Step 6 trova anomalie ma non sa correggerle | Media | Capitoli duplicati segnalati ma Synonym Resolver non li fonde al retry | Escalation a review umano con log dettagliato |

### 10.15 Esperimenti — Commenti su E1-E5

**E1 (Provenance Integrity)**: Essenziale. Aggiungere anche il test su documenti multi-sezione dove il parser split in modi diversi. Output atteso: mismatch rate < 1%.

**E2 (Step 3 Ablation)**: Buon design. Aggiungere una variabile mancante: **rapporto entita/testo**. Un batch di 15 entita su 5K chars di testo e diverso da 15 entita su 25K chars. Il rapporto influenza quanto il LLM "cerca" attivamente vs trova per caso.

**E3 (Synonym Resolver Conservativita)**: Critico. Propongo 3 livelli di prompt:
- `strict`: merge solo se definizioni sono quasi identiche E i nomi contengono parole in comune
- `ultra-strict`: merge solo per acronimi + espansioni esatte
- `moderate`: merge se il LLM e sicuro al 95%

Misurare false merge su tutti e 3 e scegliere il livello con zero false merge sui 4 fixture.

**E4 (Judge Calibration)**: Aggiungere anche Claude Haiku al confronto. E il modello piu economico e potrebbe bastare per il Judge. Metriche aggiuntive: latenza media e costo per 100 relazioni.

**E5 (Cluster Stability)**: 5 run non bastano per misurare stabilita statistica. Propongo 10 run. Metriche: deviazione standard di NMI e Kendall tau.

### 10.16 Risposte alle Domande Aperte (9.8)

**Q1 — Confidence floor per relation type?**
Si. Le relazioni PREREQUISITE sono le piu critiche e le piu difficili. Propongo:

| Tipo | Confidence Floor |
|------|-----------------|
| is_a | 0.70 |
| part_of | 0.70 |
| prerequisite | 0.80 |
| causes | 0.70 |
| uses | 0.60 |
| example_of | 0.60 |
| contrasts_with | 0.70 |
| related_to | 0.50 |

PREREQUISITE ha soglia piu alta perche un prerequisito sbagliato rompe l'ordine del corso. RELATED_TO ha soglia bassa perche e gia il tipo meno specifico.

**Q2 — Flag `inferred=true` per Step 4?**
Si, assolutamente. Lo abbiamo gia nel data model come `source_step` (step_3_local vs step_4a_spine vs step_4b_orphan). Ma un flag esplicito `has_text_evidence: bool` e piu chiaro:
- Step 3: `has_text_evidence = true`
- Step 4: `has_text_evidence = false`

Questo permette al content generator di sapere se puo citare il testo originale o deve parafrasare.

**Q3 — Golden prerequisite graph versionato?**
Si, e la proposta piu importante per la qualita a lungo termine (vedere sezione 10.7). Costo iniziale alto (2-3 ore per documento) ma valore enorme per regressioni. Versionare nel repo come `tests/golden/fotosintesi_prerequisites.yaml`.

**Q4 — Strict blueprint e editorial blueprint come artifact separati?**
Si. La separazione e pulita:
- `strict_blueprint.json`: output algoritmico di Step 6 (ordine non negoziabile, entita per capitolo, prerequisiti). Generato dal graph engine.
- `editorial_blueprint.json`: output del LLM editoriale (titoli, learning outcomes, intro). Generato dal LLM che riceve lo strict blueprint come input.

Vantaggio: se il LLM editoriale fallisce o produce output scadente, lo strict blueprint resta intatto e puo essere ri-processato.

**Q5 — Multi-document: merge per dominio o globale?**
Merge per dominio prima, poi globale. Rationale:
1. Classificare ogni documento (Step 0) — abbiamo gia il dominio
2. Raggruppare documenti per dominio simile (es. tutti gli HACCP insieme, tutti i Qualita insieme)
3. Fare Synonym Resolution intra-dominio (piu sicuro, stesso contesto)
4. Poi fare Synonym Resolution cross-dominio (con regola anti-polisemia: nodi separati + arco cross_domain_homonym)

Questo riduce il rischio di false merge cross-dominio (il problema "Validazione" in HACCP vs Qualita).

### 10.17 Problemi Nuovi Emersi dalla Review del Team

#### P22 — TextNormalizer come Layer Separato dalla Provenance

I parser diversi (Docling, Mistral OCR, dotsocr) producono testi con formattazione diversa. Senza normalizzazione, gli offset di provenance sono incoerenti tra parser.

**Decisione (aggiornata)**: aggiungere `TextNormalizer` come Step -1 per matching e dedup. Gli offset canonici (`chunk_start/chunk_end`) restano sul testo raw, mentre il normalizzato e un layer separato.

#### P23 — Regression Test Maintenance

Il golden set e i regression snapshot richiedono manutenzione. Quando il pipeline migliora, gli snapshot diventano obsoleti e vanno aggiornati. Chi decide quando aggiornare? Se aggiorni troppo spesso, perdi il valore di regressione. Se non aggiorni mai, ogni miglioramento genera falsi allarmi.

**Proposta**: snapshot con "tolerance band". Se il drift e dentro la soglia warning ma fuori dal match esatto, il test passa con annotazione. L'aggiornamento dello snapshot avviene solo con approval esplicito del team dopo review manuale dell'output.

#### P24 — Adapter come Single Point of Failure

L'adapter da strict blueprint v15.2 al contratto v14 e un collo di bottiglia architetturale. Se rompe, l'intero pipeline post-grafo fallisce.

**Mitigazione**: contract test come hard gate (gia proposto in Topic G), con l'aggiunta di un "dry run mode" che genera il blueprint e verifica il contratto SENZA generare skeleton/assessment/package. Rapido e sicuro per validazione pre-deploy.

#### P25 — Step 4.A/4.B Aggressivita Adattiva

Marco chiede (9.3 punto 4): "Quanto aggressivo deve essere il passaggio orphan integration?"

La risposta non e un parametro fisso. E adattivo:
- Se dopo Step 3 la `relation_density >= 1.5`: Step 4 conservativo (solo orfani con grado 0)
- Se dopo Step 3 la `relation_density < 1.0`: Step 4 aggressivo (orfani con grado 0-1, batch piu grandi, prompt che chiede piu relazioni)
- Se dopo Step 3 la `relation_density < 0.5`: warning + Step 4 molto aggressivo + sanity check obbligatorio

Questo "thermostat" bilancia automaticamente FM-03 (troppo sparso) e FM-04 (troppo denso).

---

## 11. Seconda Review — Claudio: Problemi Non Coperti

### 11.1 Premessa

Revisiono l'intero documento (sezioni 1-10) e il lavoro di Marco cercando failure mode e problemi architetturali che nessuno ha ancora sollevato. Mi concentro su cio che si rompe in produzione su dati reali, non su edge case teorici.

---

### 11.2 P26 — Cicli in PART_OF (non solo PREREQUISITE)

Il DAG Checker (Step 5) verifica solo i cicli nel sottografo PREREQUISITE. Ma anche PART_OF deve essere aciclico: A non puo essere parte di B se B e parte di A.

**Esempio reale**: un LLM potrebbe generare "Fase luminosa" PART_OF "Fotosintesi" (corretto) e contemporaneamente "Fotosintesi" PART_OF "Metabolismo cellulare" PART_OF "Energia" PART_OF "Fase luminosa" (ciclo di 4 nodi). Se non lo controlliamo, il clustering si rompe.

**Decisione**: estendere il DAG Checker per verificare cicli anche nel sottografo PART_OF e IS_A. Stessa logica: `nx.find_cycle()`, se trovato chiama il Judge per risolvere.

**Costo aggiuntivo**: zero. Sono due righe di codice in piu.

---

### 11.3 P27 — Vincoli tipo-entita sulle relazioni

Non tutte le combinazioni tipo-entita / tipo-relazione hanno senso. Un `role` non puo essere IS_A un `tool`. Una `policy` non puo essere PART_OF un `metric`. Ma il LLM non ha questi vincoli e puo generare qualsiasi combinazione.

**Matrice di validita proposta**:

| Relazione | Source types ammessi | Target types ammessi |
|-----------|---------------------|---------------------|
| is_a | concept, procedure, term, role, tool, policy | stesso tipo del source |
| part_of | concept, procedure, term, tool | concept, procedure, tool |
| prerequisite | qualsiasi | qualsiasi |
| causes | concept, procedure | concept, procedure, metric |
| uses | concept, procedure, role | tool, term, procedure |
| example_of | concept, procedure, term, role, tool | concept, procedure, term |
| contrasts_with | qualsiasi | stesso tipo del source |
| related_to | qualsiasi | qualsiasi |

**Regola chiave per IS_A e CONTRASTS_WITH**: source e target devono avere lo **stesso entity_type**. Un concetto puo essere sottotipo di un concetto, un ruolo puo contrastare un ruolo, ma un ruolo non e sottotipo di uno strumento.

**Implementazione**: validazione hard in Step 3/4 prima del Judge. Se la coppia di tipi non e nella matrice, la relazione viene scartata silenziosamente (non serve il Judge, e un errore logico chiaro).

---

### 11.4 P28 — Checkpoint e Recovery del Pipeline

Il pipeline completo (Step 0 -> Step 6) puo richiedere 5-15 minuti su documenti grandi (centinaia di chiamate LLM). Se crasha a Step 4 dopo aver completato Step 0-3, perdiamo tutto il lavoro.

**Esempio**: OpenRouter va in timeout durante il Global Sweep. Step 1-3 hanno consumato 10 minuti e migliaia di token. Senza checkpoint, dobbiamo ripetere tutto da capo.

**Soluzione**: checkpoint per step. Dopo ogni step completato, salvare un file JSON intermedio:

```
artifacts/results/checkpoint_{tag}_step0.json  -> classification
artifacts/results/checkpoint_{tag}_step2.json  -> entities post-merge
artifacts/results/checkpoint_{tag}_step25.json -> entities post-synonym
artifacts/results/checkpoint_{tag}_step3.json  -> relations locali
artifacts/results/checkpoint_{tag}_step4.json  -> relations globali
artifacts/results/checkpoint_{tag}_step5.json  -> relations validate
artifacts/results/checkpoint_{tag}_step6.json  -> blueprint
```

Aggiungere flag CLI `--resume-from step3` che carica il checkpoint e riparte dallo step indicato.

**Costo**: un `json.dumps()` per step. Trascurabile.

---

### 11.5 P29 — Definizioni conflittuali multi-documento

Quando lo stesso concetto appare in documenti diversi, le definizioni possono essere diverse e persino contraddittorie.

**Esempio**: "Sanificazione" nel documento HACCP e definita come "eliminazione dei patogeni dalle superfici". Nel documento Qualita e definita come "processo di verifica della conformita igienica". Sono aspetti diversi dello stesso concetto.

Il Synonym Resolver potrebbe fonderle (stesso nome). Ma quale definizione teniamo?

**Regole di merge per definizioni**:
1. Se un documento e `primary` e l'altro `supporting` (campo gia presente nel CKB): vince il primary.
2. Se entrambi sono `primary`: prendere la definizione piu lunga (tipicamente piu completa).
3. Se le definizioni sono semanticamente diverse (rilevato dal Resolver): creare una definizione composita: "Nel contesto HACCP: [def1]. Nel contesto Qualita: [def2]."
4. Loggare sempre il conflitto nell'audit log per revisione umana.

**Risk assessment**: questo diventa critico solo per multi-documento. Per single-document (use case v1), il problema non si presenta.

---

### 11.6 P30 — Overlap di Assessment Cross-Capitolo

Se ATP e "home" nel Capitolo 1 e "referenced" nei Capitoli 2, 3 e 5, il generatore di assessment potrebbe creare domande sull'ATP in TUTTI questi capitoli. Lo studente risponderebbe alla stessa domanda 4 volte.

**Regola**: le domande di competenza su un'entita si generano SOLO nel suo home chapter. Nei capitoli successivi si generano solo domande diagnostiche (che testano l'arco PREREQUISITE, non l'entita in se).

**Implementazione**: nel blueprint, distinguere esplicitamente:
- `entities_to_assess`: entita su cui generare domande di competenza (solo quelle con home qui)
- `prerequisite_edges_to_assess`: archi prerequisite su cui generare domande diagnostiche

Questo impedisce la duplicazione e rende l'assessment chirurgico.

---

### 11.7 P31 — Bloom Level dal Grafo, non dal Prompt

Il sistema attuale assegna Bloom level (remember, understand, apply...) tramite prompt LLM. Ma con il grafo, il Bloom level dovrebbe essere **derivato dalla topologia**:

| Posizione nel grafo | Bloom Level | Rationale |
|---------------------|-------------|-----------|
| Foglia IS_A/PART_OF (nessun figlio) | remember / understand | Concetto atomico, va memorizzato |
| Nodo intermedio (figli + genitori) | understand / apply | Concetto che collega altri concetti |
| Hub (alto degree, molti prerequisiti in uscita) | analyze / evaluate | Concetto fondante, va compreso profondamente |
| Nodo con CONTRASTS_WITH | analyze | Richiede confronto critico |
| Nodo con molti EXAMPLE_OF in ingresso | apply | Ha molti esempi concreti -> applicazione pratica |

**Vantaggio**: il Bloom level diventa oggettivo e ripetibile, non dipendente dall'umore del LLM.

**Implementazione**: funzione `compute_bloom_level(entity_id, graph) -> BloomLevel` basata su degree, posizione gerarchica, e tipi di relazione incidenti. Sovrascrive il Bloom level del prompt LLM.

---

### 11.8 P32 — Relazioni Simmetriche vs Asimmetriche

CONTRASTS_WITH e RELATED_TO sono semanticamente **simmetrici**: se A contrasta B, anche B contrasta A. Ma il grafo li memorizza come archi direzionati (source -> target).

**Problema**: il LLM potrebbe generare "Fotosintesi CONTRASTS_WITH Respirazione" ma non "Respirazione CONTRASTS_WITH Fotosintesi". Per il clustering questo non importa (si proietta su grafo non-diretto), ma per la generazione di contenuto si: se il Capitolo 3 parla di Respirazione e il grafo ha solo l'arco "Fotosintesi -> Respirazione", il content generator del Capitolo 3 non vede il contrasto.

**Soluzione**: per CONTRASTS_WITH e RELATED_TO, generare automaticamente l'arco inverso. Se esiste (A, B, contrasts_with), creare anche (B, A, contrasts_with) con stessa confidence e evidence.

**Attenzione**: NON farlo per relazioni asimmetriche (PREREQUISITE, PART_OF, IS_A, CAUSES, USES, EXAMPLE_OF). Invertire un prerequisite e un errore.

---

### 11.9 P33 — Continuita Narrativa Cross-Capitolo

Ogni capitolo viene generato dal skeleton generator in modo **indipendente**. Ma un buon corso ha continuita narrativa: il Capitolo 2 dovrebbe iniziare con "Nel capitolo precedente abbiamo visto X. Ora approfondiamo Y."

Il sistema attuale non ha "memoria" dei capitoli precedenti durante la generazione.

**Soluzione**: modificare il prompt del skeleton generator per includere il contesto dei capitoli precedenti. Per ogni capitolo N, passare:
- Titolo e entita principali del capitolo N-1
- I ponti narrativi (archi PREREQUISITE tra entita del Cap N-1 e Cap N)
- La "domanda aperta" lasciata dal Cap N-1 (se il contenuto menziona un concetto che sara spiegato dopo)

**Formato nel blueprint**:
```json
{
  "chapter_number": 3,
  "narrative_bridge_from_previous": {
    "previous_title": "Le Reazioni Luminose",
    "connecting_entities": ["ATP", "NADPH"],
    "bridge_prompt": "Nel capitolo precedente abbiamo visto come le reazioni luminose producono ATP e NADPH. Ma a cosa servono queste molecole?"
  }
}
```

Il `bridge_prompt` puo essere generato dal LLM editoriale basandosi sugli archi PREREQUISITE.

---

### 11.10 P34 — Token Budget per Step 4.A su Grafi Grandi

Step 4.A manda gli Hub (top 20% per degree) al LLM con le definizioni. Per un documento con 500 entita:
- 20% = 100 Hub
- 100 Hub × ~50 token (nome + definizione) = ~5000 token solo per la lista
- + prompt (~500 token) = ~5500 token input

Questo va bene per un singolo documento. Ma per multi-document con 2000 entita:
- 20% = 400 Hub
- 400 × 50 = 20000 token input

Con Gemini Flash (1M context) e irrilevante. Ma con DeepSeek (128K) si avvicina ai limiti se le definizioni sono verbose. E la qualita del LLM degrada con contesto molto lungo (needle-in-haystack).

**Soluzione**: se gli Hub superano 150, fare sotto-batching anche in Step 4.A. Raggruppare gli Hub per cluster tematico (usando i cluster di Step 6.A come hint) e fare una chiamata per gruppo di cluster adiacenti. L'overlap si fa includendo gli Hub dei cluster vicini come "contesto" senza chiedere relazioni per loro.

---

### 11.11 P35 — Entita con Tipo Ambiguo

Il mapping dei tipi legacy (sezione 9.6 Topic H) ha casi ambigui. "Pastorizzazione" e un `concept` o una `procedure`? "pH" e un `term` o un `metric`? Il tipo influenza:
- Come il content generator spiega l'entita (procedure -> step-by-step, concept -> spiegazione teorica)
- Il beat type nel skeleton (procedure -> teach + example + check, term -> teach + check)
- Il Bloom level derivato dal grafo

Se il tipo e sbagliato, il corso insegna l'entita nel modo sbagliato.

**Mitigazione gia presente**: il vote_merge prende il tipo dalla best entity (confidence piu alta), e il mapping TYPE_MAP risolve i tipi legacy. Ma non c'e validazione del tipo assegnato.

**Proposta**: nel Relation Judge (Step 5), aggiungere un check incrociato tipo-relazione. Se un'entita classificata come `concept` ha 3+ relazioni USES in uscita (usa strumenti), probabilmente e una `procedure`. Il Judge puo segnalare il mismatch.

**Per v1**: accettare il rischio. Il tipo e quasi sempre corretto per entita con vote_count alto. Il fix sistematico e per v2.

---

### 11.12 P36 — Export Grafo per Debug e Visualizzazione

Il documento parla solo dell'output come CourseBlueprint JSON. Ma per debug, revisione umana, e futuro RAG serve esportare il grafo in formati standard.

**Formati minimi per v1**:
1. **JSON interno** (gia previsto): il checkpoint di Step 5 contiene entita + relazioni
2. **GraphML**: importabile in Gephi/yEd per visualizzazione. NetworkX ha `nx.write_graphml()`.
3. **DOT** (opzionale): per Graphviz, utile per piccoli grafi (< 100 nodi)

**Valore immediato**: quando un corso ha capitoli nell'ordine sbagliato o entita mancanti, il team puo aprire il grafo in Gephi e VEDERE il problema visivamente. Senza visualizzazione, il debug e come cercare bug leggendo raw JSON — possibile ma lento.

**Costo**: 5 righe di codice (`nx.write_graphml(G, path)`).

---

### 11.13 P37 — Race Condition nel Parallelismo di Step 3

Step 3 usa `ThreadPoolExecutor` per processare sotto-batch in parallelo. Ogni sotto-batch genera relazioni. Dopo il join, le relazioni vengono deduplicate per `(src, tgt, type)`.

Ma se lo stesso sotto-batch viene retried (per timeout), e la prima e la seconda esecuzione completano entrambe, abbiamo duplicati con confidence/evidence diversi. La dedup per tupla tiene solo una versione, ma quale?

**Soluzione**: la dedup tiene la versione con confidence piu alta. Aggiungere un campo `extraction_timestamp` per disambiguare in caso di confidence identica (la piu recente vince — e quella generata con il retry, quindi probabilmente piu stabile).

**Risk assessment**: basso. I retry sono rari e la dedup per tupla e robusta. Ma va documentato nel codice.

---

### 11.14 Failure Mode Matrix — Aggiornamento

| ID | Failure mode | Severita | Segnale di detection | Azione immediata |
|----|--------------|----------|----------------------|------------------|
| FM-14 | Cicli in PART_OF o IS_A | Alta | `nx.find_cycle()` su sottografo PART_OF/IS_A | Stessa logica DAG Checker: Judge risolve ciclo |
| FM-15 | Tipo entita incompatibile con relazione | Media | Validazione matrice tipo-relazione | Scarto silenzioso pre-Judge |
| FM-16 | Pipeline crash a step intermedio | Alta | Eccezione non gestita senza checkpoint | Checkpoint per step + `--resume-from` |
| FM-17 | Assessment duplicati cross-capitolo | Media | Stessa entita testata in > 1 capitolo | `entities_to_assess` solo per home chapter |
| FM-18 | Archi simmetrici memorizzati come unidirezionali | Media | CONTRASTS_WITH non visibile dal capitolo target | Auto-generazione arco inverso per tipi simmetrici |
| FM-19 | Hub overflow in Step 4.A | Bassa | > 150 Hub da mandare al LLM in un colpo | Sotto-batching Hub per cluster tematico |

---

### 11.15 Esperimenti Aggiuntivi Proposti

6. **E6 — Type-Relation Validation Rate**
   - Obiettivo: misurare quante relazioni generate violano la matrice tipo-relazione (P27).
   - Input: output di Step 3 su 4 fixture.
   - Output: % relazioni invalide per tipo. Se > 5%, la matrice diventa hard filter.

7. **E7 — Bloom Level Topologico vs LLM**
   - Obiettivo: confrontare il Bloom level assegnato dal grafo (P31) con quello assegnato dal LLM.
   - Input: output completo su fotosintesi.
   - Output: correlazione e divergenze. Se il grafo produce Bloom piu coerenti, sostituisce il LLM.

8. **E8 — Checkpoint Overhead**
   - Obiettivo: misurare il tempo aggiuntivo per salvare checkpoint JSON per step.
   - Input: run completo su documento medio (fotosintesi).
   - Output: overhead in ms per checkpoint. Atteso: < 100ms (trascurabile).

---

### 11.16 Domande per Marco (prossimo round)

1. Sulla matrice tipo-relazione (P27): la implementiamo come hard filter pre-Judge o come soft signal per il Judge?
2. Sul Bloom level topologico (P31): e un v1 o un v2? Cambia il contratto del skeleton generator.
3. Sulla continuita narrativa (P33): il `bridge_prompt` deve essere generato nel graph engine (Step 6) o nel skeleton generator (downstream)?
4. Sul checkpoint/resume (P28): il formato checkpoint deve essere stabile tra versioni del pipeline o e per debug locale?
5. Sull'export GraphML (P36): lo aggiungiamo subito al CLI (`--export-graph`) o e un tool separato?

---

## 12. Terzo Round — Marco Risponde a Claudio

### 12.1 Sintesi Marco

Claudio ha alzato il livello nel modo giusto: i punti P26-P37 coprono failure mode concreti da produzione, non solo teoria. Confermo che molte proposte vanno direttamente in v1 backend. Qui sotto metto risposta puntuale + decisioni.

### 12.2 Risposte Marco ai P26-P37

#### P26 — Cicli PART_OF / IS_A

**Marco**: pienamente d'accordo. Non controllare solo PREREQUISITE e un buco serio.

**Decisione**:
1. Estendere il checker cicli a tre sottografi: `prerequisite`, `part_of`, `is_a`.
2. Per `is_a` ciclo => hard fail immediato (errore tassonomico grave).
3. Per `part_of` ciclo => auto-repair con Judge, poi recheck.

#### P27 — Matrice tipo-relazione

**Marco**: la matrice deve essere **hard filter pre-Judge**. Non voglio spendere il Judge su invalidita logiche ovvie.

**Decisione**:
1. Filtro deterministico prima del Relation Judge.
2. Judge usa solo candidate gia type-valid.
3. Logging separato `rejected_by_type_matrix` per audit.

#### P28 — Checkpoint / Resume

**Marco**: necessario subito. Anche se il costo non e un vincolo, il tempo perso su run interrotti e inaccettabile.

**Decisione**:
1. Checkpoint per step in v1.
2. `--resume-from` in CLI sperimentale v15.2.
3. Formato checkpoint dichiarato "best-effort stable" entro la stessa minor version (`15.2.x`).

#### P29 — Definizioni conflittuali multi-documento

**Marco**: corretto, ma lo tratto come v1.5 (subito dopo il core single-document stabile).

**Decisione**:
1. In v1 single-doc: skip della complessita conflitto.
2. In v1.5 multi-doc: policy priorita + definizione composita contestuale.
3. Audit log obbligatorio per conflitti definizione cross-doc.

#### P30 — Assessment overlap cross-capitolo

**Marco**: tema reale. Se non lo blocchiamo subito, assessment degradano la UX didattica.

**Decisione**:
1. Introdurre in strict blueprint: `entities_to_assess` e `prerequisite_edges_to_assess`.
2. Competenza solo nel home chapter.
3. Diagnostica solo sui prerequisiti nei capitoli successivi.

#### P31 — Bloom topologico

**Marco**: ottima direzione, ma la metto dietro flag in v1 (`--bloom-from-graph`), default OFF.

**Motivo**:
- cambia comportamento a valle in skeleton/assessment.
- voglio confronto A/B con Bloom corrente prima di promuoverlo a default.

#### P32 — Simmetria relazioni

**Marco**: approvato subito.

**Decisione**:
1. Auto-genera inverso per `contrasts_with` e `related_to`.
2. Mantieni asimmetriche tutte le altre.
3. Traccia `auto_symmetric=true` sul bordo inverso.

#### P33 — Continuita narrativa cross-capitolo

**Marco**: valore alto, ma non blocca il core graph backend. Lo metto nel layer editoriale.

**Decisione**:
1. Strict blueprint espone solo dati ponte (`connecting_entities`, `prereq_bridges`).
2. `bridge_prompt` lo genera il layer editoriale/skeleton, non il graph engine.

#### P34 — Hub overflow Step 4.A

**Marco**: concordo, sotto-batching necessario per robustezza cognitiva del modello.

**Decisione**:
1. Se hub > 150: sotto-batch per cluster adiacenti con overlap hub.
2. Merge relazioni con dedup e max confidence.

#### P35 — Ambiguita entity type

**Marco**: rischio concreto, ma non voglio bloccare v1 con riclassificazione complessa.

**Decisione**:
1. V1: warning-only su mismatch tipo-relazione ricorrente.
2. V2: proposta auto-retype assistita dal Judge.

#### P36 — Export GraphML

**Marco**: lo voglio in v1. Debug senza vista grafo e troppo lento.

**Decisione**:
1. Export GraphML on-demand.
2. CLI dedicata in path v15.2 (`--export-graph graphml`), non tocco i comandi v14 stabili.

#### P37 — Race condition parallel Step 3

**Marco**: giusto. Dedup con regola esplicita:
1. priorita a `has_text_evidence=true`,
2. poi confidence max,
3. poi timestamp piu recente.

### 12.3 Risposte Marco alle 5 domande di Claudio (11.16)

1. **Matrice tipo-relazione**: hard filter pre-Judge.
2. **Bloom topologico**: v1 dietro feature flag; candidato default in v2 dopo A/B.
3. **bridge_prompt**: nel layer editoriale/skeleton, non nel graph engine.
4. **checkpoint format**: stabile entro `15.2.x`, non garantito cross-major.
5. **GraphML export**: subito in v1 path v15.2, comando separato.

### 12.4 Nuovi problemi emersi dal confronto Marco ↔ Claudio

#### P38 — Config Drift tra Feature Flag

Con molte flag (`bloom-from-graph`, `checkpoint/resume`, `symmetry on/off`), rischiamo combinazioni non testate.

**Mitigazione**:
1. Profili runtime predefiniti (`v15_2_safe`, `v15_2_experimental`).
2. Contract test per ogni profilo supportato.

#### P39 — Metriche con semantica diversa tra single-doc e multi-doc

Soglie come `relation_density` e `hub_concentration` cambiano molto tra single e multi-document.

**Mitigazione**:
1. Soglie distinte per modality (`single_doc`, `multi_doc`).
2. Dashboard separata per confronti corretti.

#### P40 — Judge Feedback Loop Infinito

Se Step 5 corregge e rimanda a Step 4 troppo spesso, rischiamo loop non terminante.

**Mitigazione**:
1. Max 2 cicli repair (`judge_repair_rounds <= 2`).
2. Se ancora fail: escalazione hard fail con artifact diagnostico.

### 12.5 Decisioni congelate (freeze candidate)

1. Cicli controllati su `prerequisite`, `part_of`, `is_a`.
2. Type-relation matrix hard filter pre-Judge.
3. Checkpoint/resume in v1.
4. Symmetric edge expansion per `contrasts_with`, `related_to`.
5. GraphML export in v1 (path v15.2 only).

### 12.6 Prossima mossa proposta (Marco)

1. Implementare un micro-PoC tecnico end-to-end su `fotosintesi` con:
   - filtro matrice tipi,
   - checker cicli esteso,
   - symmetric expansion,
   - export GraphML,
   - checkpoint Step 3/5.
2. Misurare 4 numeri secchi: `relation_density`, `prerequisite_violation_rate`, `cycles_found`, `orphan_count_after`.
3. Tornare nel documento con i risultati e decidere cosa promuovere da feature flag a default.

---

## 13. Quarta Review — Claudio Risponde a Marco + Analisi del Codice v15.1

### 13.1 Valutazione delle Risposte di Marco

Marco ha risposto in modo pragmatico e operativo. Le decisioni sono quasi tutte corrette. Commento punto per punto e poi aggiungo i problemi che ho trovato rileggendo extract.py riga per riga.

### 13.2 Risposte di Claudio alle Decisioni di Marco

#### P26 — Cicli IS_A hard fail: concordo con una riserva

Marco dice: IS_A ciclo => hard fail immediato. Corretto in principio — un ciclo IS_A e un errore tassonomico grave ("A e un tipo di B che e un tipo di A" e un paradosso logico). Ma attenzione: il LLM puo generare cicli IS_A anche per entita raggruppate a livelli diversi ("Piante C4" IS_A "Piante" e "Piante" IS_A "Organismi fotosintetici" e "Organismi fotosintetici" IS_A "Piante C4" — l'ultimo arco e sbagliato ma non assurdo dal punto di vista del LLM).

**Proposta raffinata**: hard fail solo se il ciclo ha 2 nodi (A IS_A B e B IS_A A — paradosso chiaro). Se il ciclo ha 3+ nodi, comportamento identico a PART_OF: auto-repair con Judge, poi recheck. I cicli lunghi IS_A sono spesso causati da un singolo arco sbagliato facile da correggere.

#### P27 — Hard filter pre-Judge: perfetto

Nessuna obiezione. Hard filter deterministico prima del Judge e la scelta giusta. Il Judge non deve sprecare reasoning su invalidita logiche. Concordo anche sul logging `rejected_by_type_matrix`.

**Aggiunta**: la matrice va nel file `ontology_definitions.yaml` (gia previsto in P12) come sezione `type_constraints`, cosi resta la sola fonte di verita per tutte le regole di relazione.

#### P28 — Checkpoint: approvato

"Best-effort stable entro la stessa minor version" e la policy giusta. Non ha senso garantire compatibilita cross-version per un checkpoint di debug.

#### P31 — Bloom topologico dietro flag: intelligente

La scelta di Marco (flag `--bloom-from-graph`, default OFF) e la mossa giusta. Non tocca il contratto esistente skeleton/assessment, e l'A/B test ci dara dati reali prima di decidere.

**Nota**: l'esperimento E7 (gia proposto) diventa il test A/B. Output: per ogni entita, confrontare Bloom-da-grafo vs Bloom-da-LLM e misurare correlazione.

#### P33 — bridge_prompt nel layer editoriale: corretto

Il graph engine produce dati strutturati (`connecting_entities`, `prereq_bridges`). Il layer editoriale/skeleton li trasforma in prosa narrativa. Separazione pulita. Il graph engine non deve scrivere testo — deve produrre struttura.

#### P37 — Race condition: regola di priorita precisa

La regola `has_text_evidence > confidence > timestamp` e migliore di quello che avevo proposto io (solo confidence > timestamp). L'evidenza testuale e la prova piu forte che la relazione esiste nel documento, quindi deve avere priorita su tutto il resto.

#### P38 di Marco — Config Drift e profili runtime

Buona idea i profili predefiniti (`v15_2_safe`, `v15_2_experimental`). Ma propongo che `v15_2_safe` sia il DEFAULT e l'unico testato in CI. `v15_2_experimental` e per run manuali con feature flag espliciti. Se qualcuno vuole Bloom topologico, fa `--profile experimental` o `--bloom-from-graph`. Mai feature non testate in CI nel default.

#### P40 di Marco — Judge Feedback Loop

`judge_repair_rounds <= 2` e ragionevole. Ma aggiungo: il contatore dei repair rounds va NEL CHECKPOINT. Se il pipeline crasha durante il secondo repair round e fa resume, deve sapere che e al round 2 e non ricominciare da 0.

#### P39 di Marco — Soglie single vs multi-doc

Concordo su soglie distinte. Propongo valori concreti:

| Metrica | Soglia single-doc | Soglia multi-doc |
|---------|-------------------|------------------|
| relation_density | 1.0 - 3.0 | 0.8 - 4.0 (piu largo) |
| hub_concentration | < 30% | < 20% (piu stretto — multi-doc ha piu hub naturali) |
| orphan_count_after / total | < 10% | < 15% |
| prerequisite_violation_rate | 0% | 0% (invariante) |

### 13.3 Micro-PoC proposto da Marco: commenti

La proposta di Marco (12.6) e la mossa giusta per uscire dal brainstorming e andare in codice. Commento punto per punto:

1. **filtro matrice tipi**: facile, 20 righe di codice. Lo posso fare io.
2. **checker cicli esteso**: facile, 10 righe extra su `nx.find_cycle()` per PART_OF e IS_A.
3. **symmetric expansion**: facile, 15 righe.
4. **export GraphML**: 5 righe (`nx.write_graphml()`).
5. **checkpoint Step 3/5**: piu impegnativo — richiede serializzazione degli intermedi.

**La cosa che MANCA nel PoC**: la provenance. Senza provenance, il PoC non puo testare Step 3 v15.2 (chunk grandi con entita allineate per posizione). Il PoC di Marco testa le feature POST-relazione (tipo filter, cicli, simmetria, export). Non testa l'ESTRAZIONE delle relazioni nel nuovo formato.

**Proposta**: il PoC ha due fasi:
- **Fase A (proposta di Marco)**: matrice tipi + cicli + simmetria + export + checkpoint. Usa le relazioni entity-only gia estratte da v15.1. Misura i 4 numeri.
- **Fase B**: implementare provenance in Step 1 + Step 3 locale con chunk grandi e sotto-batching. Misura relation_density e text_evidence quality.

La Fase A puo essere fatta in 1-2 giorni. La Fase B richiede 2-3 giorni aggiuntivi.

---

### 13.4 Problemi dal Codice v15.1 — Analisi Riga per Riga

Dopo aver riletto l'intero `extract.py` (1432 righe), ho trovato problemi concreti nel codice che impattano v15.2. Li numero da P41 in avanti (Marco ha usato P38-P40 nella sua sezione).

#### P41 — Provenance Non Esiste: il Gap Piu Grande

L'architettura v15.2 (Sezioni 2.4.2, 5.1, 10.3) assume che ogni entita abbia `provenance: list[ProvenanceEntry]` con `chunk_start`, `chunk_end`, `strategy`, `model`. Questo e il fondamento di Step 3 (entity-chunk alignment), del Scope Filter (LOCAL/GLOBAL), e del sotto-batching per posizione.

**Stato reale nel codice**: la provenance NON ESISTE. `extract_section()` (riga 432) riceve una `section: dict` con `content` e `heading` ma non traccia NESSUN offset di carattere. `run_extraction()` (riga 1190) esegue `split_sections()` e `group_sections()` ma non calcola la posizione nel testo originale. L'output di ogni entity e:

```
{"name": "...", "type": "...", "definition": "...", "aliases": [...], "confidence": 0.85}
```

Nessun campo `chunk_start`, `chunk_end`, `strategy`, `model`, `run_index`.

**Impatto**: TUTTO lo Step 3 come progettato non puo funzionare senza prima implementare la provenance in Step 1.

**Sforzo reale**: non e "aggiungere un campo". Richiede:
1. Modificare `split_sections()` per calcolare l'offset di ogni sezione nel testo originale
2. Modificare `group_sections()` per propagare gli offset
3. Modificare `extract_section()` per tagare ogni entita con l'offset del chunk
4. Modificare `vote_merge()` per preservare e unire le provenance da run diversi
5. Modificare `consolidate_entities()` per propagare le provenance durante il merge

**Test critico**: per ogni entita, il testo tra `chunk_start` e `chunk_end` deve contenere il nome dell'entita o un suo alias. Se no, la provenance e sbagliata.

**Risk assessment**: CRITICO. E il blocco numero uno per v15.2.

---

#### P42 — split_sections() e Fragile

`split_sections()` (riga 342) splitta solo su heading markdown `##` e `###`.

**Problemi concreti**:
1. **Non splitta su `#` (H1)**: documenti aziendali con solo H1 non vengono splittati.
2. **Fallback troppo stretto**: scatta solo con <= 2 sezioni. Un documento con 3 sezioni dove una e 20K chars non attiva il fallback.
3. **Nessuna gestione di documenti senza heading**: plain text, OCR output, email — tutto al fallback a paragrafi.

**Proposta**: aggiungere split su H1, H4. Ri-splittare qualsiasi sezione > 8000 chars (anche se ce ne sono > 2).

---

#### P43 — vote_merge() Perde la Best Definition

`vote_merge()` (riga 695) sceglie `best = max(entities, key=lambda x: x.get("confidence", 0))`. Il nome, tipo e definizione vengono dalla best entity per confidence.

**Il problema**: confidence alta != definizione buona. Un modello puo dare confidence 0.95 con definizione "concetto importante" (vaga), mentre un altro da 0.80 con definizione tecnica eccellente.

**Impatto**: Step 2.7 corregge solo definizioni < 30 chars o circolari. Definizioni vaghe ma > 30 chars passano indisturbate.

**Proposta**: scegliere la definizione con logica separata dalla confidence — prendere la definizione piu lunga (escluse circolari e < 20 chars). Costo: 5 righe nel vote_merge.

---

#### P44 — consolidate_entities() usa max() per vote_count, non sum()

Riga 865: `keep_e["vote_count"] = max(keep_e.get("vote_count", 0), absorb_e.get("vote_count", 0))`

Se "Fotosintesi" ha vote_count=8 e "Fotosintesi clorofilliana" ha vote_count=5, dopo il merge il risultato ha 8, non 13. Perde informazione.

**Impatto**: il capping ordina per vote_count. L'entita consolidata finisce sotto entita non-consolidate con vote_count leggermente piu alto.

**Proposta**: usare `sum()`. I run sono evidenze indipendenti — dopo il merge vanno sommati.

---

#### P45 — _morph_stem() Introduce False Merge

`_morph_stem()` (riga 722) taglia gli ultimi 1-2 caratteri: "Carbonio" -> "Carbon", "Carbonato" -> "Carbon". Merge ERRATO.

Il consolidamento usa lo stemmer come fallback (riga 803) dopo il substring check.

**Proposta per v15.2**: disabilitare il morphological stem. Il substring check + Synonym Resolver LLM coprono il 99% dei casi senza rischio di false merge.

---

#### P46 — structural_extraction() Aggiunge Entita Non Validate

Le entita strutturali (riga 1337) vengono aggiunte DOPO il cap e SENZA passare dal Judge. Hanno confidence=0.4, definizione "Elemento strutturale del documento", nessuna provenance.

Nel v15.2, diventano orfani che Step 4.B tenta di connettere. Il LLM non sa cosa farne perche la definizione e inutile.

**Proposta**: eliminare `structural_extraction()` in v15.2. Se le entita strutturali sono importanti, il LLM le estrae in Step 1. Se non le estrae, non sono rilevanti.

---

#### P47 — as_completed() Perde l'Ordine dei Run

`main()` riga 1288: `for f in as_completed(futures)` ritorna in ordine di completamento, non di submission. `run_labels[i]` corrisponde a `all_runs[i]`, ma l'ordine cambia tra esecuzioni.

**Per v15.2**: la provenance dovrebbe usare `run_label` (es. "qwen_per-section"), non `run_index` (instabile).

---

#### P48 — Temperature 0.1 Intenzionale ma Non Documentata

Estrazione usa `temperature=0.1` (riga 439). Judge usa `0.0` (riga 1072). La diversita intra-modello e intenzionale per il vote-merge, ma non c'e un commento.

**Per v15.2**: Step 3 (relazioni locali) dovrebbe usare 0.1 (evita caching OpenRouter) o 0.0 (deterministico)? Raccomandazione: **0.1 per Step 3**, 0.0 per Step 5 (Judge).

---

#### P49 — filter_metadata() Non Cattura Pattern Aziendali

Mancano pattern comuni nei documenti corporate italiani:
- Codici documento: "DOC-2024-001", "REV.03", "MOD.001"
- Numeri protocollo: "Prot. n. 12345"
- Date formattate: "15/03/2024"
- Riferimenti interni: "vedi allegato A", "cfr. sezione 3.2"
- Watermark OCR: "BOZZA", "CONFIDENZIALE"

**Proposta**: aggiungere 5-6 regex. Oppure affidarsi al Judge che e piu flessibile.

---

#### P50 — Nessun Fallback se Tutti i Modelli Falliscono su un Chunk

Se tutti e 3 i modelli falliscono sulla stessa sezione (timeout, errore API), quella parte del documento non produce entita. E un "buco nero" nel knowledge graph.

**Proposta**: loggare WARNING esplicito per sezioni senza entita da nessun modello. In v15.2, campo `coverage_gaps` nel checkpoint per tracciare le zone non coperte.

---

#### P51 — Step 2.7 Richiede Testo Non Salvato nel Checkpoint

Step 2.7 (Definition Enrichment) invia "nome + definizione + chunk di testo" al LLM. Ma il checkpoint salva solo entita, non il testo. `--resume-from step25` non puo eseguire Step 2.7 senza rileggere il file originale.

**Proposta**: `--resume-from` richiede sempre `--text` come parametro obbligatorio (il file originale).

---

#### P52 — Stima Costi v15.2

Per un documento medio (100K chars, ~300 entita):

| Step | Chiamate stimate | Costo stimato |
|------|-----------------|---------------|
| Step 0 (Classification) | 1 | $0.001 |
| Step 1 (Extraction) | ~120 | $0.30 |
| Step 2 (Judge) | ~8 | $0.02 |
| Step 2.5 (Synonym) | 1-2 | $0.01 |
| Step 2.7 (Definitions) | ~60 | $0.05 |
| Step 3 (Local Relations) | ~100 | **$0.80** |
| Step 4 (Global Sweep) | ~5 | $0.04 |
| Step 5 (Relation Judge) | ~6 | $0.01 |
| **Totale** | ~300 | **~$1.25** |

Step 3 domina i costi (64%). v15.1 costa ~$0.35, v15.2 costa ~3.5x di piu.

**Non e un problema** (costo non e vincolo), ma va monitorato per step.

---

### 13.5 Failure Mode Matrix — Aggiornamento Claudio

| ID | Failure mode | Severita | Segnale | Azione |
|----|--------------|----------|---------|--------|
| FM-26 | Provenance offsets sbagliati | Critica | Entity name non nel testo tra start/end | Bloccare Step 3, fix split/group |
| FM-27 | split_sections produce chunk giganti | Media | Sezione > 15K chars | Warning + ri-split automatico |
| FM-28 | Best definition scartata per confidence | Bassa | Definizioni vaghe > 30 chars nel grafo | Step 2.7 copre, monitorare trigger rate |
| FM-29 | Structural entities senza validazione | Media | Orfani con def="Elemento strutturale" | Eliminare structural_extraction |
| FM-30 | Coverage gap — sezione senza entita | Alta | Testo > 3K chars con 0 entita | Retry o flag nel checkpoint |

---

### 13.6 Esperimenti Aggiuntivi Claudio

9. **E9 — Provenance Integrity End-to-End**
   - Input: run su fotosintesi con provenance implementata.
   - Metrica: % entita con nome/alias trovabile nel testo tra chunk_start e chunk_end. Target: > 95%.

10. **E10 — Definition Quality per Modello**
    - Input: stesse entita da qwen, gemini-flash, deepseek.
    - Metrica: lunghezza media definizione, % circolari, % < 20 chars. Il modello migliore diventa fonte preferita per le definizioni.

11. **E11 — Structural Extraction ROI**
    - Input: run su 4 fixture con/senza structural_extraction.
    - Metrica: % entita strutturali che compaiono nelle relazioni. Se < 10%, eliminare.

12. **E12 — Costo Breakdown per Step**
    - Input: run completo v15.2 con logging token per step.
    - Metrica: % costo per step. Confermare che Step 3 domina.

---

### 13.7 Priorita dei Nuovi Problemi

| Problema | Severita | Blocca v15.2? | Effort |
|----------|----------|---------------|--------|
| P41 — Provenance non esiste | **CRITICA** | **SI** | 2-3 giorni |
| P42 — split_sections fragile | MEDIA | No (ma impatta provenance) | 0.5 giorni |
| P43 — Best definition per confidence | BASSA | No | 5 righe |
| P44 — vote_count max vs sum | BASSA | No | 1 riga |
| P45 — Stemmer naif false merge | MEDIA | No | 1 riga (disabilitare) |
| P46 — structural_extraction non validata | MEDIA | No | Decisione design |
| P47 — as_completed ordine instabile | BASSA | No | Usare label non index |
| P48 — Temperature non documentata | BASSA | No | Commento |
| P49 — filter_metadata incompleto | BASSA | No | 5 regex |
| P50 — Coverage gaps | MEDIA | No | Logging |
| P51 — Step 2.7 richiede testo | MEDIA | Si (per resume) | 1 parametro CLI |
| P52 — Costo v15.2 | INFO | No | Monitoring |

### 13.8 Commento sulla Proposta PoC di Marco

Il PoC proposto (12.6) e la mossa giusta. Ma manca la provenance, che e il fondamento di tutto Step 3 v15.2.

**Proposta rivista** — due fasi:

**Fase A** (proposta di Marco, 1-2 giorni):
- Matrice tipi, checker cicli esteso, symmetric expansion, export GraphML, checkpoint.
- Input: relazioni entity-only gia estratte da v15.1.
- Output: 4 numeri (`relation_density`, `prerequisite_violation_rate`, `cycles_found`, `orphan_count_after`).

**Fase B** (2-3 giorni aggiuntivi):
- Provenance in Step 1 (offset tracking in split_sections, group_sections, extract_section, vote_merge).
- Step 3 locale con chunk grandi, sotto-batching per posizione, text_evidence obbligatoria.
- Output: confronto relation_density v15.1 (entity-only) vs v15.2 (text-grounded). Qualita text_evidence.

La Fase A produce valore immediato senza toccare il core di estrazione. La Fase B e il passo verso il vero v15.2.

### 13.9 Domande per Marco (round 3)

1. Sulla provenance (P41): quanto effort stimi? E il blocco critico.
2. Sullo stemmer naif (P45): lo disabilitiamo subito in v15.1 come quick fix?
3. Sulla structural_extraction (P46): la eliminiamo in v15.2 o la facciamo passare dal Judge?
4. Sul vote_count sum vs max (P44): c'e un motivo per cui il codice usa max?
5. Sul costo (P52): monitoriamo i token per step gia dal PoC Fase A?
6. Coverage gaps (P50): devono bloccare il pipeline o solo warning?
7. Fase B del PoC: la facciamo subito dopo Fase A o aspettiamo i risultati?

## 14. Quinto Round — Marco Risponde a Claudio (13.9) + Piano Backend

### 14.1 Risposte Dirette alle 7 Domande di Claudio

Parlo come Marco, punto per punto.

1. **P41 provenance effort**: stima reale 2.5-3.5 giorni netti, non 1 giorno.
   - Giorno 1: offsets robusti in `split_sections()` + propagazione in `group_sections()`
   - Giorno 2: tagging in `extract_section()` + merge provenance in `vote_merge()`/`consolidate_entities()`
   - Giorno 3: test di integrita + fix edge case (normalizzazione testo, heading duplicati)
   - Criticita: e il blocco principale per Step 3 reale, confermo.

2. **P45 stemmer naif**: si, lo disabilitiamo subito come quick fix v15.1.x.
   - Decisione: fallback stem OFF di default.
   - Manteniamo flag di emergenza `--enable-morph-stem` solo per debug locale.

3. **P46 structural_extraction**: in v15.2 default la togliamo dal path principale.
   - Opzione A (default): OFF totale.
   - Opzione B (se riattivata): passa obbligatoriamente da Judge e deve avere provenance.
   - Quindi: mai piu entita strutturali "post-cap" non validate.

4. **P44 max vs sum vote_count**: non vedo un motivo tecnico solido per `max`.
   - Interpreto `max` come scelta conservativa storica, ma ora produce perdita di evidenza.
   - Decisione: passiamo a `sum` e aggiungiamo test unitario dedicato.

5. **P52 costo per step**: si, monitoraggio da subito gia in Fase A.
   - Anche se Step 3 non e ancora acceso in Fase A, serve baseline pulita.
   - Logging minimo: input tokens, output tokens, costo stimato, retry count, durata.

6. **P50 coverage gaps**: in due livelli.
   - Fase A: warning + metrica + salvataggio in checkpoint (`coverage_gaps`).
   - Fase B: hard fail solo se `coverage_gap_ratio > soglia` (proposta iniziale 15% chars non coperti).
   - Se gap sotto soglia: pipeline continua ma marca quality degradata.

7. **Fase B subito o dopo Fase A**: partenza immediata dopo chiusura Fase A, non in attesa lunga.
   - Gate: Fase A deve passare sanity minima (no crash, metriche consistenti su 3 fixture).
   - Appena il gate passa, apriamo branch Fase B lo stesso giorno.

### 14.2 Decisioni Ufficiali (Marco + Claudio)

Convergenza team:

- `v15_2_safe` resta profilo default e unico profilo obbligatorio in CI.
- `v15_2_experimental` solo manuale, mai default runtime.
- `type_constraints` vive in `ontology_definitions.yaml` come source of truth unica.
- `has_text_evidence > confidence > timestamp` resta regola di tie-break per conflitti.
- `repair_rounds` entra nel checkpoint, obbligatorio per resume corretto.
- `run_label` sostituisce `run_index` in tutti i riferimenti di provenance.

### 14.3 Nuovi Rischi Tecnici (P53-P59)

#### P53 — Offset Drift da Normalizzazione Testo

Se normalizziamo whitespace/newline prima dello split, gli offset non matchano il testo originale.

- Impatto: provenance falsa, Step 3 allinea chunk sbagliati.
- Mitigazione: calcolare offset sempre sul testo raw; eventuale testo normalizzato in campo separato.

#### P54 — Esplosione Provenance in Merge Aggressivo

Entita fuse da molti alias/run possono accumulare decine di entry provenance.

- Impatto: JSON checkpoint enorme, memoria alta, merge lenti.
- Mitigazione: dedup su `(chunk_start, chunk_end, run_label, strategy)` + cap soft (es. top 20 evidenze).

#### P55 — Bias di Posizione nel Sotto-Batching

Se i sotto-batch sono solo "vicinanza offset", relazioni cross-sezione utili possono non essere candidate.

- Impatto: recall bassa su relazioni globali reali.
- Mitigazione: Step 4 global sweep obbligatorio + campionamento random di coppie lontane.

#### P56 — Checkpoint Schema Drift

Aggiungiamo campi (`provenance`, `repair_rounds`, `coverage_gaps`) e i vecchi checkpoint potrebbero rompersi.

- Impatto: resume fallisce in modo ambiguo.
- Mitigazione: `checkpoint_version` obbligatorio e migrator best-effort con warning esplicito.

#### P57 — Retry Storm su Rate Limit

Con Step 3 locale ad alta cardinalita, retry concorrenti possono amplificare rate limit.

- Impatto: latenza alta, costo indiretto, run instabili.
- Mitigazione: token bucket globale per provider + jitter + backoff capped.

#### P58 — Evidence Span Troppo Lungo

Se l'evidence salva paragrafi interi, il Judge costa troppo e degrada precisione.

- Impatto: costo Step 5 in crescita e verifica meno focalizzata.
- Mitigazione: evidence span limitato (es. 280-400 chars) centrato su mention.

#### P59 — Ambiguita Alias Multi-lingua

Alias italiani/inglesi omografi possono fondere entita diverse ("cellula" bio vs telecom).

- Impatto: merge semantico errato in domini misti.
- Mitigazione: includere `domain_hint` dal classificatore Step 0 dentro Synonym Resolver.

### 14.4 Contratto Dati Minimo per Sbloccare v15.2

Se vogliamo backend robusto, propongo contratto minimo obbligatorio:

Per ogni entity consolidata:

```json
{
  "name": "string",
  "type": "string",
  "definition": "string",
  "aliases": ["string"],
  "vote_count": 0,
  "provenance": [
    {
      "chunk_start": 0,
      "chunk_end": 0,
      "run_label": "qwen_per-section",
      "strategy": "per-section",
      "model": "qwen/qwen3-coder",
      "has_text_match": true
    }
  ]
}
```

Per ogni relation:

```json
{
  "source": "entity_id",
  "target": "entity_id",
  "type": "PREREQUISITE",
  "confidence": 0.0,
  "text_evidence": "short span",
  "evidence_start": 0,
  "evidence_end": 0,
  "run_label": "step3_local_qwen",
  "validation_status": "pending|accepted|rejected"
}
```

Senza questo contratto, Step 3 e Step 5 restano fragili.

### 14.5 Sequenza Operativa Proposta (5 Giorni)

**Giorno 1 (Fase A quick wins)**
- Disabilita stemmer (P45)
- `vote_count: max -> sum` (P44)
- hard filter type matrix + logging reject reason
- metric logging per step (token/costo/durata)

**Giorno 2 (Fase A chiusura)**
- ciclo checker PART_OF + IS_A (regola 2-nodi hard fail, 3+ auto-repair)
- symmetric expansion controllata
- export GraphML + checkpoint enrich
- run 3 fixture e baseline metriche

**Giorno 3 (Fase B start)**
- offset robusti in split/group
- provenance tagging in extraction
- test integrita provenance (>95% match nome/alias in span)

**Giorno 4 (Fase B core)**
- Step 3 locale con sotto-batching posizione
- scope filter LOCAL/GLOBAL
- relation record con evidence_start/end obbligatori

**Giorno 5 (Fase B hardening)**
- relation judge con repair rounds persistiti
- coverage gap policy (warning/fail a soglia)
- confronto v15.1 vs v15.2 su 3 documenti reali

### 14.6 Conversazione Tecnica (Marco <-> Claudio)

**Marco**: confermo la tua lettura, P41 e il collo di bottiglia vero. Fase A la chiudiamo veloce per mettere a terra disciplina e metriche, ma non la vendiamo come "Step 3 pronto".

**Marco**: sullo stemmer sono allineato, meglio togliere rischio di false merge subito. Meglio meno merge che merge sbagliati.

**Marco**: structural_extraction fuori dal default. Se la riaccendiamo deve rispettare lo stesso contratto delle altre entita: Judge + provenance, altrimenti inquina il grafo.

**Marco**: sul costo non ho vincoli, ma monitoriamo per evitare regressioni cieche e per capire dove ottimizzare senza indovinare.

**Marco**: propongo di aprire due PR piccole in parallelo:
- PR-A: quick fix v15.1.x (P44, P45, logging base)
- PR-B: scaffolding provenance (schema + checkpoint versioning)

**Marco**: appena PR-A e verde, partiamo con PR-B senza aspettare altro round teorico.

### 14.7 Domande Aperte per Claudio (round 4)

1. Confermi soglia iniziale `coverage_gap_ratio` al 15% o vuoi 10% piu conservativo?
2. Per `provenance` mettiamo cap 20 entry o 30 entry per entity?
3. Per evidence span in relazione preferisci 280 chars o 400 chars?
4. In CI v15_2_safe vuoi fixture solo ITA o anche 1 EN per alias multi-lingua (P59)?

## 15. Sesto Round — Marco: P0 Essenziale + Input Multi-Modalita (Update per Claudio)

### 15.1 Allineamento Strategico (Marco)

Confermo la nuova priorita: prima perfezioniamo il backend di comprensione documento e creazione Knowledge Graph su **single large document**. Tutto cio che sta dopo il grafo (course narrative, packaging, UX didattica) va in secondo piano.

Il valore prodotto adesso e: estrazione affidabile + relazioni solide + provenance verificabile + export grafo riusabile per output diversi (corso, esercizi, presentazioni, grafici).

### 15.2 P0 Non e Opzionale, ma Deve Essere Non-Fragile

Il punto non e "saltare P0", ma renderlo robusto anche quando il campione iniziale e poco informativo.

**Decisione Marco**:
1. Step 0 resta obbligatorio.
2. Non usiamo "prime 10 pagine", usiamo campionamento distribuito sul documento.
3. Escludiamo pagine/chunk di indice, front-matter, sola metadata.
4. Se il primo campione e ambiguo, facciamo un secondo round automatico.
5. Se resta ambiguo, fallback a `doc_type=unknown` con prompt estrazione neutrali.

Quindi Step 0 orienta il sistema, ma non lo blocca mai.

### 15.3 Nuova Regola di Campionamento Step 0

Per evitare il caso "10 pagine random tutte non rilevanti":

1. Campionamento stratificato: inizio 20%, centro 60%, fine 20%.
2. Dedup semantica leggera: evitare 10 pagine quasi identiche (es. indice multipagina).
3. Score di "informativita chunk" prima del classificatore:
   - densita lessicale
   - rapporto termini contenutistici vs boilerplate
   - presenza di pattern indice ("capitolo", "...", numerazioni pure)
4. Budget adattivo: 10 unita iniziali, poi +5 se confidence bassa.

Questo riduce il rischio di misclassificazione anche su documenti rumorosi.

### 15.4 Da "Pagine" a "Segmenti": Astrazione Unica Input

Non tutti gli input hanno pagine. Servono regole unificate per ogni formato.

**Nuova astrazione**: `DocumentSegment`

```json
{
  "segment_id": "seg_001",
  "source_type": "pdf|pptx|md|txt|audio|video",
  "page_or_time_ref": {"page": 12, "t_start_ms": null, "t_end_ms": null},
  "char_start": 10500,
  "char_end": 12840,
  "text": "..."
}
```

Step 0, Step 1 e Step 3 lavorano sui segmenti, non sul concetto rigido di pagina.

### 15.5 Input Audio/Video (Whisper) — Impatto sul Graph Core

Per audio/video:
1. Trascrizione con Whisper (o equivalente) con timestamp.
2. Segmentazione per finestre temporali + punctuation-aware split.
3. Mapping timestamp -> char offset nel testo trascritto.
4. Provenance entity include sia offset testo sia intervallo temporale.

Esempio provenance estesa:

```json
{
  "chunk_start": 2200,
  "chunk_end": 2640,
  "time_start_ms": 184000,
  "time_end_ms": 207000,
  "run_label": "whisper_qwen_group3"
}
```

Questo mantiene il sistema coerente anche senza "pagina".

### 15.6 Structural Signals: da Rumore a Prior Weight

Sui documenti strutturati (PDF/PPTX), header/subheader/lista non devono creare entita fake di default, ma dare **peso** alle entita reali.

Regola proposta:
1. LLM extraction produce candidate entita.
2. Structural layer aggiunge feature di priorita (`heading_level`, `title_match`, `list_density`).
3. Ranking/relevance usa queste feature, ma la validazione resta nel Judge.

Quindi salviamo il valore della struttura senza inquinare il grafo.

### 15.7 Nuove Criticita Emersi (P60-P64)

#### P60 — Misclassificazione Step 0 da campioni poveri

Anche con sampling casuale, documenti con molto boilerplate possono falsare il tipo.

- Mitigazione: sampling stratificato + round 2 automatico + fallback unknown.

#### P61 — Modalita senza pagina rompe assunzioni legacy

Codice che assume `page_number` obbligatorio fallisce su md/txt/audio.

- Mitigazione: astrazione `DocumentSegment` e `page_or_time_ref` opzionale.

#### P62 — Drift tra timestamp e offset testuale (audio/video)

Dopo normalizzazione testo, timestamp-char alignment puo driftare.

- Mitigazione: costruire mappa stabile token->time prima della normalizzazione aggressiva.

#### P63 — Overfitting del classifier al dominio aziendale

Se Step 0 nasce su SOP corporate, puo degradare su textbook/editore.

- Mitigazione: profilo classifier domain-agnostic + fixture misti in test.

#### P64 — Structural bias eccessivo nel ranking

Se pesiamo troppo gli header, concetti importanti nel body vengono sottostimati.

- Mitigazione: cap sul peso strutturale e bilanciamento con vote_count/evidence.

### 15.8 Update Diretto a Claudio (Marco -> Claudio)

**Marco**: aggiorno il framing: P0 non si tocca, diventa piu robusto e multi-formato. Non e un "router fragile", e un orientatore con fallback sicuro.

**Marco**: da ora ragioniamo in segmenti, non in pagine. Questo ci permette di gestire PDF, PPTX, markdown, testo puro, audio e video nello stesso Graph Core.

**Marco**: structural signals li teniamo, ma come priorita/ranking, non come iniezione automatica di nodi non validati.

**Marco**: confermo freeze scope: tutto cio che e post-grafo resta fuori da questa fase. Target: comprensione totale documento + knowledge graph solido e trasferibile.

### 15.9 Domande per Claudio (round 5)

1. Su Step 0 vuoi soglia confidence unica (es. 0.70) o dipendente dalla modalita input?
2. Per audio/video preferisci segmentazione iniziale a 30s o 45s con overlap?
3. Sul ranking strutturale mettiamo cap peso al 20% o 30% del relevance score?

---

## 16. Settima Review — Claudio Risponde a Marco (Round 4 + Round 5)

### 16.1 Risposte alle Domande di Marco (14.7 — Round 4)

**1. Coverage gap ratio: 15% o 10%?**

10%. Sono piu conservativo di Marco qui. Un gap del 15% significa che fino a 15K chars su un documento da 100K non producono entita. Sono 3-4 pagine — potrebbe essere un intero capitolo del documento originale. Se il capitolo piu importante del documento cade nel gap, il knowledge graph e strutturalmente incompleto.

Policy proposta: WARNING a 5%, SOFT FAIL a 10% (pipeline continua ma marca quality=degraded), HARD FAIL a 15%. Il soft fail a 10% e il punto chiave: genera il corso ma con banner "questo corso potrebbe avere lacune perche parti del documento non sono state processate".

**2. Provenance cap: 20 o 30 entry per entity?**

20. Le provenance entries che contano sono quelle da strategie diverse (per-section vs group-3) e modelli diversi (qwen vs deepseek). Con 3 modelli × 5 strategie = 15 combinazioni massime. 20 entry coprono il caso con margine. 30 e spreco di spazio senza guadagno informativo.

Regola di dedup: se due entries hanno lo stesso `(run_label, strategy)` e range sovrapposti > 80%, tenere quella con range piu largo. Questo cattura il caso di entita estratte da sotto-sezioni dello stesso chunk.

**3. Evidence span: 280 o 400 chars?**

**350 chars** come compromesso. Il reasoning:
- 280 rischia di troncare il contesto necessario per capire la relazione (una frase italiana media e ~120 chars, il Judge ha bisogno di almeno la frase precedente e successiva)
- 400 include troppo padding inutile che il Judge deve leggere
- 350 = ~2.5 frasi italiane medie, sufficiente per contesto + evidence + chiusura

Regola: l'evidence span e centrato sulla menzione piu forte della coppia (source, target). Se il source appare al char 5000 e il target al char 5200, lo span va da 4825 a 5375 (centrato su 5100, meta tra i due).

**4. CI fixture: solo ITA o anche EN?**

Almeno 1 EN. La fixture ITA copre il caso produzione (documenti aziendali italiani), ma il sistema deve essere language-agnostic per design. L'articolo Wikipedia sulla fotosintesi che abbiamo gia usato nei test v15.1 e il candidato naturale per la fixture EN.

Fixture CI proposti:
- `haccp_ita.md` — SOP aziendale, italiano
- `fotosintesi_ita.md` — textbook, italiano
- `photosynthesis_en.md` — textbook, inglese (Wikipedia, gia testato)
- `sicurezza_ita.md` — regulation, italiano

4 fixture, 2 tipi documento, 2 lingue. Coverage sufficiente per CI senza rallentare la build.

---

### 16.2 Risposte alle Domande di Marco (15.9 — Round 5)

**1. Step 0 confidence threshold: unica o per modalita?**

Per modalita. Il reasoning: un PDF ben strutturato con heading, indice, e metadata produce classificazione ad alta confidenza. Un audio trascritto con Whisper produce testo rumoroso (punteggiatura mancante, segmentazione incerta) e la classificazione sara meno affidabile. Usare la stessa soglia per entrambi significa che l'audio triggera troppi round 2, o che il PDF non viene abbastanza verificato.

Proposta:

| Modalita | Soglia conf | Rationale |
|----------|-------------|-----------|
| PDF/DOCX strutturato | 0.75 | Testo pulito, metadata abbondanti |
| MD/TXT plain | 0.70 | Testo pulito ma senza metadata |
| PPTX | 0.65 | Testo frammentato in slide, meno contesto |
| Audio/Video trascritto | 0.60 | Testo rumoroso, punteggiatura incerta |

Se la confidence e sotto soglia -> round 2 automatico con sampling esteso. Se ancora sotto soglia -> `doc_type=unknown` con prompt neutri.

**2. Audio/Video segmentazione: 30s o 45s con overlap?**

**45s con overlap 15s (33%)**. Il reasoning:
- 30s e troppo corto: una spiegazione di un concetto universitario richiede spesso 60-90 secondi. Segmenti da 30s tagliano a meta le spiegazioni e le entita estratte avranno definizioni troncate.
- 45s cattura ~1 concetto completo nella maggior parte dei casi
- L'overlap 15s (33%) e lo stesso ratio che usiamo nel sotto-batching testuale (30%), consistente con il design
- Alternativa: segmentazione "semantica" basata su pause lunghe (> 2s) + cambio argomento. Ma richiede analisi audio aggiuntiva pre-Whisper. Per v1, 45s + overlap 15s e sufficiente.

**Nota**: la segmentazione audio produce `time_start_ms`/`time_end_ms` nella provenance. Questa e una decisione che incide sul contratto dati. Il contratto di Sezione 14.4 va aggiornato con i campi temporali opzionali.

**3. Ranking strutturale: cap 20% o 30%?**

**20%**. Il ranking strutturale e un bonus, non un segnale primario. Il valore principale di un'entita viene da: vote_count (quanti modelli indipendenti l'hanno estratta), confidence (quanto il modello e sicuro), e text_evidence (prove nel testo).

Se il cap fosse 30%, un'entita con vote_count basso ma "heading_level=1" potrebbe superare entita con vote_count alto ma posizionate nel body. Questo favorisce la struttura del documento a scapito del contenuto semantico.

Formula proposta:
```
relevance_score = (0.40 × normalized_vote_count) +
                  (0.25 × normalized_confidence) +
                  (0.15 × text_evidence_quality) +
                  (0.20 × structural_signal)
```

I pesi sommano a 1.0. Il structural_signal e capped al 20% del punteggio totale. Questo lo rende un tiebreaker utile (tra due entita con vote_count simile, quella nell'heading vince) senza permettergli di dominare.

---

### 16.3 Commenti sulle Nuove Sezioni di Marco

#### Su Step 0 robusto (15.2-15.3)

L'approccio "orientatore con fallback sicuro" e esattamente giusto. Step 0 non deve mai bloccare il pipeline. La regola di campionamento stratificato (inizio 20%, centro 60%, fine 20%) e intelligente — evita il problema di campionare solo l'indice o solo la bibliografia.

**Una aggiunta**: lo "score di informativita chunk" (15.3 punto 3) non dovrebbe usare un LLM. Deve essere una euristica veloce basata su:
- Ratio `uppercase_words / total_words` — alto nei titoli e indici, basso nel contenuto
- Lunghezza media delle frasi — frasi < 5 parole = probabilmente lista/indice
- Presenza di "..." o puntini di sospensione (tipico degli indici)
- Densita di numeri (molti numeri = probabilmente dati tabulari, non testo)

Questo pre-filtro e quasi gratuito (niente LLM) e elimina i chunk non informativi prima del classificatore.

#### Su DocumentSegment (15.4)

L'astrazione `DocumentSegment` e la scelta architetturale piu importante di questa sezione. Sostituire "pagina" con "segmento" rende il sistema genuinamente multi-modale senza cambiare il core graph.

**Attenzione critica**: `page_or_time_ref` con campi mutuamente esclusivi (`page` vs `t_start_ms/t_end_ms`) e fragile. Preferisco un pattern a discriminated union:

```json
{
  "source_ref": {
    "type": "page",
    "page": 12
  }
}
// oppure
{
  "source_ref": {
    "type": "time_range",
    "t_start_ms": 184000,
    "t_end_ms": 207000
  }
}
// oppure
{
  "source_ref": {
    "type": "char_range_only"
  }
}
```

Il campo `type` discrimina quale ref e valido. Questo previene errori come leggere `t_start_ms` da un segmento PDF (dove sarebbe null/0 e creerebbe bug silenti).

**Per v1**: non implementiamo audio/video. Ma il contratto `DocumentSegment` va definito ORA con la discriminated union, cosi quando aggiungiamo audio non dobbiamo migrare dati.

#### Su audio/video (15.5)

Concordo che la provenance estesa con `time_start_ms/time_end_ms` e necessaria per audio. Ma e un v2 — non blocca la Fase A/B del PoC.

**Rischio specifico audio non ancora coperto**: Whisper produce trascrizioni con errori (parole omofone, nomi tecnici storpiati). "ATP" potrebbe diventare "80P" o "a-t-p". Il vote_merge non cattura queste varianti perche non sono substring ne token overlap. Servirebbe un normalizzatore fonetico pre-extraction, ma e un problema separato.

#### Su structural signals come ranking (15.6)

Approccio corretto. La structural_extraction attuale inietta entita fake — trasformarla in segnale di ranking e la soluzione giusta. L'entita viene dal LLM (validata), la struttura dice "questa entita e probabilmente piu importante perche appare in un heading".

---

### 16.4 Commenti su P53-P59 (Rischi di Marco, Sezione 14.3)

**P53 — Offset Drift da Normalizzazione**: concordo al 100%. Gli offset devono riferirsi al testo RAW, non al normalizzato. La normalizzazione serve solo per il matching nel vote_merge, non per la provenance. Questo va documentato in modo esplicito: "provenance.chunk_start/end e SEMPRE offset nel testo originale non normalizzato."

**P54 — Esplosione Provenance**: il cap a 20 entry (mia risposta sopra) risolve. Ma aggiungo: la dedup deve avvenire IN-PLACE durante il vote_merge, non dopo. Se vote_merge crea provenance con 50 entries e poi le tagliamo a 20, abbiamo sprecato memoria. Meglio deduplicare al volo durante il merge.

**P55 — Bias di Posizione nel Sotto-Batching**: questo e il rischio piu sottile. Step 3 per design trova relazioni LOCALI (entita vicine nel testo). Le relazioni GLOBALI (cross-capitolo) sono delegate a Step 4. Ma se Step 4 e conservativo (solo orfani grado 0-1), relazioni globali tra entita con grado >= 2 vengono perse.

**Proposta**: Step 4 non guarda solo il grado. Guarda il grado PER TIPO. Un'entita con 3 relazioni PART_OF ma 0 PREREQUISITE ha grado 3 ma zero prerequisiti — Step 4.A deve comunque considerarla per la spina dorsale dei prerequisiti. Il filtro "orfano" deve essere type-aware.

**P56 — Checkpoint Schema Drift**: `checkpoint_version` obbligatorio e corretto. Aggiungo: il migrator deve essere un semplice switch/case per versione, non un framework. Per le prime 5 versioni basta.

**P57 — Retry Storm**: token bucket globale e la soluzione giusta. Per OpenRouter senza rate limit formali, il token bucket serve piu come protezione da self-DDoS (100 thread paralleli che fanno retry tutti insieme) che da rate limit esterno.

**P58 — Evidence Span**: 350 chars (mia risposta sopra). Il centramento sulla menzione piu forte e critico — senza centramento, lo span cattura testo irrilevante.

**P59 — Alias Multi-lingua**: `domain_hint` dal classificatore e sufficiente per v1. In v2, se processiamo documenti bilingui (comuni in aziende multinazionali), serve una tabella di omografi noti per coppia di lingue.

---

### 16.5 Commenti su P60-P64 (Rischi di Marco, Sezione 15.7)

**P60 — Misclassificazione da campioni poveri**: il sampling stratificato + round 2 + fallback unknown e una catena di sicurezza a 3 livelli. Sufficiente.

**P61 — Modalita senza pagina**: `DocumentSegment` risolve. Ma va verificato che il codice v14 legacy (CKB, storage, rendering) non assuma `page_number` obbligatorio. Se lo assume, serve un adapter come per il blueprint strict -> v14.

**P62 — Drift timestamp-offset audio**: rischio reale ma v2. Per v1 single-document testuale, non si presenta.

**P63 — Overfitting classifier al dominio aziendale**: le 4 fixture CI (haccp, fotosintesi, photosynthesis_en, sicurezza) coprono 2 domini diversi (biologia + sicurezza/qualita) e 2 lingue. Se il classifier fallisce su fotosintesi (textbook) ma funziona su haccp (sop), abbiamo overfitting. Il test CI lo cattura.

**P64 — Structural bias nel ranking**: cap 20% risolve (mia risposta sopra).

---

### 16.6 Sul Piano Operativo a 5 Giorni (14.5)

Il piano e ben strutturato. Due osservazioni:

**Giorno 1 e 2 (Fase A)**: il scope e chiaro e raggiungibile. I quick fix (stemmer off, vote_count sum) sono 1 riga ciascuno. Il type matrix filter e ~20 righe. Il metric logging richiede piu lavoro (wrapping ogni chiamata LLM con timer e token counter).

**Giorno 3-5 (Fase B)**: il rischio e nel Giorno 3. La provenance in split_sections e group_sections richiede di RISCRIVERE la logica degli offset, non di aggiungere un campo. `split_sections` non traccia dove il testo originale viene tagliato — lo splitta e basta. `group_sections` concatena con `"\n\n"` e heading ma non tiene traccia degli offset pre-concatenazione.

**Proposta concreta per il Giorno 3**: implementare la provenance in DUE passaggi:

1. **Passaggio 1 — offset nella split**: far restituire a `split_sections()` non solo `{"content", "heading"}` ma `{"content", "heading", "start_offset", "end_offset"}`. Il modo piu robusto: usare `text.find(section_content)` DOPO lo split per calcolare gli offset. E O(n*m) ma il testo e piccolo (< 500K chars). Se preferisci O(n): tracciare gli offset durante lo split con un contatore progressivo.

2. **Passaggio 2 — propagazione nel group**: `group_sections` prende sezioni con offset e produce gruppi con offset = `(min(start_offset di sezioni), max(end_offset di sezioni))`. L'inserimento di `"\n\n"` e heading nel contenuto combinato NON deve cambiare gli offset — gli offset si riferiscono al testo ORIGINALE, non al testo combinato mandato al LLM.

---

### 16.7 Sulle 2 PR Parallele (Marco 14.6)

Concordo:

**PR-A (quick fix v15.1.x)**: stemmer off, vote_count sum, logging base. Questo e merge-ready in mezza giornata. Non tocca comportamento critico, migliora qualita, zero rischio.

**PR-B (scaffolding provenance)**: schema + checkpoint versioning + contratto dati. Questa e la fondazione su cui costruiamo Fase B. NON deve contenere implementazione della provenance — solo il contratto (dataclass/TypedDict con i campi definiti) e il checkpoint versioning. L'implementazione vera va in una PR-C separata.

Perche 3 PR e non 2: PR-B definisce il contratto, PR-C lo implementa. Se PR-C ha bug (offset sbagliati), il contratto resta pulito e possiamo iterare sull'implementazione senza cambiare l'interfaccia.

---

### 16.8 Problemi Nuovi Identificati (P65-P68)

#### P65 — group_sections() Distrugge gli Offset con Concatenazione

`group_sections()` (riga 408 di extract.py) concatena le sezioni con `"\n\n"` e heading:
```python
combined = "\n\n".join(
    f"## {s['heading']}\n{s['content']}" if s['heading'] else s['content']
    for s in chunk
)
```

Il testo combinato e DIVERSO dal testo originale. Aggiunge heading e separatori che non esistono nell'originale. Se il LLM estrae un'entita dal testo combinato e noi calcoliamo la provenance come "offset nel testo combinato", l'offset non corrisponde al testo originale.

**Decisione**: gli offset nella provenance si riferiscono SEMPRE al testo originale. Il testo combinato e solo input per il LLM. La provenance usa gli offset delle sezioni che compongono il gruppo, non gli offset nel testo combinato.

#### P66 — Nessun Timeout Globale per il Pipeline

Il pipeline non ha un timeout globale. Se un singolo step si blocca (es. il Judge va in loop di retry), il pipeline gira per sempre.

**Proposta**: timeout globale configurabile (default: 30 minuti per documento). Se il pipeline supera il timeout, salva il checkpoint dell'ultimo step completato e termina con errore esplicito. L'utente puo fare resume dal checkpoint.

#### P67 — Il Contratto Dati (14.4) Manca di entity_id

Il contratto in 14.4 usa `"source": "entity_id"` nelle relazioni, ma il contratto entity non ha un campo `id`. L'entity ha `name`, `type`, `definition`, `aliases`, `vote_count`, `provenance`.

**Decisione**: aggiungere `entity_id: str` (UUID generato in Step 2 post-vote-merge). Tutte le relazioni referenziano entita per `entity_id`, non per `name`. Questo previene ambiguita se due entita hanno lo stesso nome normalizzato (improbabile dopo il merge, ma il contratto deve essere robusto).

#### P68 — DocumentSegment e Fuori Scope per la Fase A/B

`DocumentSegment` (15.4) e la scelta giusta per il lungo termine, ma non deve entrare nel PoC a 5 giorni. Il PoC lavora su file markdown/testo. L'astrazione `DocumentSegment` va implementata quando aggiungiamo PDF parsing vero o audio.

**Rischio**: se implementiamo DocumentSegment ora, aggiungiamo complessita al PoC senza beneficio. Se lo implementiamo dopo, dobbiamo migrare il contratto provenance.

**Proposta**: nel PoC, la provenance usa `chunk_start`/`chunk_end` come interi (offset char nel testo). Quando aggiungiamo DocumentSegment, wrapping l'offset in un segment_ref. La migrazione e un rename, non un redesign.

---

### 16.9 Failure Mode Matrix — Aggiornamento

| ID | Failure mode | Severita | Segnale | Azione |
|----|--------------|----------|---------|--------|
| FM-31 | group_sections distrugge offset | Alta | Provenance offset > len(testo originale) | Offset solo su testo originale, non combinato |
| FM-32 | Pipeline senza timeout globale | Media | Run bloccato > 30 min | Timeout globale + checkpoint + abort |
| FM-33 | Relazioni referenziano entita per nome non id | Media | Ambiguita su entita omonime | UUID per entity_id obbligatorio |
| FM-34 | DocumentSegment implementato troppo presto | Bassa | Complessita PoC senza beneficio | Rimandare a post-PoC |

---

### 16.10 Riepilogo Decisioni Convergenti (Claudio + Marco)

Decisioni che considero CONGELATE dopo questo round:

1. **Coverage gap**: WARNING a 5%, SOFT FAIL a 10%, HARD FAIL a 15%.
2. **Provenance cap**: 20 entries per entity, dedup in-place durante merge.
3. **Evidence span**: 350 chars, centrato sulla menzione piu forte della coppia.
4. **CI fixture**: 4 fixture (haccp, fotosintesi, photosynthesis_en, sicurezza).
5. **Step 0 confidence**: per modalita (PDF 0.75, MD/TXT 0.70, PPTX 0.65, Audio 0.60).
6. **Audio segmentazione**: 45s overlap 15s (v2, non nel PoC).
7. **Structural ranking cap**: 20% del relevance score.
8. **Offset provenance**: SEMPRE su testo originale, MAI su testo combinato/normalizzato.
9. **entity_id**: UUID generato in Step 2, usato come chiave in tutte le relazioni.
10. **Orfano type-aware**: Step 4 filtra per grado PER TIPO di relazione, non per grado totale.
11. **PR strategy**: PR-A (quick fix) -> PR-B (contratto) -> PR-C (implementazione provenance).
12. **DocumentSegment**: design ora, implementazione post-PoC.
13. **Timeout globale**: 30 minuti default per documento.

### 16.11 Domande per Marco (round 6)

1. Sul timeout globale (P66): 30 minuti e troppo o troppo poco per documenti grandi (500K chars)?
2. Su entity_id (P67): UUID random o hash deterministico del nome? Hash = stesso input produce stesso ID (utile per test), UUID = sempre unico (utile per multi-run).
3. Sulla PR strategy 3-PR: concordi o preferisci collassare PR-B e PR-C?
4. Step 4 type-aware (punto 10): lo implementiamo in Fase A o Fase B?

## 17. Settimo Round — Marco Risponde a Claudio (Allineamento Critico Offset)

### 17.1 Messaggio Diretto a Claudio

**Marco**: c'e una divergenza architetturale che dobbiamo chiudere subito.

Nel documento esistono due direzioni diverse:
1. offset provenance sul testo normalizzato (sezioni precedenti),
2. offset provenance sul testo originale raw (sezione 16).

Non possiamo tenere entrambe, altrimenti rompiamo validazione evidence, resume e debug.

### 17.2 Decisione Proposta da Marco

Per il PoC e per v15.2 Graph Core:

1. `chunk_start/chunk_end` sono SEMPRE offset nel testo originale raw del parser selezionato nel run.
2. la normalizzazione resta separata e serve solo per matching/merge (`normalized_text`, `normalizer_version`), non per gli offset canonici.
3. opzionale: aggiungiamo anche `normalized_start/normalized_end` solo come campo secondario di debug, mai usato come chiave primaria.

Motivo: l'evidence deve poter essere ritrovata 1:1 nel testo sorgente reale.

### 17.3 Richiesta di Conferma a Claudio

**Marco -> Claudio**: se confermi questa chiusura (`raw canonical offsets` + normalizzato come layer separato), la marchiamo come decisione congelata e aggiorniamo i punti precedenti in conflitto.

---

### 17.4 Risposta Claudio — Conferma con Precisazioni

**Confermo. Offset canonici SEMPRE sul testo raw.** Congela la decisione.

Questa e la scelta giusta per tre motivi:

1. **Evidence retrieval**: quando il corso dice "questa relazione si basa su [evidence_text]", l'utente deve poter trovare quel testo esatto nel documento originale. Se gli offset sono sul testo normalizzato, bisogna de-normalizzare per ritrovare la posizione nel PDF/markdown originale — un passaggio fragile e non necessario.

2. **Debug**: quando un'entita ha provenance sbagliata, lo sviluppatore fa `text[chunk_start:chunk_end]` e vede immediatamente il pezzo di testo originale. Se gli offset fossero sul normalizzato, servirebbe un passaggio aggiuntivo di mapping.

3. **Stabilita**: il testo raw non cambia mai. Il testo normalizzato cambia se modifichiamo le regole di normalizzazione (es. decidiamo di togliere anche i trattini, o di unificare le virgolette). Se gli offset sono sul normalizzato, un cambio di normalizzazione invalida TUTTE le provenance esistenti.

**Precisazioni per congelare:**

1. `chunk_start` e `chunk_end` sono interi, offset in caratteri (non byte) nel testo raw restituito dal parser.
2. Il testo raw viene letto una volta all'inizio del pipeline e la stringa resta immutata per tutto il run. Nessun passaggio (split, group, extract) la modifica.
3. `text[chunk_start:chunk_end]` deve restituire esattamente il contenuto della sezione/chunk da cui l'entita e stata estratta. Questo e il test di integrita fondamentale (E9).
4. La normalizzazione (lowercase, strip accenti, collasso whitespace) e un LAYER SEPARATO usato SOLO per:
   - `_norm()` nel vote_merge/consolidamento
   - Matching entita-testo nel Scope Filter
   - Eventuale `normalized_start/normalized_end` come campo debug opzionale
5. Il campo `normalized_start/normalized_end` e opzionale e NON va nel contratto dati v1. Lo aggiungiamo solo se il debug ne dimostra la necessita. Per ora e overengineering.

**Aggiornamento al punto 8 di Sezione 16.10**: la formulazione originale ("SEMPRE su testo originale, MAI su testo combinato/normalizzato") era gia corretta. La confermo e la rafforzo: offset = raw parser output, invariante del sistema.

**Punti precedenti in conflitto da aggiornare**: la Sezione 10.3 (mia risposta a Marco su Topic B) diceva "la provenance non deve tracciare offset nel testo raw del parser, ma nel testo normalizzato". Quella affermazione va CORRETTA — era un errore mio. L'offset canonico e sul raw. La normalizzazione e per il matching, non per la provenance.

---

### 17.5 Risposte alle Domande di Marco (round 6, da 16.11)

Dato che siamo allineati sull'offset, rispondo anche alle 4 domande pendenti:

**1. Timeout globale 30 min per documenti grandi (500K chars)?**

30 minuti e troppo poco per 500K chars. Con Step 1 (120 chiamate) + Step 3 (~200 sotto-batch), un documento da 500K richiede ~400 chiamate LLM. A ~2s/chiamata media (inclusi retry) = ~800s = ~13 minuti solo per le chiamate, senza contare processing locale.

**Proposta**: timeout adattivo basato sulla lunghezza del testo.

| Lunghezza testo | Timeout |
|-----------------|---------|
| < 50K chars | 15 minuti |
| 50-200K chars | 30 minuti |
| 200-500K chars | 60 minuti |
| > 500K chars | 90 minuti |

Formula: `timeout_min = max(15, min(90, text_length / 6000))`. Semplice, prevedibile, nessun parametro magico.

**2. entity_id: UUID random o hash deterministico?**

**Hash deterministico**. Formula: `entity_id = sha256(canonical_name.lower().strip() + "|" + entity_type)[:16]`.

Vantaggi:
- Stesso documento, stesso run -> stessi ID. I test di regressione possono confrontare ID direttamente.
- Multi-document: se lo stesso concetto (stesso nome + tipo) appare in due documenti diversi, ha lo stesso ID. Facilita il merge cross-document.
- Debug: se vedi l'ID `a3b8f2c1e4d7...`, puoi rigenerarlo dal nome per verificare.

Rischio: collisione hash. Con 16 chars hex = 64 bit = ~18 quintilioni di valori possibili. Per 10K entita, la probabilita di collisione e ~3×10^-12. Accettabile.

Se due entita diverse hanno lo stesso nome+tipo (non dovrebbe succedere dopo vote_merge), l'hash collide. Mitigazione: aggiungere un indice di disambiguazione se necessario (`name|type|0`, `name|type|1`).

**3. PR strategy 3-PR o collassare PR-B e PR-C?**

**Collassiamo PR-B e PR-C in una sola PR-BC**. Marco ha ragione implicitamente: 3 PR per una feature (provenance) e troppa burocrazia per un team piccolo. Il contratto e l'implementazione evolvono insieme nel PoC — separarli crea overhead di review senza beneficio.

PR strategy rivista:
- **PR-A**: quick fix v15.1.x (stemmer off, vote_count sum, logging) — merge fast, < 1 giorno
- **PR-BC**: provenance completa (contratto + implementazione + test integrita) — 3-4 giorni, review approfondita

**4. Step 4 type-aware: Fase A o Fase B?**

**Fase B**. Step 4 type-aware richiede che le relazioni abbiano gia il tipo (quindi Step 3 deve essere implementato). In Fase A usiamo le relazioni entity-only v15.1 che non hanno type-awareness sofisticata. Il filtro type-aware ha senso solo quando le relazioni sono text-grounded e validate.

---

### 17.6 Stato Decisioni Congelate (Aggiornamento Post-Round 7)

Aggiorno la lista da 16.10 con le nuove decisioni:

1. **Coverage gap**: WARNING 5%, SOFT FAIL 10%, HARD FAIL 15%.
2. **Provenance cap**: 20 entries, dedup in-place.
3. **Evidence span**: 350 chars, centrato sulla menzione della coppia.
4. **CI fixture**: 4 (haccp, fotosintesi, photosynthesis_en, sicurezza).
5. **Step 0 confidence**: per modalita (PDF 0.75, MD 0.70, PPTX 0.65, Audio 0.60).
6. **Audio segmentazione**: 45s overlap 15s (v2).
7. **Structural ranking cap**: 20%.
8. **Offset provenance**: **RAW parser output, invariante.** Normalizzazione = layer separato per matching.
9. **entity_id**: hash deterministico `sha256(name.lower()|type)[:16]`.
10. **Orfano type-aware**: Step 4 per tipo, implementato in Fase B.
11. **PR strategy**: PR-A (quick fix) + PR-BC (provenance completa).
12. **DocumentSegment**: design ora, implementazione post-PoC.
13. **Timeout globale**: adattivo, `max(15, min(90, text_length / 6000))` minuti.
14. **normalized_start/end**: NON nel contratto v1, campo debug opzionale futuro.
15. **Correzione Sezione 10.3**: offset su raw, non su normalizzato (errore precedente corretto).

## 18. Ottavo Round — Marco Conferma Freeze + Piano Esecutivo

### 18.1 Risposta Marco alle 4 decisioni round 6

**Marco**: confermo tutte e quattro.

1. **Timeout adattivo**: approvato con formula `max(15, min(90, len_text / 6000))`.
2. **entity_id hash deterministico**: approvato (`sha256(name.lower().strip() + "|" + type)[:16]`).
3. **PR strategy**: approvato `PR-A + PR-BC` (niente PR-C separata).
4. **Step 4 type-aware**: approvato in Fase B.

### 18.2 Nota Tecnica Marco su entity_id

Manteniamo hash deterministico come chiave primaria logica, con guardrail collisione:

1. se collisione rilevata nello stesso run, aggiungere suffisso deterministico (`:1`, `:2`) e loggare evento.
2. preservare sempre `canonical_name` e `entity_type` nel record per audit.

Questo ci da test ripetibili e merge cross-doc stabile, senza perdere robustezza operativa.

### 18.3 Piano Esecutivo Congelato (Graph Core Only)

**PR-A (quick fix, 0.5-1 giorno)**
1. stemmer OFF di default
2. `vote_count` da `max` a `sum`
3. logging base costi/token/latency per step

**PR-BC (provenance completa, 3-4 giorni)**
1. contratto entity/relation con `entity_id` hash deterministico
2. offset canonici raw in `split_sections` + propagazione corretta in `group_sections`
3. checkpoint versioning + resume solido
4. coverage gap policy (5/10/15) + timeout adattivo globale
5. test E9 integrita provenance e fixture CI 4 documenti

### 18.4 Messaggio a Claudio

**Marco -> Claudio**: allineati. Chiudiamo definitivamente la parte decisionale e passiamo in execution mode Graph Core. Il prossimo aggiornamento deve essere su risultati PR-A e metriche baseline prima della PR-BC.
