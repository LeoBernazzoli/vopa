# Project Page Redesign — Live Editor con AI

## Visione

Dopo la generazione del corso, la pagina progetto diventa un **editor live con AI integrata**. L'utente non deve mai lasciare la pagina per vedere, modificare o esportare il corso. Stile sandbox tipo Lovable/v0.

## Layout

La sidebar di navigazione viene rimossa dalla pagina progetto per massimizzare lo spazio.
L'intera viewport è dedicata ai due pannelli: chat + preview.
Il pannello destro della preview può aprire un drawer/sidebar contestuale per opzioni avanzate (brand, layout, immagini).

### Ispirazione
- **Notion**: editing inline, blocchi, slash commands, layout pulito senza chrome
- **Canva**: pannello proprietà laterale, template, branding, drag & drop

### Layout principale (fullscreen, no sidebar nav)

```
┌──────────────────────────────────────────────────────────────────────┐
│ [←] Titolo Progetto                           [⚙] [Export ▾] [···] │  ← TopBar minima
├────────────────────────┬─────────────────────────────────────────────┤
│                        │  Module tabs / breadcrumb                   │
│  VOPA Engine  [Status] │  ┌─────────────────────────────────────┐   │
│                        │  │                                     │   │
│  Messaggi chat         │  │         PREVIEW LIVE                │   │
│  (config → editing)    │  │         del corso                   │   │
│                        │  │                                     │   │
│                        │  │  Contenuto Notion-style:            │   │
│                        │  │  - Blocchi editabili                │   │
│                        │  │  - Immagini inline                  │   │
│                        │  │  - Esercizi interattivi             │   │
│                        │  │  - Hover → toolbar blocco           │   │
│                        │  │                                     │   │
│                        │  └─────────────────────────────────────┘   │
│                        │                                             │
│ ┌────────────────────┐ │                                             │
│ │ > Input chat       │ │                                             │
│ └────────────────────┘ │                                             │
└────────────────────────┴─────────────────────────────────────────────┘
```

### Drawer contestuale (aperto da toolbar o click)

```
                                          ┌─────────────────┐
                                          │  DRAWER (slide)  │
  ┌──────────────────────┬────────────────┤                  │
  │  Chat                │  Preview       │  Contesto:       │
  │                      │  (compresso)   │  - Brand/Colori  │
  │                      │               │  - Layout template│
  │                      │               │  - Galleria img   │
  │                      │               │  - Proprietà sez  │
  │                      │               │  - Esercizi       │
  └──────────────────────┴────────────────┴─────────────────┘
```

Il drawer si apre da destra, comprime leggermente la preview. Si chiude con X o click fuori.
Contenuto del drawer cambia in base al contesto:
- Click su "Brand" nella toolbar → drawer mostra color picker, logo upload, font
- Click su un'immagine nella preview → drawer mostra galleria + genera AI + upload
- Click su un esercizio → drawer mostra editor esercizio (tipo, opzioni, risposta corretta)
- Click su una sezione → drawer mostra proprietà sezione (titolo, durata, Bloom level)

### Navigazione globale
La sidebar di navigazione (Home, Progetti, Documenti, Settings) non è più visibile nella pagina progetto.
- **Tornare indietro**: bottone [←] nella TopBar → torna alla dashboard
- **Navigare tra progetti**: dalla dashboard, non dal progetto
- **Settings**: accessibili dal menu [···] nella TopBar

## Flusso UX

### Fase 1 — Configurazione (come oggi)
1. Utente arriva sulla pagina progetto
2. Pannello sinistro: chat AI che raccoglie config (audience, durata, struttura...)
3. Pannello destro: stats KG, anteprima documenti sorgente
4. AI propone config → utente approva → struttura → approva → generazione

### Fase 2 — Generazione (come oggi, con progress)
1. Pannello sinistro: chat mostra progress ("Generando modulo 2/5...")
2. Pannello destro: progress bar per ogni modulo

### Fase 3 — Editor Live (NUOVO — il cuore del redesign)
Quando `phase === 'ready'`:

