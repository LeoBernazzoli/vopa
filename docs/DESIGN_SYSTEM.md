# VOPA Design System — Peak Premium

Guida completa per riprodurre lo stile UI di VOPA. Ogni componente, token, pattern e regola visiva documentata con i valori esatti dal codice di produzione.

---

## Filosofia di Design

Lo stile "Peak Premium" segue 10 principi fondamentali:

1. **Restraint estremo** — Palette monocromatica, nessun colore decorativo. I colori funzionali (rosso, verde, ambra, blu) compaiono solo per comunicare uno stato, mai come sfondo.
2. **Feeling editoriale** — Newsreader serif per il contenuto da leggere, Inter sans-serif per i controlli UI. Mai mescolare.
3. **Gerarchia tipografica** — Dimensione, peso e famiglia del font creano struttura. Non servono bordi o colori per distinguere le sezioni.
4. **Ombre diffuse e fisiche** — Profondità attraverso ombre morbide multi-layer, mai bordi netti o elevazioni aggressive.
5. **Colori funzionali, mai decorativi** — Rosso = errore, verde = successo, ambra = warning, blu = link. Basta.
6. **Animazioni spring** — Curve cubic-bezier morbide e "bouncy" (0.16, 1, 0.3, 1). Mai lineari, mai rigide.
7. **Icone premium** — Lucide React a 1.5px di stroke. Sottili, eleganti, uniformi.
8. **Breathing room** — Margini generosi, spaziatura ampia, rispetto del bianco.
9. **UI invisibile** — I controlli appaiono al hover, le azioni sono contestuali.
10. **Desktop-only** — Nessun supporto mobile. Nessun responsive breakpoint.

---

## Stack Tecnico UI

| Tecnologia | Versione | Ruolo |
|---|---|---|
| React | 19 | Framework |
| Vite | — | Build tool |
| TypeScript | — | Type safety |
| Tailwind CSS | v4 | Utility-first styling |
| Zustand | — | State management |
| Lucide React | 0.563.0 | Icone |

Tailwind v4 usa `@theme` in CSS (non `tailwind.config.js`). I token sono definiti in `frontend/src/index.css`.

---

## Palette Colori

### Canvas (superfici dell'app)

| Token | Valore | Uso |
|---|---|---|
| `canvas-base` | `#F7F7F6` | Sfondo app, background globale |
| `canvas-panel` | `#FFFFFF` | Superfici contenuto, card, pannelli |
| `canvas-border` | `rgba(17, 17, 17, 0.08)` | Bordi, divider, separatori |

### Ink (testo e icone — monocromatico)

| Token | Valore | Uso |
|---|---|---|
| `ink-900` | `#141413` | Testo primario, titoli, heading |
| `ink-600` | `#6B6A68` | Testo secondario, body copy, descrizioni |
| `ink-400` | `#A8A6A1` | Placeholder, testo disabilitato, hint |
| `ink-200` | `#E5E5E5` | Enfasi sottile, bordi hover |

### Colori Funzionali (usati con parsimonia)

| Token | Valore | Uso |
|---|---|---|
| `fn-red` | `#EF4444` | Errori, alert, azioni distruttive |
| `fn-green` | `#10B981` | Successo, completamento |
| `fn-amber` | `#F59E0B` | Warning, stati pending |
| `fn-blue` | `#3B82F6` | Link, elementi interattivi primari |

**Regola:** i colori funzionali non si usano MAI come sfondo di aree grandi. Solo come testo, bordi sottili, o piccoli indicatori.

---

## Tipografia

### Font Families

| Token Tailwind | Font | Uso |
|---|---|---|
| `font-sans` | Inter | UI: bottoni, label, navigazione, form |
| `font-editorial` | Newsreader | Contenuto: body text, lettura lunga, titoli editoriali |
| `font-mono` | JetBrains Mono | Codice, elementi tecnici |

### Import Google Fonts

```css
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700&family=Newsreader:ital,opsz,wght@0,6..72,300;0,6..72,400;1,6..72,300;1,6..72,400;1,6..72,500&family=JetBrains+Mono:wght@400&display=swap');
```

### Scala Dimensioni

| Classe | Pixel | Uso tipico |
|---|---|---|
| `text-[10px]` | 10px | Label uppercase, micro-testo |
| `text-[11px]` | 11px | Metadata, timestamp |
| `text-[12px]` | 12px | Bottoni small, badge, helper text, label form |
| `text-[13px]` | 13px | Testo UI default, bottoni medium, descrizioni |
| `text-[14px]` | 14px | Body text UI, input, messaggi chat utente |
| `text-[15px]` | 15px | Heading medio, titoli dialog |
| `text-[16px]` | 16px | Body editoriale, titoli dialog |
| `text-[19px]` | 19px | Contenuto lettura (font-editorial) |
| `text-3rem` | 48px | Titoli pagina grandi |

