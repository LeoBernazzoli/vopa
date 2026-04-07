import { useState, useRef, useEffect } from 'react';
import {
  AlignLeft,
  Heading,
  Image,
  FileImage,
  Sparkles,
  Play,
  Columns2,
  Quote,
  CircleDot,
  CheckSquare,
  ToggleLeft,
  MessageSquare,
  Link2,
  PenLine,
  Plus,
} from 'lucide-react';

export type BlockType =
  | 'paragraph'
  | 'heading'
  | 'image'
  | 'doc_image'
  | 'ai_image'
  | 'video'
  | 'columns'
  | 'callout'
  | 'quiz_mc'
  | 'quiz_mr'
  | 'quiz_tf'
  | 'quiz_open'
  | 'quiz_match'
  | 'quiz_fill';

interface BlockOption {
  type: BlockType;
  label: string;
  description: string;
  icon: React.ReactNode;
}

const CONTENT_BLOCKS: BlockOption[] = [
  { type: 'paragraph', label: 'Testo', description: 'Paragrafo di testo semplice', icon: <AlignLeft size={18} /> },
  { type: 'heading', label: 'Titolo', description: 'Intestazione di sezione', icon: <Heading size={18} /> },
  { type: 'image', label: 'Immagine', description: 'Upload o incolla un\'immagine', icon: <Image size={18} /> },
  { type: 'doc_image', label: 'Dal documento', description: 'Scegli tra le immagini estratte', icon: <FileImage size={18} /> },
  { type: 'ai_image', label: 'Immagine AI', description: 'Genera un\'immagine con l\'AI', icon: <Sparkles size={18} /> },
  { type: 'video', label: 'Video', description: 'Embed da YouTube, Vimeo', icon: <Play size={18} /> },
  { type: 'columns', label: 'Colonne', description: 'Layout a 2 o 3 colonne', icon: <Columns2 size={18} /> },
  { type: 'callout', label: 'Citazione', description: 'Blocco citazione evidenziato', icon: <Quote size={18} /> },
];

const EXERCISE_BLOCKS: BlockOption[] = [
  { type: 'quiz_mc', label: 'Scelta multipla', description: 'Domanda con opzioni a risposta singola', icon: <CircleDot size={18} /> },
  { type: 'quiz_mr', label: 'Risposta multipla', description: 'Domanda con più risposte corrette', icon: <CheckSquare size={18} /> },
  { type: 'quiz_tf', label: 'Vero o Falso', description: 'Affermazione da valutare', icon: <ToggleLeft size={18} /> },
  { type: 'quiz_open', label: 'Domanda aperta', description: 'Risposta libera con rubrica', icon: <MessageSquare size={18} /> },
  { type: 'quiz_match', label: 'Abbinamento', description: 'Collega elementi corrispondenti', icon: <Link2 size={18} /> },
  { type: 'quiz_fill', label: 'Riempi gli spazi', description: 'Testo con parole da completare', icon: <PenLine size={18} /> },
];

interface BlockInsertMenuProps {
  onInsert: (blockType: BlockType) => void;
}

export function BlockInsertMenu({ onInsert }: BlockInsertMenuProps) {
  const [open, setOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const handleClickOutside = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClickOutside);
    return () => document.removeEventListener('mousedown', handleClickOutside);
  }, [open]);

  const handleSelect = (type: BlockType) => {
    onInsert(type);
    setOpen(false);
  };

  return (
    <div className="relative" ref={menuRef}>
      <button
        onClick={() => setOpen(!open)}
        className="font-sans text-[13px] font-medium text-ink-400 hover:text-ink-900 spring-transition flex items-center gap-2 px-4 py-2.5 rounded-xl border border-dashed border-canvas-border hover:border-ink-400 hover:bg-canvas-base"
      >
        <Plus size={16} /> Aggiungi blocco
      </button>

      {open && (
        <div
          className="absolute bottom-full left-1/2 -translate-x-1/2 mb-2 bg-canvas-panel border border-canvas-border rounded-2xl shadow-elevated w-72 z-50 overflow-hidden"
          style={{ animation: 'fadeUp 0.15s ease-out' }}
        >
          <div className="max-h-[480px] overflow-y-auto py-2">
            {/* Content blocks */}
            <div className="px-4 pt-2 pb-1.5">
              <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">
                Blocchi
              </span>
            </div>
            {CONTENT_BLOCKS.map(block => (
              <button
                key={block.type}
                onClick={() => handleSelect(block.type)}
                className="w-full flex items-center gap-3 px-4 py-2.5 text-left hover:bg-canvas-base spring-transition"
              >
                <span className="text-ink-400 shrink-0">{block.icon}</span>
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-ink-900">{block.label}</div>
                  <div className="text-[11px] text-ink-400 truncate">{block.description}</div>
                </div>
              </button>
            ))}

            {/* Divider */}
            <div className="mx-4 my-1.5 border-t border-canvas-border" />

            {/* Exercise blocks */}
            <div className="px-4 pt-2 pb-1.5">
              <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">
                Esercizi
              </span>
            </div>
            {EXERCISE_BLOCKS.map(block => (
              <button
                key={block.type}
                onClick={() => handleSelect(block.type)}
                className="w-full flex items-center gap-3 px-4 py-2.5 text-left hover:bg-canvas-base spring-transition"
              >
                <span className="text-ink-400 shrink-0">{block.icon}</span>
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-ink-900">{block.label}</div>
                  <div className="text-[11px] text-ink-400 truncate">{block.description}</div>
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