1. **Pannello sinistro**: la chat RESTA identica, stessa conversazione
   - L'utente continua a scrivere nella chat
   - Ora la chat diventa un **editor AI** — ogni messaggio modifica il corso
   - Esempi di comandi naturali:
     - "Aggiungi 3 esercizi al modulo 2"
     - "Cambia il tono del capitolo 1, troppo formale"
     - "Rendi più breve la sezione sugli allergeni"
     - "Aggiungi un'immagine di esempio nel modulo 3"
     - "Cambia il colore del tema in blu aziendale"
     - "Metti il logo dell'azienda in alto a destra"

2. **Pannello destro**: diventa la **preview live del corso**
   - Rendering completo del corso come apparirà nell'export
   - Navigazione tra moduli (sidebar o tabs)
   - Contenuto renderizzato (markdown → HTML styled)
   - Esercizi interattivi (quiz con radio button, vero/falso)
   - Branding visibile (logo, colori, font)
   - Le modifiche fatte via chat si aggiornano in tempo reale

## Pannello Destro — Preview Live (Dettaglio)

### Toolbar superiore
- **Navigation**: < Modulo precedente | Modulo 2 di 5 | Modulo successivo >
- **Zoom**: 75% / 100% / Fit
- **Brand**: bottone per aprire pannello branding (logo, colori, font)
- **Layout**: selezione template layout (classico, moderno, minimal)
- **Export**: dropdown formato + bottone esporta
- **Fullscreen**: espandi preview a tutto schermo

### Area Preview
- Rendering del modulo corrente in stile "pagina"
- Contenuto markdown renderizzato con il design system scelto
- Sezioni cliccabili: click su una sezione → highlight + possibilità di dire in chat "modifica questa sezione"
- Esercizi: quiz interattivi renderizzati con radio button funzionanti
- Immagini: placeholder visibili con zona drag & drop
- Branding applicato live (colori, logo, footer)

### Editing diretto del testo (Word/Notion-style)

Il testo nella preview è **SEMPRE selezionabile** — come su qualsiasi pagina web o documento.
Non serve cliccare un blocco, non serve premere "Modifica". L'utente seleziona e basta.

**Principio fondamentale:** due livelli di editing convivono:
1. **Editing manuale diretto** (Word/Notion) — per modifiche precise: bold, colore, font, scrivere/cancellare
2. **Editing AI** (chat/toolbar) — per riscritture semantiche: "rendi più formale", "aggiungi esempio"

L'utente sceglie lo strumento giusto per il lavoro.

**Click su paragrafo → cursore dentro, scrivi:**
- Click su qualsiasi paragrafo → il testo diventa editabile (contenteditable)
- Cursore attivo, l'utente scrive/cancella direttamente
- Click fuori o Esc → salva automaticamente (PUT al backend)
- Bordo sottile blu durante editing per feedback visivo

**Selezione testo → floating toolbar:**
Quando l'utente seleziona del testo (highlight con il mouse — una parola, una frase, più paragrafi), appare una toolbar flottante sopra la selezione:

```
                ┌───────────────────────────────────────────────┐
                │ B  I  U  S  H1 H2  •  1.  "  🔗  A▾  Aa▾ 🤖│
                └───────────────────────────────────────────────┘
                     ████████████████████
                     testo selezionato
```

- **B** = bold, **I** = italic, **U** = underline, **S** = strikethrough
- **H1/H2** = cambia heading level
- **•** = lista puntata, **1.** = lista numerata
- **"** = callout/citazione
- **🔗** = inserisci link
- **A▾** = colore testo (dropdown)
- **Aa▾** = font della selezione (dropdown)
- **🤖** = istruzione AI sulla selezione

**A▾ — Colore testo:**
Click su A▾ → dropdown con colori preset + custom:

```
                ┌───────────────────────────────────────────────┐
                │ B  I  U  S  H1 H2  •  1.  "  🔗  A▾  Aa▾ 🤖│
                └──────────────────────────────────┬────────────┘
                                                   │ ┌────────────┐
                                                   │ │ ■ Nero     │
                                                   │ │ ■ Rosso    │
                                                   │ │ ■ Blu      │
                                                   │ │ ■ Verde    │
                                                   │ │ ■ Grigio   │
                                                   │ │ ■ Custom.. │
                                                   │ └────────────┘
```