### Pesi

| Peso | Classe | Uso |
|---|---|---|
| 300 | `font-light` | Contenuto editoriale serif |
| 400 | `font-normal` | Body text standard |
| 500 | `font-medium` | UI secondaria, enfasi leggera |
| 600 | `font-semibold` | Bottoni, heading di sezione |
| 700 | `font-bold` | Heading primari, enfasi forte |

### Letter Spacing

| Classe | Valore | Uso |
|---|---|---|
| (base body) | `-0.015em` | Applicato globalmente per antialiasing |
| `tracking-tight` | `-0.025em` | Heading, gerarchia titoli |
| `tracking-[0.1em]` | `0.1em` | Label uppercase |
| `tracking-[0.2em]` | `0.2em` | Label uppercase piccole (format chip) |

### Font Rendering

```css
body {
  -webkit-font-smoothing: antialiased;
  letter-spacing: -0.015em;
}
```

---

## Ombre

Tre livelli, tutti multi-layer con rgba molto bassa (4%–8%):

### `shadow-craft` — Elevazione base

```
0 2px 8px -2px rgba(20, 20, 19, 0.04),
0 0 1px rgba(20, 20, 19, 0.06)
```
Uso: Card, pannelli, profondità sottile.

### `shadow-interaction` — Elevazione interattiva

```
0 4px 12px -2px rgba(20, 20, 19, 0.08),
0 0 1px rgba(20, 20, 19, 0.08)
```
Uso: Hover state, elementi interattivi.

### `shadow-elevated` — Elevazione massima

```
0 12px 32px -8px rgba(20, 20, 19, 0.06),
0 0 1px rgba(20, 20, 19, 0.04)
```
Uso: Modal, dialog, floating element.

### Hero Composer Shadow (speciale, multi-layer)

```css
.hero-composer {
  box-shadow:
    0 0 0 1px rgba(20, 20, 19, 0.04),
    0 2px 8px -2px rgba(20, 20, 19, 0.06),
    0 12px 32px -8px rgba(20, 20, 19, 0.06),
    0 32px 64px -16px rgba(20, 20, 19, 0.04);
}

/* Focus state — ombre intensificate */
.hero-composer:focus-within {
  border-color: rgba(20, 20, 19, 0.14);
  box-shadow:
    0 0 0 1px rgba(20, 20, 19, 0.06),
    0 4px 12px -2px rgba(20, 20, 19, 0.08),
    0 16px 40px -8px rgba(20, 20, 19, 0.08),
    0 40px 80px -16px rgba(20, 20, 19, 0.06);
}
```

---

## Border Radius

| Classe | Pixel | Uso |
|---|---|---|
| `rounded-full` | 9999px | Bottoni pill, avatar, chip |
| `rounded-3xl` | 24px | Pannelli grandi, modal, container principali |
| `rounded-2xl` | 16px | Card, dropdown, blocchi contenuto |
| `rounded-xl` | 12px | Bottoni medi, input, nav item |
| `rounded-lg` | 8px | Controlli piccoli, close button |
| `rounded-md` | 6px | Arrotondamento minimale |
| `rounded-sm` | 4px | Arrotondamento sottile |

---

## Spaziatura

Tailwind default scale. Pattern ricorrenti:

### Gap e Padding

| Classe | Pixel | Uso comune |
|---|---|---|
| `gap-1.5` | 6px | Spazio tra label e input |
| `gap-2` | 8px | Elementi in riga stretti |
| `gap-2.5` | 10px | Spazio medio |
| `gap-3` | 12px | Elementi in riga standard |
| `gap-4` | 16px | Sezioni interne |
| `gap-6` | 24px | Separazione tra gruppi |
| `px-3 py-1.5` | 12/6px | Bottoni small |
| `px-5 py-2` | 20/8px | Bottoni medium |
| `px-6 py-2.5` | 24/10px | Bottoni large |
| `px-4 py-2.5` | 16/10px | Input |
| `p-8` | 32px | Padding dialog |
| `p-10` | 40px | Padding drag-drop zone |
| `px-20 py-24` | 80/96px | Margini editoriali (canvas lettura) |

### Dimensioni fisse

