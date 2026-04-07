import { useState, useRef, useEffect } from 'react';
import {
  Plus,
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
} from 'lucide-react';
import type { BlockType } from './BlockInsertMenu.tsx';

interface BlockInsertLineProps {
  onInsert: (blockType: BlockType) => void;
}

const CONTENT_BLOCKS = [
  { type: 'paragraph' as BlockType, label: 'Testo', description: 'Paragrafo di testo semplice', icon: <AlignLeft size={18} /> },
  { type: 'heading' as BlockType, label: 'Titolo', description: 'Intestazione di sezione', icon: <Heading size={18} /> },
  { type: 'image' as BlockType, label: 'Immagine', description: 'Upload o incolla un\'immagine', icon: <Image size={18} /> },
  { type: 'doc_image' as BlockType, label: 'Dal documento', description: 'Scegli tra le immagini estratte', icon: <FileImage size={18} /> },
  { type: 'ai_image' as BlockType, label: 'Immagine AI', description: 'Genera un\'immagine con l\'AI', icon: <Sparkles size={18} /> },
  { type: 'video' as BlockType, label: 'Video', description: 'Embed da YouTube, Vimeo', icon: <Play size={18} /> },
  { type: 'columns' as BlockType, label: 'Colonne', description: 'Layout a 2 o 3 colonne', icon: <Columns2 size={18} /> },
  { type: 'callout' as BlockType, label: 'Citazione', description: 'Blocco citazione evidenziato', icon: <Quote size={18} /> },
];

const EXERCISE_BLOCKS = [
  { type: 'quiz_mc' as BlockType, label: 'Scelta multipla', description: 'Domanda con opzioni a risposta singola', icon: <CircleDot size={18} /> },
  { type: 'quiz_mr' as BlockType, label: 'Risposta multipla', description: 'Domanda con più risposte corrette', icon: <CheckSquare size={18} /> },
  { type: 'quiz_tf' as BlockType, label: 'Vero o Falso', description: 'Affermazione da valutare', icon: <ToggleLeft size={18} /> },
  { type: 'quiz_open' as BlockType, label: 'Domanda aperta', description: 'Risposta libera con rubrica', icon: <MessageSquare size={18} /> },
  { type: 'quiz_match' as BlockType, label: 'Abbinamento', description: 'Collega elementi corrispondenti', icon: <Link2 size={18} /> },
  { type: 'quiz_fill' as BlockType, label: 'Riempi gli spazi', description: 'Testo con parole da completare', icon: <PenLine size={18} /> },
];

export function BlockInsertLine({ onInsert }: BlockInsertLineProps) {
  const [open, setOpen] = useState(false);
  const [flipUp, setFlipUp] = useState(false);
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

  return (
    <div className="relative group/insert py-3 -my-3" ref={menuRef}>
      {/* Horizontal line + button, visible on hover — large click area */}
      <div className={`flex items-center gap-0 ${open ? 'opacity-100' : 'opacity-0 group-hover/insert:opacity-100'} spring-transition`}>
        <div className="flex-1 h-px bg-canvas-border" />
        <button
          onClick={() => {
            if (!open) {
              const rect = menuRef.current?.getBoundingClientRect();
              if (rect) setFlipUp(window.innerHeight - rect.bottom < 440);
            }
            setOpen(!open);
          }}
          className={`shrink-0 w-8 h-8 rounded-full flex items-center justify-center spring-transition ${
            open
              ? 'bg-ink-900 text-white'
              : 'bg-canvas-base border border-canvas-border text-ink-400 hover:text-ink-900 hover:border-ink-400'
          }`}
        >
          <Plus size={16} className={`spring-transition ${open ? 'rotate-45' : ''}`} />
        </button>
        <div className="flex-1 h-px bg-canvas-border" />
      </div>

      {/* Menu popover */}
      {open && (
        <div
          className={`absolute left-1/2 -translate-x-1/2 ${flipUp ? 'bottom-full mb-1' : 'top-full mt-1'} bg-canvas-panel border border-canvas-border rounded-2xl shadow-elevated w-72 z-50 overflow-hidden`}
          style={{ animation: `${flipUp ? 'fadeDown' : 'fadeUp'} 0.12s ease-out` }}
        >
          <div className="max-h-[420px] overflow-y-auto py-2">
            <div className="px-4 pt-2 pb-1.5">
              <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Blocchi</span>
            </div>
            {CONTENT_BLOCKS.map(block => (
              <button
                key={block.type}
                onClick={() => { onInsert(block.type); setOpen(false); }}
                className="w-full flex items-center gap-3 px-4 py-2.5 text-left hover:bg-canvas-base spring-transition"
              >
                <span className="text-ink-400 shrink-0">{block.icon}</span>
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-ink-900">{block.label}</div>
                  <div className="text-[11px] text-ink-400 truncate">{block.description}</div>
                </div>
              </button>
            ))}
            <div className="mx-4 my-1.5 border-t border-canvas-border" />
            <div className="px-4 pt-2 pb-1.5">
              <span className="text-[10px] uppercase tracking-[0.15em] font-semibold text-ink-400 font-sans">Esercizi</span>
            </div>
            {EXERCISE_BLOCKS.map(block => (
              <button
                key={block.type}
                onClick={() => { onInsert(block.type); setOpen(false); }}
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