Funziona su qualsiasi granularità: singola parola, frase, paragrafo intero.
Seleziona una parola → click A▾ → click Rosso → quella parola diventa rossa.

**Aa▾ — Font della selezione:**
Click su Aa▾ → dropdown con i font disponibili (dal preset brand attivo):

```
                                                    ┌──────────────┐
                                                    │ Inter         │
                                                    │ Newsreader    │
                                                    │ Space Grotesk │
                                                    │ Playfair      │
                                                    │ JetBrains Mono│
                                                    │ (dal preset)  │
                                                    └──────────────┘
```

Cambia il font SOLO del testo selezionato. Il resto del documento resta uguale.
Seleziona un titolo → Aa▾ → Playfair → quel titolo cambia font.

**🤖 AI sulla selezione:**
Click su 🤖 → appare un mini-input sotto la toolbar:

```
                ┌───────────────────────────────────────────────┐
                │ B  I  U  S  H1 H2  •  1.  "  🔗  A▾  Aa▾ 🤖│
                ├───────────────────────────────────────────────┤
                │  > Rendi più formale                    [Vai] │
                └───────────────────────────────────────────────┘
                     ████████████████████
                     testo selezionato
```

L'AI riceve il testo selezionato + l'istruzione e riscrive SOLO quella parte.
Esempi: "rendi più conciso", "spiega meglio", "aggiungi un esempio", "traduci in inglese"

### Riassunto: quando usare cosa

| Voglio... | Come lo faccio |
|-----------|---------------|
| Cambiare una parola | Click sul paragrafo, scrivo |
| Mettere bold una frase | Seleziono → click **B** nella toolbar |
| Colorare una parola di rosso | Seleziono → click **A▾** → Rosso |
| Cambiare font di un titolo | Seleziono → click **Aa▾** → scelgo font |
| Riscrivere una sezione | Seleziono → click **🤖** → "rendi più formale" |
| Aggiungere un quiz | Scrivo in chat "aggiungi 3 domande al modulo 2" |
| Cambiare tutto il tono | Scrivo in chat "tono più informale" |

### Come l'utente comunica il contesto all'AI (selezione → chat)

Problema: l'utente scrive in chat "modifica questa parte" — ma quale parte?

**Soluzione: selezione nella preview = contesto automatico in chat.**

3 livelli di selezione:

**Livello 1 — Sezione (click su heading o blocco):**
- Click su un heading (## o ###) → tutta la sezione sotto quel heading si evidenzia
- Nella chat appare un chip di contesto:

```
  ┌───────────────────────┐
  │ 📌 Sezione: "Le forme  │
  │    metriche" (Mod. 3)  │
  │                   [✕]  │
  ├───────────────────────┤
  │ > Aggiungi un esempio │
  │   pratico        INVIA│
  └───────────────────────┘
```

Il chip mostra cosa è selezionato. L'AI sa esattamente quale sezione modificare.
Click ✕ per deselezionare (torna al contesto generico del modulo).

**Livello 2 — Testo specifico (selezione con mouse):**
- L'utente seleziona del testo con il mouse nella preview
- Il chip di contesto mostra il testo selezionato (troncato):

```
  ┌──────────────────────────┐
  │ 📌 "...i trovatori        │
  │    svilupparono un..."    │
  │    (Mod. 3, §Le forme)   │
  │                      [✕]  │
  ├──────────────────────────┤
  │ > Espandi questo          │
  │   concetto          INVIA│
  └──────────────────────────┘
```

**Livello 3 — Nessuna selezione (contesto = modulo attivo):**
- Se niente è selezionato, l'AI opera sul modulo attivo corrente
- "Aggiungi un quiz" → aggiunge al modulo attivo
- "Cambia il tono" → cambia tutto il modulo attivo

### Interazioni dirette sulla preview (riassunto)
- **Click su paragrafo** → editing inline diretto
- **Seleziona testo** → floating toolbar (bold, italic, AI...)
- **Click su heading** → seleziona intera sezione, contesto per la chat
- **Drag & drop immagine** → upload e inserimento nel punto
- **Click su esercizio** → mostra opzioni (modifica domanda, cambia tipo, elimina)
- **Click su placeholder immagine** → drawer immagini (dal documento / genera AI / upload)
- **Hover su blocco** → toolbar blocco laterale (↑ ↓ 🗑 ⋯)

## Pannello Sinistro — Chat AI Editor (Dettaglio)

### Cambio di contesto: da "config" a "editing"
Quando il corso è generato, la chat cambia system prompt:
- Prima: "Sei un instructional designer che raccoglie configurazione"
- Dopo: "Sei un editor AI che modifica il corso in tempo reale"

### Capacità dell'AI in modalità editing
1. **Contenuto**: modificare testo, aggiungere/rimuovere sezioni, cambiare tono
2. **Esercizi**: aggiungere quiz, cambiare tipo domanda, modificare opzioni
3. **Struttura**: riordinare moduli, unire/dividere capitoli
4. **Branding**: cambiare colori, font, layout su richiesta
5. **Tipografia**: suggerire combinazioni font, applicarle ("usa un font più moderno", "cambia i titoli in serif")
6. **Immagini**: suggerire dove inserire immagini, generare con AI, cercare nel documento sorgente
7. **Export**: esportare in qualsiasi formato su richiesta

### Superpoteri: Knowledge Base
L'AI non è un editor generico — ha accesso completo al Knowledge Graph del progetto:
- **Conosce tutto il contenuto** dei documenti caricati (entità, relazioni, chunk di testo)
- **Può citare fonti**: "Secondo il documento a pagina 12, il processo HACCP..."
- **Può arricchire**: "Nel documento c'è una sezione sugli allergeni che non abbiamo incluso, vuoi aggiungerla?"
- **Può verificare**: "Il dato che hai scritto non corrisponde a quello nel documento sorgente"
- **Può suggerire immagini dal documento**: "A pagina 8 c'è un diagramma del flusso che sarebbe perfetto qui"

Questo è il differenziale: Lovable + Notion + Knowledge Base = editor AI che sa di cosa parla.

### Feedback visivo
- Quando l'AI modifica una sezione, la preview scrolla automaticamente al punto modificato
- Highlight giallo temporaneo sulla sezione modificata (fade out dopo 2s)
- Toast notification: "Modulo 2 aggiornato"

## Branding & Personalizzazione

### Pannello Brand (drawer destro)
- **Logo**: upload o URL, posizionamento (alto-sx, alto-dx, footer)
- **Colori**: primario, secondario, sfondo, testo, accento (color picker)
- **Layout template**: griglia di template predefiniti (thumbnail preview)
- **Footer**: testo personalizzato (es. "© 2026 Azienda Srl")

### Tipografia
La scelta dei font è una feature di primo livello, non nascosta in un sotto-menu.

**Pannello Font (nel drawer Brand):**
- **Font titoli** (heading): dropdown con preview live del nome nel font stesso
- **Font corpo** (body): dropdown con preview live
- **Font codice/dati** (mono): per tabelle, codice, dati tecnici
- **Combinazioni preset** con preview:
  - "Corporate" — Inter + Source Serif Pro
  - "Editoriale" — Newsreader + Inter
  - "Moderno" — Space Grotesk + DM Sans
  - "Tecnico" — JetBrains Mono + IBM Plex Sans
  - "Elegante" — Playfair Display + Lato
  - "Minimal" — Geist + Geist Mono
- **Custom**: carica font (woff2) o scegli da Google Fonts

**AI per la tipografia:**
L'utente può chiedere in chat:
- "Usa un font più moderno" → AI suggerisce 2-3 combinazioni con motivazione
- "I titoli devono sembrare più autorevoli" → AI propone serif pesanti
- "Font adatto per formazione tecnica industriale" → AI sceglie in base al contesto
- "Cambia tutto in sans-serif" → applicato immediatamente
L'AI conosce le best practice tipografiche e le applica al contesto del corso.

### Preview branding live
Ogni modifica (colori, font, logo, layout) si riflette immediatamente nella preview.
L'utente vede il risultato finale in tempo reale, zero attesa.

## Gestione Immagini

Le immagini sono una feature core, non un extra. L'utente ha 3 fonti:

### 1. Immagini estratte dai documenti sorgente
- Il pipeline di ingestion già estrae immagini dai PDF/documenti caricati
- Le immagini sono salvate in MinIO e collegate alle entità nel KG (`image_evidence`)
- Nella preview, l'AI suggerisce automaticamente immagini rilevanti dal documento originale
- L'utente vede una galleria "Immagini dal documento" e le trascina nella preview
- Ogni immagine ha: thumbnail, pagina di origine, entità collegate, descrizione OCR

### 2. Generazione AI
- Dall'input chat: "Genera un'immagine per il modulo 3 che mostri il ciclo HACCP"
- L'AI genera un prompt ottimizzato e chiama un modello text-to-image
- L'immagine generata appare in chat come anteprima → l'utente approva → inserita nel modulo
- Stili disponibili: diagramma, illustrazione, fotorealistico, schema, infografica
- L'utente può rigenerare ("troppo generica, rifalla più tecnica")

### 3. Upload manuale
- Drag & drop direttamente nella preview (zona drop su ogni sezione)
- Bottone upload nella toolbar
- Supporto: JPG, PNG, SVG, WebP

### UX Immagini nella Preview
- **Placeholder intelligenti**: durante la generazione, l'AI inserisce placeholder con descrizione suggerita (es. "[Immagine: diagramma del flusso HACCP]")
- **Click su placeholder** → pannello laterale con 3 tab:
  - "Dal documento" — galleria immagini estratte dal PDF, filtrate per rilevanza al modulo
  - "Genera con AI" — input prompt + stile + genera
  - "Carica" — upload manuale
- **Immagine inserita** → ridimensionabile, con caption editabile
- **Rimozione**: hover su immagine → bottone X per rimuovere

## API Necessarie (Backend)

### Editing via Chat
- `POST /chat/sessions/{id}/messages` — già esiste, ma il backend deve:
  - Rilevare intent di editing (non più solo config)
  - Chiamare le API di modifica modulo appropriate
  - Restituire il modulo aggiornato via SSE

### Modifica Moduli (già esistenti)
- `PUT /materials/{mid}/modules/{mod_id}` — update contenuto
- `POST /materials/{mid}/modules/{mod_id}/regenerate` — rigenera intero modulo
- `POST /materials/{mid}/modules/{mod_id}/regenerate-section` — rigenera sezione

### Branding (già esistenti)
- `GET /materials/{mid}/brand` — leggi impostazioni brand
- `PUT /materials/{mid}/brand` — aggiorna brand

### Nuove API necessarie
- `POST /materials/{mid}/modules/{mod_id}/add-assessment` — aggiungi esercizi
- `POST /materials/{mid}/modules/{mod_id}/images` — upload immagine manuale
- `PUT /materials/{mid}/layout` — cambia template layout
- `POST /materials/{mid}/modules/reorder` — riordina moduli
- `GET /projects/{pid}/images` — galleria immagini estratte dai documenti del progetto
- `POST /materials/{mid}/modules/{mod_id}/generate-image` — genera immagine AI (prompt + stile)
- `DELETE /materials/{mid}/modules/{mod_id}/images/{img_id}` — rimuovi immagine

## Priorità Implementazione

### P0 — MVP (fare subito)
1. Pannello destro: da "Materiale Pronto" a preview live dei moduli
2. Navigazione tra moduli (sidebar + contenuto renderizzato)
3. Chat che resta attiva dopo generazione
4. Editing via chat: "modifica il modulo X" → rigenera e aggiorna preview
5. Export dal toolbar della preview
6. Immagini dai documenti: galleria immagini estratte dai PDF, inserimento nella preview

### P1 — Core Editor
7. Click su sezione nella preview → "modifica questa sezione" in chat
8. Esercizi renderizzati interattivamente nella preview
9. Brand panel base (logo, colore primario)
10. Highlight sezione modificata + scroll automatico
11. Generazione immagini AI via chat + approvazione
12. Upload manuale immagini (drag & drop)

### P2 — Advanced
13. Template layout selezionabili
14. Riordino moduli drag & drop
15. Fullscreen preview
16. Rigenerazione immagini AI ("rifalla più tecnica")

### P3 — Polish
15. Undo/redo modifiche
16. Versioning visuale (timeline delle modifiche)
17. Collaborazione multi-utente (futuro)
18. Export preview (mostra come apparirà il PDF prima di esportare)

## Note Tecniche

### Rendering Preview
- Il contenuto è in markdown (`module.content_md`)
- Già abbiamo `MarkdownContent` component per il rendering
- Per la preview "styled" serve un wrapper che applichi il design system del corso
- Gli esercizi sono in `module.assessment` (JSON) — serve un renderer dedicato

### Comunicazione Chat → Preview
- La chat manda un messaggio → backend processa → aggiorna modulo in DB
- SSE event `module_updated` con `{ module_id, field }` → frontend ricarica il modulo
- Preview si aggiorna in tempo reale

### State Management
- `generatedModules` già esiste in ProjectPage state
- Aggiungere `activeModuleId` per navigazione
- Aggiungere `brandSettings` per personalizzazione live
- Usare Zustand store se lo state diventa troppo complesso

## Mockup Schermate

### Schermata 1 — Configurazione (fase chat)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ← Lirica Provenzale                                              ⚙ ··· │
├───────────────────────────┬──────────────────────────────────────────────┤
│                           │                                              │
│  ● VOPA Engine [Config]   │     📄 manuale_haccp_azienda.pdf             │
│                           │     ━━━━━━━━━━━━━━━━━━━━━━━━━━━              │
│  DOCUMENTI SORGENTE       │     42 entità  ·  38 relazioni               │
│  ☑ manuale_haccp_az..     │                                              │
│                           │     Concetti chiave:                         │
│  ─────────────────────    │     • Lirica provenzale                      │
│                           │     • Trovatori                              │
│  Ciao! Vedo che hai un    │     • Scuola siciliana                       │
│  documento sulla lirica   │     • Canso                                  │
│  provenzale. Che tipo di  │     • Joi (gioia cortese)                    │
│  materiale vuoi creare?   │                                              │
│                           │                                              │
│  [Corso] [Quiz] [Slides]  │                                              │
│                           │                                              │
│ ┌───────────────────────┐ │                                              │
│ │ > Scrivi...      INVIA│ │                                              │
│ └───────────────────────┘ │                                              │
└───────────────────────────┴──────────────────────────────────────────────┘
```

### Schermata 2 — Generazione in corso

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ← Lirica Provenzale                                              ⚙ ··· │
├───────────────────────────┬──────────────────────────────────────────────┤
│                           │                                              │
│  ● VOPA Engine [Genera..] │     GENERAZIONE IN CORSO                     │
│                           │                                              │
│  ...conversazione chat... │     ✓ Modulo 1: Origini della lirica    100% │
│                           │     ◉ Modulo 2: I trovatori             63%  │
│  Configurazione approvata │     ○ Modulo 3: La lirica provenzale     0%  │
│  Struttura approvata      │     ○ Modulo 4: La scuola siciliana      0%  │
│                           │                                              │
│  ◉ Generando modulo 2/4: │                                              │
│    "I trovatori"          │                                              │
│                           │                                              │
│ ┌───────────────────────┐ │                                              │
│ │ > (disabilitato)      │ │                                              │
│ └───────────────────────┘ │                                              │
└───────────────────────────┴──────────────────────────────────────────────┘
```

### Schermata 3 — Editor Live (il cuore del redesign)

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ← Lirica Provenzale                    [PDF ▾] [Esporta] [Brand] [···] │
├───────────────────────────┬──────────────────────────────────────────────┤
│                           │ [Mod 1] [Mod 2] [■Mod 3■] [Mod 4]          │
│  ● VOPA Engine [Pronto]   │──────────────────────────────────────────────│
│                           │                                              │
│  ...conversazione chat... │  ## La Lirica Provenzale                     │
│                           │                                              │
│  Il corso è pronto!       │  La lirica provenzale nasce nel XII secolo   │
│  4 moduli generati.       │  nelle corti dell'Occitania. I **trovatori** │
│  Puoi modificare          │  svilupparono un sistema poetico complesso   │
│  qualsiasi cosa dalla     │  basato sul concetto di **fin'amor**...      │
│  chat.                    │                                              │
│                           │  > 💡 Il termine "trovatore" deriva dal      │
│                           │  > provenzale *trobar*, "comporre versi"     │
│                           │                                              │
│                           │  ### Le forme metriche                       │
│                           │                                              │
│                           │  La **canso** è la forma lirica per          │
│                           │  eccellenza, dedicata al tema amoroso...     │
│                           │                                              │
│                           │  [📷 Immagine: miniatura di trovatore]       │
│                           │                                              │
│                           │  ---                                         │
│                           │  📝 VERIFICA                                 │
│                           │  ○ La canso è dedicata a:                    │
│                           │    ○ A) Temi politici                        │
│                           │    ● B) Il tema amoroso  ✓                   │
│                           │    ○ C) La satira sociale                    │
│                           │                                              │
│ ┌───────────────────────┐ │                                              │
│ │ > Scrivi...      INVIA│ │                                              │
│ └───────────────────────┘ │                                              │
└───────────────────────────┴──────────────────────────────────────────────┘
```

### Schermata 4 — Editing via chat con selezione contesto

```
┌───────────────────────────┬──────────────────────────────────────────────┐
│                           │ [Mod 1] [Mod 2] [■Mod 3■] [Mod 4]          │
│  ● VOPA Engine [Pronto]   │──────────────────────────────────────────────│
│                           │                                              │
│  ...chat precedente...    │  ## La Lirica Provenzale                     │
│                           │                                              │
│  │ Rendi più breve la     │  La lirica provenzale nasce nel XII sec...   │
│  │ sezione sui trovatori  │                                              │
│                           │  ┌─────────────────────────────────────────┐ │
│  ◉ Sto modificando la     │  │▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓│ │
│    sezione "Le forme      │  │▓▓▓ SEZIONE IN AGGIORNAMENTO ▓▓▓▓▓▓▓▓▓│ │
│    metriche" nel Mod 3    │  │▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓▓│ │
│                           │  └─────────────────────────────────────────┘ │
│  Fatto! Ho reso più       │                                              │
│  concisa la sezione.      │  > 💡 Il termine "trovatore" deriva dal      │
│                           │  > provenzale *trobar*                       │
│                           │                                              │
│ ┌──────────────────────┐  │                                              │
│ │ 📌 §"Le forme" [✕]  │  │                                              │
│ ├──────────────────────┤  │                                              │
│ │ > Scrivi...     INVIA│  │                                              │
│ └──────────────────────┘  │                                              │
└───────────────────────────┴──────────────────────────────────────────────┘
```

### Schermata 5 — Floating toolbar su selezione testo

```
┌───────────────────────────┬──────────────────────────────────────────────┐
│                           │                                              │
│  ● VOPA Engine            │  ## La Lirica Provenzale                     │
│                           │                                              │
│  ...chat...               │  La lirica provenzale nasce nel XII secolo   │
│                           │  nelle corti dell'Occitania.                 │
│                           │                                              │
│                           │       ┌──────────────────────────────┐       │
│                           │       │ B  I  U  H2  •  1.  "  🤖AI │       │
│                           │       └──────────────────────────────┘       │
│                           │  I ████████████████████████████ svilupparono │
│                           │  un sistema poetico complesso basato sul     │
│                           │  concetto di fin'amor...                     │
│                           │                                              │
│                           │                                              │
│ ┌───────────────────────┐ │                                              │
│ │ > Scrivi...      INVIA│ │                                              │
│ └───────────────────────┘ │                                              │
└───────────────────────────┴──────────────────────────────────────────────┘
```

### Schermata 6 — Drawer Brand aperto

```
┌───────────────────────────┬─────────────────────────┬────────────────────┐
│                           │ [Mod 1] [■Mod 3■]       │  BRAND & STILE   ✕ │
│  ● VOPA Engine            │─────────────────────────│                    │
│                           │                         │  Logo              │
│  ...chat...               │  ## La Lirica           │  [📷 Carica logo]  │
│                           │                         │                    │
│                           │  La lirica provenzale   │  Colori            │
│                           │  nasce nel XII sec...   │  Primario [■ #1a1] │
│                           │                         │  Sfondo  [■ #fff]  │
│                           │  ┌─────────────────┐   │  Accento [■ #059]  │
│                           │  │ 🏢 LOGO AZIENDA │   │                    │
│                           │  └─────────────────┘   │  Font              │
│                           │                         │  ▸ Corporate       │
│                           │                         │  ▹ Editoriale      │
│                           │                         │  ▹ Moderno         │
│                           │                         │  ▹ Custom...       │
│                           │                         │                    │
│ ┌───────────────────────┐ │                         │  Footer            │
│ │ > Scrivi...           │ │                         │  [© 2026 Azienda]  │
│ └───────────────────────┘ │                         │                    │
└───────────────────────────┴─────────────────────────┴────────────────────┘
```

### Schermata 7 — Drawer immagini (click su placeholder)

```
┌───────────────────────────┬─────────────────────────┬────────────────────┐
│                           │ [Mod 1] [■Mod 3■]       │  IMMAGINI        ✕ │
│  ● VOPA Engine            │─────────────────────────│                    │
│                           │                         │ [Doc] [AI] [Upload]│
│  ...chat...               │  ## La Lirica           │                    │
│                           │                         │ Dal documento:     │
│                           │  La lirica provenz...   │                    │
│                           │                         │ ┌────┐ ┌────┐     │
│                           │  ┌───────────────────┐  │ │ 📷 │ │ 📷 │     │
│                           │  │  📷 SELEZIONATO   │←→│ │p.3 │ │p.8 │     │
│                           │  │  (placeholder)    │  │ └────┘ └────┘     │
│                           │  └───────────────────┘  │ ┌────┐ ┌────┐     │
│                           │                         │ │ 📷 │ │ 📷 │     │
│                           │                         │ │p.12│ │p.15│     │
│                           │                         │ └────┘ └────┘     │
│                           │                         │                    │
│ ┌───────────────────────┐ │                         │ "Miniatura di un   │
│ │ > Scrivi...           │ │                         │  trovatore" p.8    │
│ └───────────────────────┘ │                         │ [Inserisci]        │
└───────────────────────────┴─────────────────────────┴────────────────────┘
```

## Identità del Prodotto

**VOPA = Lovable per i corsi, con Notion come editor, potenziato da Knowledge Base.**

Non è un editor generico. Non è un chatbot che genera testo. È un editor AI che:
- Sa tutto del contenuto perché ha il Knowledge Graph dei documenti
- Sa come si costruiscono i corsi perché ha le regole pedagogiche
- L'utente non deve essere un esperto: l'AI è l'esperto

L'utente fa il decisore, l'AI fa il lavoro pesante.

## Riferimenti Design
- **Lovable.dev**: layout chat + preview, editing inline, sandbox live
- **Notion**: editor a blocchi, slash commands, tipografia pulita, drag & drop
- **Canva**: drawer proprietà laterale, branding, template, font picker
- **v0.dev**: chat che genera UI, preview live
- **Google Docs**: editing collaborativo, suggerimenti AI inline

## Roadmap Futura (oltre P3)

### Ricerca Web
- L'AI può cercare informazioni sul web per arricchire il corso
- "Aggiungi statistiche aggiornate sulla sicurezza alimentare" → cerca, trova, integra
- "Trova un caso studio recente su HACCP in Italia" → cerca e propone
- Fonti citate automaticamente con link

### Altre fonti dati
- Integrazione con database aziendali (API custom)
- Import da Google Drive, SharePoint, Confluence
- Connessione a LMS esistenti (Moodle, SAP SuccessFactors)

### AI avanzata
- Suggerimenti proattivi: "Questo modulo è troppo lungo, vuoi dividerlo?"
- Quality check automatico: "Il quiz del modulo 3 ha tutte risposte facili"
- Traduzione automatica del corso in altre lingue
- Generazione audio/video da contenuto (text-to-speech, avatar AI)