| Classe | Pixel | Uso |
|---|---|---|
| `w-8 h-8` | 32px | Icona/logo standard |
| `w-10 h-10` | 40px | Nav item sidebar |
| `w-12 h-12` | 48px | Bottone circolare grande, icona DragDrop |
| `h-14` | 56px | TopBar |
| `h-16` | 64px | Editor header |
| `w-16` | 64px | Sidebar |
| `h-1.5` | 6px | Progress bar |
| `w-[400px]` | 400px | Pannello chat (editor split) |
| `max-w-[640px]` | 640px | Larghezza massima contenuto lettura |
| `max-w-lg` | 32rem | Dialog |

---

## Animazioni

### Curva Spring (usata ovunque)

```css
.spring-transition {
  transition: all 0.4s cubic-bezier(0.16, 1, 0.3, 1);
}
```

Parametri: durata `0.4s`, curva "bouncy spring". Usata su hover, focus, cambi di stato.

### Keyframe Animations

```css
/* Entrata dal basso */
@keyframes fadeUp {
  from { opacity: 0; transform: translateY(16px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* Entrata dall'alto */
@keyframes fadeDown {
  from { opacity: 0; transform: translateY(-16px); }
  to   { opacity: 1; transform: translateY(0); }
}

/* Fade semplice */
@keyframes fadeIn {
  from { opacity: 0; }
  to   { opacity: 1; }
}

/* Pulsazione (loading) */
@keyframes pulse {
  0%, 100% { opacity: 1; }
  50%      { opacity: 0.5; }
}

/* Rotazione (spinner) */
@keyframes spin {
  to { transform: rotate(360deg); }
}

/* Entrata da sinistra */
@keyframes slideIn {
  from { opacity: 0; transform: translateX(-8px); }
  to   { opacity: 1; transform: translateX(0); }
}

/* Scale in (dialog) */
@keyframes scaleIn {
  from { opacity: 0; transform: scale(0.95); }
  to   { opacity: 1; transform: scale(1); }
}
```

### Feedback Interattivo

```css
/* Tutti i bottoni — micro-squeeze al click */
button:active {
  transform: scale(0.97);
}

/* Focus visibile (accessibilità) */
:focus-visible {
  outline: 2px solid var(--color-ink-900);
  outline-offset: 2px;
}
```

---

## Componenti UI

### Button

Forma pill (`rounded-full`), transizione spring, micro-squeeze al click.

**Varianti:**

| Variante | Classi |
|---|---|
| `primary` | `bg-ink-900 text-white hover:opacity-80` |
| `secondary` | `border border-ink-900 text-ink-900 hover:bg-ink-900 hover:text-white` |
| `ghost` | `text-ink-600 hover:text-ink-900 hover:bg-black/5` |
| `danger` | `bg-fn-red text-white hover:opacity-80` |

**Dimensioni:**

| Size | Classi |
|---|---|
| `sm` | `px-3 py-1.5 text-[12px] gap-1.5` |
| `md` | `px-5 py-2 text-[13px] gap-2` |
| `lg` | `px-6 py-2.5 text-[14px] gap-2` |

**Struttura:**
```
rounded-full font-medium spring-transition font-sans
+ icona opzionale (shrink-0, a sinistra)
+ disabled: opacity-50 cursor-not-allowed
```

### Card

Superficie bianca con bordo sottile e ombra craft.

```
bg-canvas-panel border border-canvas-border rounded-2xl shadow-craft
```

**Variante interactive:**
```
+ cursor-pointer hover:border-ink-200 hover:shadow-elevated spring-transition
```

### Panel

Container grande per contenuto editoriale.

```
bg-canvas-panel rounded-3xl border border-canvas-border shadow-craft
padded: px-20 py-24
```

### Badge

Chip informativo, mai interattivo.

```
rounded-full px-3 py-1 text-[12px] font-medium font-sans
```

| Variante | Classi |
|---|---|
| `default` | `bg-canvas-base border border-canvas-border text-ink-600` |
| `success` | `bg-white shadow-sm border border-canvas-border text-ink-900` |
| `warning` | `bg-canvas-base border border-fn-amber/30 text-fn-amber` |
| `error` | `bg-canvas-base border border-fn-red/30 text-fn-red` |

### FormatChip

Chip selezionabile (es. per formati di output).

```
px-4 py-1.5 rounded-full border text-[13px] font-medium font-sans flex items-center gap-2
```

| Stato | Classi |
|---|---|
| Selezionato | `bg-ink-900 text-white border-ink-900` |
| Non selezionato | `border-canvas-border text-ink-600 hover:bg-canvas-border hover:text-ink-900` |

