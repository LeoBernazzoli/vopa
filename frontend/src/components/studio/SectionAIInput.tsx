import { useState, useRef, useEffect } from 'react';
import { Send, X, Loader2 } from 'lucide-react';

interface SectionAIInputProps {
  /** Section title for context */
  sectionTitle: string;
  /** Called when user submits instructions */
  onSubmit: (instructions: string) => void;
  /** Called when user cancels */
  onCancel: () => void;
  /** Whether the AI is currently processing */
  isLoading: boolean;
}

export function SectionAIInput({ sectionTitle, onSubmit, onCancel, isLoading }: SectionAIInputProps) {
  const [value, setValue] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onCancel();
      }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [onCancel]);

  const handleSubmit = () => {
    const text = value.trim();
    if (!text || isLoading) return;
    onSubmit(text);
  };

  return (
    <div
      className="my-4 bg-canvas-base border border-canvas-border rounded-xl p-4"
      style={{ animation: 'fadeUp 0.25s cubic-bezier(0.16, 1, 0.3, 1)' }}
    >
      <div className="text-[11px] font-sans font-medium text-ink-400 mb-2">
        Come vuoi modificare "{sectionTitle}"?
      </div>
      <div className="flex items-end gap-2">
        <textarea
          ref={inputRef}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              handleSubmit();
            }
          }}
          placeholder="Es: Rendi più conciso, Aggiungi un esempio pratico, Semplifica il linguaggio..."
          rows={2}
          disabled={isLoading}
          className="flex-1 bg-transparent text-[13px] text-ink-900 placeholder-ink-400 outline-none resize-none font-sans leading-relaxed disabled:opacity-50"
        />
        <div className="flex gap-1.5 shrink-0 mb-0.5">
          <button
            onClick={handleSubmit}
            disabled={isLoading || !value.trim()}
            className="w-8 h-8 rounded-full flex items-center justify-center bg-ink-900 text-white hover:opacity-80 spring-transition disabled:opacity-40"
          >
            {isLoading ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />}
          </button>
          <button
            onClick={onCancel}
            disabled={isLoading}
            className="w-8 h-8 rounded-full flex items-center justify-center text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition disabled:opacity-40"
          >
            <X size={14} />
          </button>
        </div>
      </div>
    </div>
  );
}
