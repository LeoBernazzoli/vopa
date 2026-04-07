# Framework di Instructional Design per VOPA

> Deep research su come strutturare corsi che funzionano.
> Ogni framework: "ecco cosa dice" --> "ecco cosa deve fare il nostro sistema".
> Data: 2 marzo 2026

---

## Indice

1. [ADDIE Model](#1-addie-model)
2. [I 9 Eventi di Gagne](#2-i-9-eventi-di-gagné)
3. [First Principles di Merrill](#3-first-principles-di-merrill)
4. [Bloom's Taxonomy — Applicazione Pratica](#4-blooms-taxonomy--applicazione-pratica)
5. [Scaffolding e Sequencing](#5-scaffolding-e-sequencing)
6. [Constructive Alignment di Biggs](#6-constructive-alignment-di-biggs)
7. [Learning Objectives — Come scriverli](#7-learning-objectives--come-scriverli)
8. [Formati Didattici — Quando usarli](#8-formati-didattici--quando-usarli)
9. [Raccomandazioni per lo Structure Builder](#9-raccomandazioni-per-lo-structure-builder)
10. [Raccomandazioni per i Prompt del Content Generator](#10-raccomandazioni-per-i-prompt-del-content-generator)

---

## 1. ADDIE Model

### Cosa dice

ADDIE (Analyze, Design, Develop, Implement, Evaluate) e il framework piu usato nell'instructional design. Sviluppato alla Florida State University negli anni '70, definisce 5 fasi:

| Fase | Descrizione | Domanda chiave |
|------|------------|----------------|
| **Analyze** | Identificare il problema formativo, il pubblico, le conoscenze pregresse, il contesto | *Chi impara cosa e perche?* |
| **Design** | Definire obiettivi di apprendimento, struttura del corso, strategia didattica, assessment | *Come sara strutturato il percorso?* |
| **Develop** | Creare i contenuti, i materiali, le attivita, i quiz | *Come viene prodotto il materiale?* |
| **Implement** | Erogare il corso, formare i facilitatori, gestire la logistica | *Come viene consegnato?* |
| **Evaluate** | Valutare l'efficacia (formativa = durante, sommativa = alla fine) | *Ha funzionato?* |

### Perche funziona

- Forza un approccio sistematico: non si scrive contenuto senza prima aver analizzato il bisogno
- La valutazione formativa (presente in ogni fase) permette correzioni incrementali
- E iterativo: le fasi possono sovrapporsi e ripetersi

### Mapping su VOPA

| Fase ADDIE | Cosa fa VOPA oggi | Gap / Azione |
|------------|-------------------|--------------|
| **Analyze** | Il Knowledge Graph analizza il documento e identifica entita, relazioni, prerequisiti. Il sistema rileva tipi di concetto (concept, process, actor, etc.) | **OK ma incompleto**: manca l'analisi esplicita del *target audience* e del *livello di partenza*. Il sistema dovrebbe chiedere o inferire: "Questo e per principianti o esperti?" |
| **Design** | Lo Structure Builder usa relazioni del grafo (prerequisite, part_of, chapter_id) per creare la struttura moduli | **OK ma da formalizzare**: aggiungere la generazione esplicita di learning objectives per ogni modulo PRIMA della generazione contenuto |
| **Develop** | Il Content Generator (Claude Sonnet) produce content_md + assessment per ogni modulo | **Da migliorare**: il prompt deve seguire una struttura pedagogica (vedi Gagne sotto) |
| **Implement** | Export SCORM/PDF/PPTX/DOCX + editor visuale | **OK**: l'implementazione e coperta |
| **Evaluate** | Assessment Generator crea quiz per ogni modulo | **Da estendere**: aggiungere valutazione formativa (quiz intermedi nel contenuto, non solo alla fine del modulo) |

### Raccomandazioni

1. **Aggiungere un campo `target_audience` e `prerequisite_level`** nel metadata del corso (beginner/intermediate/advanced)
2. **Generare learning objectives PRIMA del contenuto** -- lo Structure Builder deve produrli come output intermedio
3. **Inserire micro-assessment formativi** dentro il contenuto dei moduli, non solo alla fine


---

## 2. I 9 Eventi di Gagne

### Cosa dice

Robert Gagne (1965) ha identificato 9 eventi che una lezione efficace deve seguire. Ogni evento corrisponde a un processo cognitivo interno del learner:

| # | Evento | Processo Cognitivo | Cosa deve succedere |
|---|--------|-------------------|---------------------|
| 1 | **Gain Attention** | Ricezione | Catturare l'attenzione con una domanda provocatoria, uno scenario, un dato sorprendente, un problema reale |
| 2 | **State Objectives** | Aspettativa | Dire chiaramente cosa il learner sara in grado di fare alla fine del modulo |
| 3 | **Recall Prior Learning** | Richiamo | Collegare il nuovo contenuto a conoscenze gia acquisite -- attivare la memoria a lungo termine |
| 4 | **Present Content** | Percezione selettiva | Presentare il contenuto nuovo in modo organizzato, con chunk gestibili, usando varieta di formati |
| 5 | **Provide Guidance** | Codifica semantica | Dare suggerimenti, strategie, mnemoniche, analogie per aiutare la memorizzazione |
| 6 | **Elicit Performance** | Risposta | Far praticare -- esercizi, quiz, scenari, drag-and-drop, domande aperte |
| 7 | **Provide Feedback** | Rinforzo | Dare feedback immediato e specifico: perche la risposta e giusta o sbagliata |
| 8 | **Assess Performance** | Recupero | Valutare formalmente con test/quiz per verificare il raggiungimento degli obiettivi |
| 9 | **Enhance Retention & Transfer** | Generalizzazione | Aiutare il transfer: job aids, checklist, scenari diversi, riflessione su come applicare |

### Perche funziona

- Basato su ricerca cognitiva solida (information processing model)
- Ogni evento attiva un processo cognitivo specifico necessario per l'apprendimento
- La sequenza costruisce progressivamente dalla motivazione alla padronanza
- Applicabile sia in aula che in e-learning

### Mapping su VOPA — CRITICO

Questo e il framework piu importante per il Content Generator. Ogni modulo generato deve seguire questa sequenza nella struttura del `content_md`:

```markdown
## [Titolo Modulo]

### Scenario di apertura                    <!-- Evento 1: Gain Attention -->
[Domanda provocatoria, caso reale, dato sorprendente che aggancia il learner]

### Obiettivi di apprendimento              <!-- Evento 2: State Objectives -->
Alla fine di questo modulo sarai in grado di:
- [Obiettivo 1 con verbo azione Bloom]
- [Obiettivo 2 con verbo azione Bloom]

### Collegamento con cio che sai gia        <!-- Evento 3: Recall Prior Learning -->
[Riferimento a moduli precedenti, prerequisiti, conoscenze pregresse del target]

### Contenuto principale                    <!-- Evento 4: Present Content -->
[Contenuto organizzato in chunk, con sottosezioni, esempi, visualizzazioni]

### Suggerimenti e strategie                <!-- Evento 5: Provide Guidance -->
[Analogie, mnemoniche, best practice, tip pratici, errori comuni da evitare]

### Mettiti alla prova                      <!-- Evento 6: Elicit Performance -->
[Esercizio pratico, scenario da risolvere, domanda di riflessione]

> **Feedback**: [Spiegazione della risposta]  <!-- Evento 7: Provide Feedback -->

### Verifica                                <!-- Evento 8: Assess Performance -->
[Quiz strutturato -- questo e l'assessment JSON del modulo]

### Per approfondire e applicare            <!-- Evento 9: Enhance Retention -->
[Checklist operative, job aids, suggerimenti per applicare nella pratica]
```

### Note implementative

- **Gli eventi 1-3 sono la "rampa di lancio"**: servono per attivare il cervello prima di ricevere contenuto nuovo. Non saltarli mai.
- **Gli eventi 4-5 sono il "nucleo"**: il contenuto vero con supporto alla comprensione.
- **Gli eventi 6-8 sono il "ciclo di pratica"**: possono ripetersi piu volte dentro un modulo (pratica --> feedback --> valutazione).
- **L'evento 9 e il "ponte"**: collega il modulo al mondo reale e ai moduli successivi.
- **Non serve rigidita**: in un modulo breve, alcuni eventi possono essere combinati. Ma devono esserci tutti.


---

## 3. First Principles di Merrill

### Cosa dice

David Merrill (2002) ha sintetizzato la ricerca su cosa rende l'istruzione efficace in 5 principi fondamentali. Il centro di tutto e un **problema/task reale**:

```
                    TASK-CENTERED
                   /    |    |    \
            Activation  Demo  Application  Integration
```

| Principio | Descrizione | Domanda per il designer |
|-----------|-------------|------------------------|
| **Task-Centered** | L'apprendimento avviene nel contesto di problemi/compiti reali, non astratti | *Il learner sta risolvendo un problema reale o solo leggendo teoria?* |
| **Activation** | Attivare le conoscenze pregresse prima di presentare il nuovo | *Ho chiesto al learner di ricordare cosa sa gia?* |
| **Demonstration** | Mostrare il concetto in azione con esempi, non solo dirlo | *Ho mostrato COME si fa, non solo COSA e?* |
| **Application** | Far praticare con feedback correttivo immediato | *Il learner ha l'opportunita di provare e ricevere feedback?* |
| **Integration** | Trasferire nella vita reale -- riflettere, discutere, applicare in contesti diversi | *Il learner puo applicare questo nella sua realta?* |

### Perche funziona

- Studi comparativi mostrano che studenti in gruppi "First Principles" imparano significativamente di piu e piu velocemente
- Il principio task-centered evita il problema del "so la teoria ma non so applicarla"
- La progressione attivazione --> dimostrazione --> applicazione --> integrazione rispecchia come il cervello costruisce competenze

### Differenza da Gagne

Gagne e una **sequenza di eventi** (come strutturare una lezione). Merrill sono **principi di design** (cosa deve contenere qualsiasi materiale efficace). Sono complementari:
- Gagne dice l'**ordine** in cui presentare le cose
- Merrill dice la **sostanza** che ci deve essere

### Mapping su VOPA

| Principio | Implementazione in VOPA |
|-----------|------------------------|
| **Task-Centered** | Ogni modulo deve aprirsi con un **problema/scenario reale** legato al contesto lavorativo del target. Non "Cos'e il GDPR" ma "Il tuo collega ha inviato dati personali via email non criptata. Cosa fai?" |
| **Activation** | Il Content Generator deve includere un paragrafo di "collegamento" all'inizio, specialmente quando il KG indica relazioni `prerequisite`. Se il modulo B ha come prerequisito il modulo A, il contenuto di B deve richiamare esplicitamente concetti di A |
| **Demonstration** | Il contenuto deve avere **esempi concreti** per ogni concetto chiave. Non basta spiegare: bisogna mostrare. Usare: casi studio, "prima/dopo", procedure step-by-step, esempi annotati |
| **Application** | L'assessment non deve essere solo quiz finali. Inserire **esercizi di pratica guidata** dentro il contenuto (scenario --> domanda --> feedback). L'Assessment Generator deve produrre domande scenario-based, non solo recall |
| **Integration** | Ogni modulo deve chiudersi con una sezione "Come applicarlo" con checklist, suggerimenti concreti, template operativi. Collegare a job aids scaricabili |

### Raccomandazioni per il prompt

Il prompt del Content Generator deve contenere istruzioni esplicite per includere:
- Almeno 1 scenario/problema reale per modulo
- Almeno 2 esempi concreti per concetto chiave
- Almeno 1 esercizio di pratica dentro il contenuto (non solo nell'assessment)
- Una sezione finale di "trasferimento" con azioni concrete


---

## 4. Bloom's Taxonomy -- Applicazione Pratica

### Cosa dice

La tassonomia di Bloom (rivista da Anderson & Krathwohl nel 2001) classifica 6 livelli di complessita cognitiva, dal semplice al complesso:

```
        CREATE          (piu complesso)
       EVALUATE
      ANALYZE
     APPLY
    UNDERSTAND
   REMEMBER              (piu semplice)
```

| Livello | Definizione | Verbi azione | Tipo di assessment adatto |
|---------|-------------|-------------|--------------------------|
| **Remember** | Ricordare fatti, termini, definizioni | definire, elencare, identificare, riconoscere, citare, nominare | Multiple choice, true/false, fill-in-the-blank, matching |
| **Understand** | Spiegare, interpretare, riassumere concetti | spiegare, classificare, confrontare, riassumere, parafrasare, illustrare | Domande a risposta breve, concept map, riassunti, infografiche |
| **Apply** | Usare conoscenze in situazioni nuove | applicare, calcolare, dimostrare, risolvere, usare, implementare | Problem-solving, esercizi pratici, casi studio, simulazioni |
| **Analyze** | Scomporre, trovare relazioni, strutture | analizzare, confrontare, differenziare, categorizzare, esaminare | Casi studio con analisi, compare/contrast, diagrammi, ricerca |
| **Evaluate** | Giudicare, argomentare, prendere posizione | valutare, giustificare, criticare, argomentare, raccomandare | Saggi argomentativi, dibattiti, peer review, giudizi motivati |
| **Create** | Produrre qualcosa di nuovo, sintetizzare | progettare, creare, comporre, sviluppare, formulare, inventare | Progetti, proposte, soluzioni originali, design |

### Perche funziona

- Fornisce una progressione chiara dal semplice al complesso
- Permette di differenziare gli assessment per livello di competenza atteso
- I verbi azione rendono gli obiettivi misurabili e verificabili
- Universalmente riconosciuta in ambito educativo e corporate

### Mapping su VOPA — 4 Applicazioni Concrete

#### 4.1 Progressione dei moduli (Structure Builder)

Lo Structure Builder deve assegnare un **livello Bloom target** a ogni modulo. La regola:

```
Moduli iniziali (fondamenti)    --> Remember + Understand
Moduli centrali (applicazione)  --> Apply + Analyze
Moduli avanzati (padronanza)    --> Evaluate + Create
```

Implementazione nel Structure Builder:
- I moduli che derivano da relazioni `is_a` e `part_of` (tassonomia base) --> livello Remember/Understand
- I moduli che derivano da relazioni `uses` e `causes` (applicazioni) --> livello Apply/Analyze
- I moduli che derivano da relazioni `contrasts_with` e `related_to` (confronti, sintesi) --> livello Evaluate/Create
- Il campo `bloom_level` del modulo deve guidare sia il prompt del contenuto sia il tipo di assessment

#### 4.2 Generazione quiz al livello giusto

Regola fondamentale: **il tipo di domanda deve corrispondere al livello Bloom del modulo**.

| Livello Bloom | Formati assessment da usare | Formati da NON usare |
|---------------|---------------------------|---------------------|
| Remember | Multiple choice, true/false, fill-in-the-blank, matching | Open answer, progettazione |
| Understand | Short answer, matching concettuale, ordinamento, concept map | Semplice true/false |
| Apply | Scenario-based MCQ, problem-solving, fill-in-the-blank con calcolo | Definizioni pure |
| Analyze | Caso studio + domande, compare/contrast, categorizzazione | True/false semplice |
| Evaluate | Open answer con giudizio, argomentazione, pro/contro | MCQ a recall |
| Create | Progetto, proposta, domanda aperta creativa | Qualsiasi formato chiuso |

Mapping sugli assessment types di VOPA:

| Tipo VOPA | Livello Bloom adatto |
|-----------|---------------------|
| `multiple_choice` | Remember, Understand, Apply (se scenario-based) |
| `true_false` | Remember |
| `fill_blank` | Remember, Apply |
| `matching` | Remember, Understand |
| `ordering` | Understand, Analyze |
| `open_answer` | Analyze, Evaluate, Create |

#### 4.3 Verifiche differenziate

Il sistema puo generare assessment a due livelli:

**Assessment Base** (per tutti):
- Domande livello Remember + Understand
- Formati: MCQ, true/false, fill-in-the-blank, matching
- Soglia pass: 70%

**Assessment Avanzato** (per chi vuole/deve approfondire):
- Domande livello Analyze + Evaluate
- Formati: scenario-based, open answer, ordering
- Valutazione qualitativa

#### 4.4 Verbi per i learning objectives

Ogni modulo deve avere learning objectives scritti con verbi Bloom del livello appropriato. Il Content Generator deve usare solo verbi del livello assegnato:

```python
BLOOM_VERBS = {
    "remember": ["definire", "elencare", "identificare", "riconoscere", "nominare", "citare", "descrivere"],
    "understand": ["spiegare", "classificare", "confrontare", "riassumere", "illustrare", "interpretare", "distinguere"],
    "apply": ["applicare", "calcolare", "dimostrare", "risolvere", "usare", "implementare", "eseguire"],
    "analyze": ["analizzare", "confrontare", "differenziare", "categorizzare", "esaminare", "scomporre", "organizzare"],
    "evaluate": ["valutare", "giustificare", "criticare", "argomentare", "raccomandare", "giudicare", "selezionare"],
    "create": ["progettare", "creare", "comporre", "sviluppare", "formulare", "proporre", "pianificare"]
}
```


---

## 5. Scaffolding e Sequencing

### Cosa dice

Il sequencing riguarda l'**ordine** in cui presentare i contenuti. Lo scaffolding riguarda il **supporto** che decresce man mano che il learner acquisisce competenza. Insieme, determinano come un corso "scorre".

#### 5 strategie di sequencing

| Strategia | Descrizione | Quando usarla |
|-----------|-------------|---------------|
| **Simple-to-Complex** | Partire dai concetti semplici e aggiungere complessita progressivamente | Sempre -- e la strategia base |
| **Known-to-Unknown** | Partire da cio che il learner gia sa per costruire verso il nuovo | Quando il pubblico ha conoscenze pregresse note |
| **Concrete-to-Abstract** | Partire da esempi concreti e poi estrarre il principio astratto | Per concetti teorici -- mostrare prima, teorizzare poi |
| **Prerequisite-based** | Insegnare A prima di B se B richiede A | Quando ci sono dipendenze logiche (il nostro KG le ha) |
| **Spiral** | Rivisitare gli stessi concetti a livelli di profondita crescente | Per corsi lunghi dove serve consolidamento |

#### La Elaboration Theory di Reigeluth

Reigeluth (1979) propone il modello della "lente zoom":

1. **Epitome**: la prima lezione mostra il quadro completo a livello semplice (wide-angle view)
2. **Elaborazione**: le lezioni successive "zoomano" su parti specifiche, aggiungendo dettaglio
3. **Sintesi**: periodicamente si torna al quadro completo per integrare i dettagli

Principio: "prima la foresta, poi gli alberi, poi le foglie -- e ogni tanto si torna a guardare la foresta".

### Perche funziona

- Il cervello processa informazione dal generale al particolare (top-down processing)
- Lo scaffolding riduce il carico cognitivo: il learner non e mai lasciato solo con qualcosa di troppo difficile
- La progressione prerequisite-based evita il "gap della comprensione" -- non arrivi mai a un concetto senza avere le basi
- Il chunking ottimale e 3-7 minuti per micro-modulo, 10-20 minuti per modulo completo

### Mapping su VOPA

Lo Structure Builder gia usa le relazioni `prerequisite` per ordinare i moduli. Ma il mapping puo essere piu ricco:

| Relazione KG | Strategia di sequencing | Implementazione |
|-------------|------------------------|-----------------|
| `prerequisite` | Prerequisite-based | Modulo A **prima** di modulo B (gia implementato via topological sort) |
| `part_of` | Simple-to-Complex | Il concetto "padre" (epitome) viene introdotto PRIMA delle sue parti, poi si zoomano le parti |
| `is_a` | Known-to-Unknown | Introdurre la categoria generale prima degli esempi specifici |
| `causes` | Concrete-to-Abstract | Presentare l'effetto (concreto, osservabile) PRIMA di spiegare la causa (astratta) |
| `example_of` | Concrete-to-Abstract | L'esempio concreto PRIMA del principio astratto |
| `contrasts_with` | Compare/Contrast | Presentare i due concetti contrastanti VICINI nella sequenza per facilitare il confronto |
| `related_to` | Spiral | Usare per rivisitazioni -- "ricordi X? Ecco come si collega a Y" |

#### Scaffolding nel contenuto

Il Content Generator deve ridurre il supporto progressivamente:

```
Moduli iniziali:
  - Spiegazioni dettagliate
  - Molti esempi guidati
  - Esercizi con suggerimenti
  - Feedback elaborato

Moduli intermedi:
  - Spiegazioni piu concise
  - Esempi seguiti da pratica autonoma
  - Esercizi con meno suggerimenti
  - Feedback mirato

Moduli avanzati:
  - Contenuto denso, meno "mano per mano"
  - Scenari complessi senza guida
  - Esercizi aperti
  - Auto-valutazione
```

Il livello di scaffolding dovrebbe essere legato alla posizione del modulo nella sequenza e al livello Bloom assegnato.


---

## 6. Constructive Alignment di Biggs

### Cosa dice

John Biggs (1996) dice che un corso funziona quando tre cose sono **allineate**:

```
  Learning Objectives  <--->  Learning Activities  <--->  Assessment
       (ILOs)                    (TLAs)                    (ATs)
```

Significa:
- Se l'obiettivo dice "analizzare", l'attivita deve far analizzare, e l'assessment deve testare l'analisi
- Se l'obiettivo dice "elencare", l'attivita deve far memorizzare elenchi, e l'assessment deve testare il recall
- **Misalignment** = quando l'obiettivo dice "valutare" ma il quiz chiede di "definire"

### Il concetto "costruttivo"

"Costruttivo" viene dal costruttivismo: il learner costruisce la conoscenza attraverso la propria attivita. Quindi:
- Cio che lo studente **fa** e piu importante di cio che l'insegnante dice
- L'assessment deve testare cio che lo studente ha **fatto**, non cio che ha sentito

### L'effetto backwash

Gli studenti studiano per l'esame, non per imparare. Questo e inevitabile. Biggs dice: **usalo a tuo vantaggio**. Se l'assessment e allineato con gli obiettivi giusti, studiare per l'esame = imparare le cose giuste.

### Perche funziona

- Elimina l'incoerenza interna che rende molti corsi inefficaci
- Migliora sia la soddisfazione degli studenti che i risultati
- Crea "una rete di coerenza dalla quale gli studenti non possono sfuggire senza imparare"

### Mapping su VOPA -- CRITICO

Questo e uno dei principi piu importanti per il nostro sistema perche e **verificabile algoritmicamente**.

#### Regola di allineamento

Per ogni modulo, il sistema deve garantire:

```
module.learning_objectives[].bloom_verb  ==  module.assessment[].bloom_level
```

Esempio di **allineamento corretto**:
```json
{
  "module": "Gestione del conflitto",
  "learning_objectives": [
    "Analizzare le cause di un conflitto nel team",
    "Valutare l'efficacia di diverse strategie di mediazione"
  ],
  "assessment": [
    {
      "type": "open_answer",
      "bloom_level": "analyze",
      "question": "Leggi il caso studio. Identifica le cause del conflitto e le dinamiche tra le parti."
    },
    {
      "type": "multiple_choice",
      "bloom_level": "evaluate",
      "question": "Quale strategia di mediazione sarebbe piu efficace nel caso descritto? Motiva la scelta."
    }
  ]
}
```

Esempio di **misalignment** (DA EVITARE):
```json
{
  "module": "Gestione del conflitto",
  "learning_objectives": [
    "Analizzare le cause di un conflitto nel team"     // <-- bloom: analyze
  ],
  "assessment": [
    {
      "type": "true_false",
      "bloom_level": "remember",                        // <-- MISALIGNMENT!
      "question": "Il conflitto puo essere costruttivo. Vero o falso?"
    }
  ]
}
```

#### Implementazione: Alignment Checker

Lo Structure Builder (o un post-processor) deve verificare l'allineamento:

```python
def check_alignment(module: dict) -> list[str]:
    """Verifica che assessment e objectives siano allineati."""
    warnings = []

    obj_levels = [extract_bloom_level(obj) for obj in module["learning_objectives"]]
    assess_levels = [q["bloom_level"] for q in module["assessment"]]

    for obj_level in obj_levels:
        if obj_level not in assess_levels:
            warnings.append(
                f"Objective livello '{obj_level}' non ha assessment corrispondente"
            )

    for assess in module["assessment"]:
        if assess["bloom_level"] not in obj_levels:
            warnings.append(
                f"Assessment livello '{assess['bloom_level']}' non corrisponde a nessun objective"
            )

    return warnings
```

#### Allineamento contenuto-objectives

Non basta allineare assessment e objectives. Anche il **contenuto** deve essere allineato:
- Se l'obiettivo e "analizzare X", il contenuto deve mostrare come si analizza X (non solo definirlo)
- Se l'obiettivo e "applicare Y", il contenuto deve mostrare esempi di applicazione di Y

Il prompt del Content Generator deve ricevere i learning objectives del modulo e generare contenuto che li supporta direttamente.


---

## 7. Learning Objectives -- Come scriverli

### Cosa dice

Un learning objective ben scritto ha 4 componenti (modello ABCD):

| Componente | Descrizione | Esempio |
|-----------|-------------|---------|
| **A** - Audience | Chi e il learner | "Il partecipante..." |
| **B** - Behavior | Cosa sara in grado di fare (verbo azione Bloom) | "...sara in grado di analizzare..." |
| **C** - Condition | In quali condizioni | "...dato un caso studio di conflitto aziendale..." |
| **D** - Degree | Con quale livello di competenza | "...identificando almeno 3 cause e proponendo 2 strategie" |

### Regole fondamentali

1. **Usare verbi osservabili e misurabili**: "analizzare", "classificare", "progettare" -- MAI "capire", "sapere", "conoscere", "essere familiare con"
2. **Un verbo per obiettivo**: ogni obiettivo testa una sola competenza
3. **Collegare al livello Bloom**: il verbo determina il livello
4. **Essere specifici**: "elencare i 5 principi del GDPR" e meglio di "conoscere il GDPR"

### Verbi da usare vs verbi da evitare

**Da usare** (osservabili, misurabili):
> definire, elencare, spiegare, confrontare, applicare, analizzare, valutare, progettare, classificare, dimostrare, calcolare, criticare, proporre

**Da NON usare** (vaghi, non misurabili):
> capire, sapere, conoscere, imparare, apprezzare, essere consapevole di, familiarizzarsi con, essere esposto a

### Mapping su VOPA

Il Content Generator deve generare 2-4 learning objectives per modulo, seguendo questo template:

```
Alla fine di questo modulo sarai in grado di:
- [VERBO BLOOM livello appropriato] + [COSA] + [IN QUALE CONTESTO]
```

Esempi per diversi livelli Bloom:

```
Remember:    "Elencare le 4 fasi del ciclo di Deming"
Understand:  "Spiegare la differenza tra leadership transazionale e trasformazionale"
Apply:       "Applicare la matrice di Eisenhower per prioritizzare 10 task"
Analyze:     "Analizzare un organigramma per identificare colli di bottiglia decisionali"
Evaluate:    "Valutare l'efficacia di un piano di onboarding basandosi su 3 criteri"
Create:      "Progettare un piano di comunicazione interna per un cambio organizzativo"
```

### Implementazione nel sistema

Il flow deve essere:

```
Structure Builder assegna bloom_level al modulo
    |
    v
Content Generator riceve bloom_level
    |
    v
Content Generator genera learning objectives con verbi del livello Bloom corretto
    |
    v
Content Generator genera contenuto che supporta quegli objectives
    |
    v
Assessment Generator genera quiz allineati con gli objectives
    |
    v
Alignment Checker verifica la coerenza
```


---

## 8. Formati Didattici -- Quando usarli

### Decision tree per VOPA

Il sistema deve scegliere il formato didattico in base al tipo di contenuto e al livello Bloom. Ecco la matrice decisionale:

| Tipo di contenuto | Formato principale | Formati di supporto | Livello Bloom tipico |
|-------------------|-------------------|---------------------|---------------------|
| **Definizioni, terminologia, fatti** | Testo + glossario | Flashcard, matching quiz | Remember |
| **Concetti e relazioni** | Testo esplicativo + diagrammi | Concept map, infografica, ordering quiz | Understand |
| **Procedure e processi** | Step-by-step guidato | Checklist, flowchart, fill-in-the-blank | Apply |
| **Cause-effetto, confronti** | Tabella comparativa + analisi | Caso studio, scenario quiz | Analyze |
| **Decisioni, giudizi** | Scenario-based con opzioni | Debate prompt, open answer | Evaluate |
| **Progetti, soluzioni** | Brief di progetto + template | Rubrica di valutazione, peer review | Create |

### Mapping tipo entita KG --> formato

| Tipo entita nel KG | Formato consigliato | Perche |
|--------------------|--------------------|--------|
| `concept` | Definizione + esempio + concept map | I concetti vanno spiegati e collegati |
| `process` | Flowchart + step-by-step + checklist | I processi vanno visualizzati come flusso |
| `actor` | Profilo ruolo + responsabilita + scenario | Gli attori vanno contestualizzati |
| `artifact` | Template + esempio compilato + how-to | Gli artefatti vanno mostrati e replicati |
| `norm` | Testo normativo + caso applicativo + checklist compliance | Le norme vanno applicate a casi concreti |
| `measure` | KPI card + benchmark + esercizio di calcolo | Le misure vanno quantificate |
| `source` | Citazione + contesto + analisi critica | Le fonti vanno contestualizzate |

### Quando usare ogni tipo di assessment

| Formato assessment | Quando usarlo | Quando NON usarlo |
|-------------------|---------------|-------------------|
| **Multiple choice** | Testare recall, comprensione, applicazione (se scenario-based) | Per livelli Evaluate/Create |
| **True/false** | Verificare fatti, sfatare misconceptions | Per qualsiasi cosa oltre Remember |
| **Fill-in-the-blank** | Terminologia, formule, sequenze | Per ragionamento complesso |
| **Matching** | Associazioni, classificazioni, corrispondenze | Per analisi approfondita |
| **Ordering** | Sequenze, procedure, priorita, cronologie | Per contenuti non sequenziali |
| **Open answer** | Analisi, valutazione, creazione, ragionamento | Per verifica veloce di fatti |

### Regola del chunking

Basata sulla cognitive load theory:
- **Chunk di contenuto**: 3-7 concetti per sezione
- **Modulo micro**: 3-5 minuti di lettura
- **Modulo standard**: 10-15 minuti di lettura
- **Assessment per modulo**: 3-7 domande
- **Oltre 20 minuti**: spezzare in sotto-moduli


---

## 9. Raccomandazioni per lo Structure Builder

Sintesi delle azioni per lo Structure Builder basate su tutti i framework analizzati:

### 9.1 Pre-processing: metadata del corso

Prima di costruire la struttura, lo Structure Builder deve generare:

```python
course_metadata = {
    "target_audience": "...",           # Chi e il learner
    "prerequisite_level": "beginner|intermediate|advanced",
    "estimated_duration_minutes": 0,    # Calcolato dalla lunghezza
    "course_learning_objectives": [],   # 3-5 obiettivi di alto livello
    "bloom_ceiling": "apply",           # Livello Bloom massimo atteso
}
```

### 9.2 Assegnazione bloom_level ai moduli

Regole per il livello Bloom:

1. **Posizione nella sequenza**: i primi 30% dei moduli --> Remember/Understand, il 40% centrale --> Apply/Analyze, gli ultimi 30% --> Evaluate/Create (se il `bloom_ceiling` lo consente)
2. **Tipo di relazione dominante**: usare la tabella relazione KG --> livello Bloom (sezione 4.1)
3. **Tipo di entita**: moduli su `concept` partono da Understand, moduli su `process` partono da Apply
4. **Vincolo**: un modulo non puo avere un livello Bloom superiore a quello del modulo che ne dipende, a meno che non abbia prerequisiti soddisfatti

### 9.3 Generazione learning objectives

Per ogni modulo, lo Structure Builder deve generare 2-4 learning objectives:
- Selezionare verbi dal dizionario `BLOOM_VERBS[module.bloom_level]`
- Usare le entita del modulo come "cosa"
- Aggiungere contesto dal documento sorgente

### 9.4 Struttura epitome (Reigeluth)

Il **primo modulo** del corso deve essere un "epitome":
- Overview di tutti i concetti principali a livello semplice
- Mappa concettuale del corso
- "Ecco cosa imparerai e perche ti serve"
- Livello Bloom: Understand

L'**ultimo modulo** deve essere una "sintesi":
- Rivisitazione dei concetti chiave
- Collegamento tra i moduli
- Assessment sommativo
- Livello Bloom: il piu alto usato nel corso

### 9.5 Raggruppamento moduli

Usare `part_of` e `chapter_id` per raggruppare i moduli in sezioni/capitoli. Ogni sezione dovrebbe:
- Avere un titolo descrittivo
- Contenere 3-7 moduli (chunking)
- Seguire una progressione Bloom interna
- Avere un mini-assessment di sezione


---

## 10. Raccomandazioni per i Prompt del Content Generator

### 10.1 Struttura del prompt

Il prompt per Claude Sonnet deve includere:

```
CONTESTO:
- Informazioni sul corso e target audience
- Livello Bloom del modulo
- Learning objectives del modulo
- Entita e relazioni dal KG rilevanti per questo modulo
- Contenuto dei moduli prerequisiti (per il recall)

ISTRUZIONI DI STRUTTURA (basate sui 9 Eventi di Gagne):
1. Apri con uno scenario/domanda che cattura l'attenzione (Gain Attention)
2. Elenca gli obiettivi di apprendimento (State Objectives)
3. Collega a conoscenze pregresse / moduli precedenti (Recall)
4. Presenta il contenuto in chunk da 3-7 concetti (Present Content)
5. Aggiungi suggerimenti, analogie, best practice (Guidance)
6. Inserisci almeno 1 esercizio di pratica con feedback (Practice)
7. Chiudi con suggerimenti per applicare nella pratica (Transfer)

ISTRUZIONI DI CONTENUTO (basate su Merrill):
- Usa almeno 1 problema/scenario reale come filo conduttore
- Per ogni concetto: definizione + esempio concreto + applicazione
- Includi sia esempi corretti che errori comuni
- Collega a contesti lavorativi reali del target

ISTRUZIONI DI FORMATO:
- Bloom level: {module.bloom_level}
- Se Remember/Understand: spiegazioni dettagliate, molti esempi, tono guida
- Se Apply/Analyze: meno teoria, piu casi pratici, esercizi guidati
- Se Evaluate/Create: scenari aperti, analisi critica, spazio per il ragionamento

VINCOLI:
- Scrivi in {lingua}
- Lunghezza: {target_words} parole
- Non usare jargon senza spiegarlo
- Ogni sezione deve avere un titolo chiaro
```

### 10.2 Prompt per l'Assessment Generator

```
CONTESTO:
- Learning objectives del modulo (con livello Bloom)
- Contenuto generato del modulo (per contestualizzare le domande)

ISTRUZIONI:
- Genera {n} domande allineate con i learning objectives
- Per ogni domanda, specifica il bloom_level
- Usa SOLO i formati appropriati per il livello Bloom (vedi matrice sezione 8)
- Per livello Remember: MCQ, true/false, fill-blank, matching
- Per livello Understand: MCQ concettuale, short answer, ordering
- Per livello Apply: scenario-based MCQ, problem-solving
- Per livello Analyze: caso studio + domande, compare/contrast
- Per livello Evaluate/Create: open answer con rubrica

QUALITA:
- Ogni opzione sbagliata (distrattore) deve essere plausibile
- Il feedback deve spiegare PERCHE la risposta e corretta/sbagliata
- Le domande scenario-based devono usare contesti realistici
- Almeno 1 domanda deve testare il livello Bloom piu alto del modulo
```

### 10.3 Checklist di qualita post-generazione

Dopo la generazione, il sistema dovrebbe verificare:

- [ ] Ogni modulo ha 2-4 learning objectives con verbi Bloom del livello corretto
- [ ] La struttura del contenuto segue i 9 eventi di Gagne (almeno quelli essenziali)
- [ ] C'e almeno 1 esempio concreto per concetto chiave
- [ ] C'e almeno 1 esercizio di pratica dentro il contenuto
- [ ] L'assessment e allineato con i learning objectives (stesso livello Bloom)
- [ ] I moduli con prerequisiti fanno riferimento esplicito ai moduli precedenti
- [ ] La progressione Bloom segue simple-to-complex nel corso complessivo
- [ ] La lunghezza rispetta il chunking (max 20 min lettura per modulo)
- [ ] Il primo modulo e un epitome (overview del corso)
- [ ] L'ultimo modulo e una sintesi con assessment sommativo


---

## Fonti

### ADDIE Model
- [ADDIE Model - University of Washington Bothell](https://www.uwb.edu/it/addie)
- [What is the ADDIE Model - Devlin Peck](https://www.devlinpeck.com/content/addie-instructional-design)
- [The ADDIE Model - ATD](https://www.td.org/content/newsletter/all-about-addie)
- [ADDIE - LearnUpon](https://www.learnupon.com/blog/addie-5-steps/)
- [ADDIE - Articulate](https://www.articulate.com/blog/addie-model-effective-training/)

### Gagne's Nine Events
- [Gagne's Nine Events - NIU](https://www.niu.edu/citl/resources/guides/instructional-guide/gagnes-nine-events-of-instruction.shtml)
- [How to Apply Gagne's 9 Events - Devlin Peck](https://www.devlinpeck.com/content/gagnes-nine-events-of-instruction)
- [Gagne's 9 Events - USU](https://www.usu.edu/teach/help-topics/teaching-tips/gagnes-9-events-of-instruction)
- [Applying Gagne's 9 Events in eLearning - eLearning Industry](https://elearningindustry.com/9-events-of-instruction-in-elearning-applying-gagnes)
- [Gagne's 9 Events - University of Florida](https://citt.ufl.edu/resources/the-learning-process/designing-the-learning-experience/gagnes-9-events-of-instruction/)
- [How to Use Gagne's Nine Events - Water Bear Learning](https://waterbearlearning.com/how-to-use-gagnes-nine-events/)

### Merrill's First Principles
- [Merrill's Principles - eLearning Industry](https://elearningindustry.com/merrills-principles-instruction-definitive-guide)
- [Merrill's Principles - Tippie College, U of Iowa](https://students.tippie.uiowa.edu/tippie-resources/technology/instructional-design/models/merrill)
- [First Principles of Instruction - BCL Training](https://bcltraining.com/learning-library/merrills-first-principles-of-instruction/)
- [Merrill's Principles - Learning Everest](https://www.learningeverest.com/merrills-principles-of-instruction-a-practical-guide/)
- [Merrill's Principles - Instructional Design Australia](https://instructionaldesign.com.au/merrills-instructional-design-principles/)

### Bloom's Taxonomy
- [Bloom's Taxonomy Question Stems - Top Hat](https://tophat.com/blog/blooms-taxonomy-question-stems/)
- [Bloom's Taxonomy Action Verbs - Salisbury University](https://www.salisbury.edu/administration/academic-affairs/instructional-design-delivery/articles/blooms-taxonomy-action-verbs.aspx)
- [Using Bloom's Taxonomy - University of Arkansas](https://tips.uark.edu/using-blooms-taxonomy/)
- [Bloom's Taxonomy Learning Activities and Assessments - University of Waterloo](https://uwaterloo.ca/centre-for-teaching-excellence/resources/teaching-tips/blooms-taxonomy-learning-activities-and-assessments)
- [Bloom's Taxonomy and Cognitive Levels in Assessment - Assess.com](https://assess.com/blooms-taxonomy-cognitive-levels-assessment/)
- [AI Bloom's Taxonomy Quiz Generator - Responsly](https://www.responsly.com/blog/ai-blooms-taxonomy-quiz-generator/)

### Scaffolding e Sequencing
- [Strategies for Effective Instructional Sequencing](https://yourelearningworld.com/strategies-for-effective-instructional-sequencing-structuring-content-for-optimal-learning/)
- [Sequencing and Structuring Learning Activities](http://www.nwlink.com/~donclark/hrd/isd/sequence.html)
- [Elaboration Theory - Distance Learning Institute](https://distancelearning.institute/instructional-design/elaboration-theory-instructional-design/)
- [Elaboration Theory - InstructionalDesign.org](https://www.instructionaldesign.org/theories/elaboration-theory/)
- [Elaboration Theory - BCL Training](https://bcltraining.com/learning-library/elaboration-theory/)

### Constructive Alignment
- [Constructive Alignment - Glion Library](https://library.glion.edu/celt/constructive-alignment/)
- [Constructive Alignment - Queen Mary Academy](https://www.qmul.ac.uk/queenmaryacademy/educators/resources/curriculum-design/constructive-alignment/)
- [Constructive Alignment - Durham University](https://dcad-resourcebank.webspace.durham.ac.uk/2024/01/25/constructive-alignment/)
- [Using Constructive Alignment - Radboud University](https://www.ru.nl/en/staff/lecturers/designing-education/designing-courses/integrating-learning-objectives)

### Learning Objectives
- [Using Bloom's Taxonomy to Write Effective Learning Objectives - ABCD Approach](https://educationaltechnology.net/using-blooms-taxonomy-to-write-effective-learning-objectives-the-abcd-approach/)
- [How to Write Learning Objectives - Teachfloor](https://www.teachfloor.com/blog/how-to-write-learning-objectives-using-blooms-taxonomy)
- [How to Write Well-Defined Learning Objectives - PMC](https://pmc.ncbi.nlm.nih.gov/articles/PMC5944406/)
- [Writing Learning Objectives - UConn](https://kb.ecampus.uconn.edu/2024/07/15/writing-cognitive-objectives/)

### Cognitive Load e Microlearning
- [Cognitive Load Theory Meets AI - Mindsmith](https://www.mindsmith.ai/blog/cognitive-load-theory-meets-ai-designing-better-learning-experiences)
- [Designing Microlearning That Works - Learning Guild](https://www.learningguild.com/articles/designing-microlearning-that-works-applying-cognitive-load-theory-in-practice)
- [Microlearning and Chunking - TrekLearn](https://treklearn.com/microlearning-and-information-chunking/)

### Knowledge Graph e Curriculum
- [ACE: AI-Assisted Construction of Educational Knowledge Graphs - JEDM](https://jedm.educationaldatamining.org/index.php/JEDM/article/view/737)
- [Design and Implementation of Curriculum System Based on Knowledge Graph](https://arxiv.org/pdf/2012.12522)
- [Instructional Design Models for 2026 - Research.com](https://research.com/education/instructional-design-models)