### Input / Textarea

```
w-full bg-canvas-base border border-ink-200 rounded-lg px-4 py-2.5
text-[14px] text-ink-900 placeholder-ink-400 outline-none
focus:border-ink-900 transition-colors font-sans
```

- **Label:** `text-[12px] font-medium text-ink-600` (sopra, con `gap-1.5`)
- **Icona:** posizionata absolute left, aggiunge `pl-10` all'input
- **Errore:** bordo `border-fn-red`, testo errore `text-[12px] text-ink-900 italic`

### Dialog / Modal

**Backdrop:** `bg-black/20 backdrop-blur-[2px]`, animazione `fadeIn 0.2s`

**Pannello:**
```
bg-canvas-panel rounded-3xl border border-canvas-border shadow-elevated
w-full max-w-lg mx-4 p-8
animation: scaleIn 0.3s cubic-bezier(0.16, 1, 0.3, 1)
```

- **Titolo:** `text-[16px] font-semibold text-ink-900 tracking-tight`
- **Close button:** `p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5`
- Focus trap attivo (Tab/Shift+Tab cicla)
- Escape chiude
- Ripristina focus al close

### Callout

Citazione/evidenziazione editoriale con barra laterale.

```
border-l border-ink-900 pl-6 py-2
font-editorial italic text-xl text-ink-900
```

### ProgressBar

```
Track:  h-1.5 bg-canvas-border rounded-full overflow-hidden
Fill:   h-full bg-ink-900 rounded-full spring-transition
Label:  text-[12px] font-medium text-ink-600 (sinistra)
Value:  text-[12px] text-ink-400 (destra)
```

### Spinner

SVG custom con cerchio base (opacity 0.2) + arco rotante.

```
stroke-width: 2, strokeLinecap: round
animation: spin 1s linear infinite
```

### DragDropZone

```
border-[1.5px] border-dashed rounded-2xl p-10 cursor-pointer
flex flex-col items-center justify-center text-center
```

| Stato | Classi |
|---|---|
| Default | `border-canvas-border hover:border-ink-300 hover:bg-black/[0.01]` |
| Drag over | `border-ink-600 bg-black/[0.02]` |

Icona centrale in cerchio:
```
w-12 h-12 rounded-full bg-canvas-panel border border-canvas-border shadow-craft
hover: scale-105 shadow-elevated
drag: scale-110 shadow-elevated
```

---

## Layout

### Struttura Generale

```
App (full screen, min-h-screen)
├── Sidebar (w-16, shrink-0, border-r) ← nascosta nel corso studio
└── Main Area (flex-1, min-w-0)
    ├── Dot Grid Background (absolute, pointer-events-none)
    ├── TopBar (h-14) ← nascosta su studio/home
    └── Content (flex-1, overflow-y-auto)
```

### Sidebar

- Larghezza: `w-16` (64px)
- Background: `bg-canvas-panel`
- Bordo: `border-r border-canvas-border`
- Layout: flex column, items-center, py-4, gap-6

**Logo:** `w-8 h-8 rounded-lg bg-ink-900` con lettera "v" in Newsreader italic bianca

**Nav Item:**
```
w-10 h-10 rounded-xl flex items-center justify-center spring-transition
Attivo:   text-ink-900 shadow-sm bg-white border border-canvas-border
Inattivo: text-ink-400 hover:text-ink-900 hover:bg-black/5
```

### TopBar

- Altezza: `h-14` (56px)
- Backdrop: `bg-canvas-panel/80 backdrop-blur-md`
- Bordo: `border-b border-canvas-border`
- Search shortcut: `Cmd+K` (Mac) / `Ctrl+K` (Win)

### Editor Header

- Altezza: `h-16` (64px)
- Struttura: `Back | Title + FormatBadge | Centro: ChapterSelector | Destra: ExportControls`
- Backdrop: `bg-canvas-panel/80 backdrop-blur-md`
- Titolo: `font-editorial text-[15px] font-medium` (editabile)
- Format badge: `text-[10px] uppercase tracking-[0.2em]`

### Editor Canvas (Split View)

```
Pannello sinistro (chat): w-[400px], border-r border-canvas-border
Pannello destro (contenuto): flex-1
```

**Area contenuto editoriale:**
```
px-20 py-24 max-w-[640px]
font-editorial text-[19px] leading-[1.65]
```

---

## Pattern Chat

### Messaggio Utente (allineato a destra)

```
max-w-[75%] ml-auto
bg-white border border-canvas-border shadow-craft
rounded-2xl rounded-br-sm
px-5 py-3
text-[14px] text-ink-900 font-medium
```

Nota: `rounded-br-sm` crea la "coda" del fumetto in basso a destra.

### Messaggio Assistente (allineato a sinistra)

```
max-w-[90%]
text-ink-900 text-[16px] leading-[1.6] font-editorial
```

Se contiene opzioni:
```
text-[15px] leading-relaxed
```

---

## Icone

- **Libreria:** Lucide React v0.563.0
- **Override globale:** tutti gli SVG con classe `.lucide` forzati a `stroke-width: 1.5px !important`
- **Dimensioni tipiche:** `size={16}` a `size={20}`
- **Colore:** ereditato dal testo (`currentColor`)

```css
svg.lucide {
  stroke-width: 1.5px !important;
}
```

---

## Scrollbar

Ultra sottile, quasi invisibile:

```css
::-webkit-scrollbar {
  width: 4px;
  height: 4px;
}
::-webkit-scrollbar-track {
  background: transparent;
}
::-webkit-scrollbar-thumb {
  background: var(--color-canvas-border);
  border-radius: 4px;
}
```

Per nascondere completamente:
```css
.hide-scroll {
  -ms-overflow-style: none;
  scrollbar-width: none;
}
.hide-scroll::-webkit-scrollbar {
  display: none;
}
```

---

## Selezione Testo

```css
::selection {
  background-color: var(--color-canvas-border);
  color: var(--color-ink-900);
}
```

Highlight sottile, non colorato.

---

## Pattern Speciali

### Dot Grid Background

Pattern puntinato decorativo per lo sfondo della dashboard:

```css
.dot-grid {
  background-image: radial-gradient(
    circle,
    rgba(20, 20, 19, 0.09) 1px,
    transparent 1px
  );
  background-size: 24px 24px;
}
```

---

## Mappa File

| File | Contenuto |
|---|---|
| `frontend/src/index.css` | Theme tokens, base layer, animazioni, utility |
| `frontend/src/components/ui/Button.tsx` | Button component |
| `frontend/src/components/ui/Card.tsx` | Card component |
| `frontend/src/components/ui/Panel.tsx` | Panel component |
| `frontend/src/components/ui/Badge.tsx` | Badge component |
| `frontend/src/components/ui/Input.tsx` | Input + Textarea |
| `frontend/src/components/ui/Dialog.tsx` | Dialog/Modal |
| `frontend/src/components/ui/Callout.tsx` | Callout citazione |
| `frontend/src/components/ui/Spinner.tsx` | Loading spinner |
| `frontend/src/components/ui/ProgressBar.tsx` | Barra progresso |
| `frontend/src/components/ui/FormatChip.tsx` | Chip selezionabile |
| `frontend/src/components/ui/DragDropZone.tsx` | Zona drag & drop file |
| `frontend/src/components/navigation/` | Sidebar, TopBar |
| `frontend/src/components/studio/` | EditorHeader, LivePreview |
| `frontend/src/components/chat/` | MessageBubble, FloatingChat |
| `frontend/src/layouts/` | AppLayout |
| `workbench/ui_prototypes/hr/hr_ui_peak_premium.html` | Prototipo design reference |

---

## Anti-Pattern (cosa NON fare)

1. **Mai usare colori saturi come sfondo** — niente `bg-blue-500`, `bg-green-100`. Solo `canvas-base`, `canvas-panel`, `black/5`.
2. **Mai mescolare font** — Inter per UI, Newsreader per contenuto. Punto.
3. **Mai bordi spessi** — solo `border` (1px) o `border-[1.5px]` per dashed. Mai `border-2` o superiore.
4. **Mai ombre dure** — solo i tre livelli definiti (craft, interaction, elevated). Mai `shadow-lg` di Tailwind.
5. **Mai angoli vivi su elementi grandi** — minimo `rounded-lg`, preferibile `rounded-2xl` o `rounded-3xl`.
6. **Mai testo grigio chiaro su sfondo grigio** — rispettare la scala ink (900, 600, 400).
7. **Mai animazioni lineari** — sempre la curva spring `cubic-bezier(0.16, 1, 0.3, 1)`.
8. **Mai icone con stroke diverso da 1.5px** — il CSS globale lo forza, non sovrascriverlo.
9. **Mai scrollbar grandi** — max 4px di larghezza.
10. **Mai responsive/mobile** — il design e solo desktop.
