import { useState, useCallback, useRef, useEffect } from 'react';
import { Bold, Italic, Underline, Strikethrough, Code, Link as LinkIcon, Sparkles, Send, X, Type, ALargeSmall, ChevronDown, Loader2 } from 'lucide-react';
import type { Editor } from '@tiptap/react';

const AI_PRESETS = [
  { label: 'Riscrivi', instruction: 'Riscrivi questo testo mantenendo lo stesso significato' },
  { label: 'Espandi', instruction: 'Espandi questo testo con più dettagli ed esempi' },
  { label: 'Semplifica', instruction: 'Semplifica questo testo usando un linguaggio più semplice' },
  { label: 'Cambia tono', instruction: 'Rendi questo testo più formale e professionale' },
];

const SYSTEM_FONTS = [
  { label: 'Serif', fonts: [
    { value: 'Georgia, serif', label: 'Georgia' },
    { value: 'Times New Roman, Times, serif', label: 'Times New Roman' },
    { value: 'Cambria, serif', label: 'Cambria' },
    { value: 'Garamond, serif', label: 'Garamond' },
    { value: 'Palatino Linotype, Book Antiqua, Palatino, serif', label: 'Palatino' },
    { value: 'Book Antiqua, Palatino, serif', label: 'Book Antiqua' },
  ]},
  { label: 'Sans-Serif', fonts: [
    { value: 'Arial, Helvetica, sans-serif', label: 'Arial' },
    { value: 'Calibri, sans-serif', label: 'Calibri' },
    { value: 'Verdana, Geneva, sans-serif', label: 'Verdana' },
    { value: 'Tahoma, Geneva, sans-serif', label: 'Tahoma' },
    { value: 'Trebuchet MS, sans-serif', label: 'Trebuchet MS' },
    { value: 'Segoe UI, sans-serif', label: 'Segoe UI' },
    { value: 'Helvetica, Arial, sans-serif', label: 'Helvetica' },
  ]},
  { label: 'Monospace', fonts: [
    { value: 'Courier New, Courier, monospace', label: 'Courier New' },
    { value: 'Consolas, monospace', label: 'Consolas' },
    { value: 'Lucida Console, Monaco, monospace', label: 'Lucida Console' },
  ]},
];

const TEXT_SIZES = [
  { value: '12px', label: '12' },
  { value: '14px', label: '14' },
  { value: '16px', label: '16' },
  { value: '18px', label: '18' },
  { value: '20px', label: '20' },
  { value: '24px', label: '24' },
  { value: '28px', label: '28' },
  { value: '32px', label: '32' },
  { value: '36px', label: '36' },
  { value: '48px', label: '48' },
];

interface BlockBubbleMenuProps {
  editor: Editor;
  onAIRewrite?: (selectedText: string, instructions: string) => void;
  isAILoading?: boolean;
}

export function BlockBubbleMenu({ editor, onAIRewrite, isAILoading }: BlockBubbleMenuProps) {
  const [showAI, setShowAI] = useState(false);
  const [showFont, setShowFont] = useState(false);
  const [showSize, setShowSize] = useState(false);
  const [aiText, setAiText] = useState('');
  const aiInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    if (showAI) aiInputRef.current?.focus();
  }, [showAI]);

  const getSelectedText = useCallback(() => {
    const { from, to } = editor.state.selection;
    return editor.state.doc.textBetween(from, to, ' ');
  }, [editor]);

  const handleAISubmit = useCallback((instructions: string) => {
    const text = getSelectedText();
    if (!text || !onAIRewrite) return;
    onAIRewrite(text, instructions);
    setShowAI(false);
    setAiText('');
  }, [getSelectedText, onAIRewrite]);

  const setLink = useCallback(() => {
    const previousUrl = editor.getAttributes('link').href as string | undefined;
    const url = window.prompt('URL', previousUrl ?? 'https://');
    if (url === null) return;
    if (url === '') {
      editor.chain().focus().extendMarkRange('link').unsetLink().run();
      return;
    }
    editor.chain().focus().extendMarkRange('link').setLink({ href: url }).run();
  }, [editor]);

  // Read current font family from editor state
  const currentFont = (editor.getAttributes('textStyle').fontFamily as string) || '';
  const currentFontLabel = SYSTEM_FONTS
    .flatMap(g => g.fonts)
    .find(f => f.value === currentFont)?.label || 'Font';

  // Read current font size from editor state
  const currentSize = (editor.getAttributes('textStyle').fontSize as string) || '';
  const currentSizeLabel = currentSize ? currentSize.replace('px', '') : '—';

  const closeDropdowns = useCallback(() => {
    setShowFont(false);
    setShowSize(false);
  }, []);

  const handleSetFont = useCallback((fontFamily: string) => {
    editor.chain().focus().setFontFamily(fontFamily).run();
    setShowFont(false);
  }, [editor]);

  const handleSetSize = useCallback((fontSize: string) => {
    editor.chain().focus().setFontSize(fontSize).run();
    setShowSize(false);
  }, [editor]);

  return (
    <div onMouseDown={(e) => e.preventDefault()}>
      <div className="bg-ink-900 text-white rounded-xl shadow-elevated flex items-center px-1.5 py-1 gap-0.5">
        {/* Font selector (per-selection) */}
        <div className="relative">
          <button
            onClick={() => { setShowFont(!showFont); setShowSize(false); setShowAI(false); }}
            className={`flex items-center gap-1 px-2 py-1 rounded text-[12px] font-medium spring-transition ${showFont ? 'bg-white/20' : 'hover:bg-white/10'}`}
            title="Font"
          >
            <Type size={13} />
            <span className="max-w-[90px] truncate">{currentFontLabel}</span>
            <ChevronDown size={10} />
          </button>
          {showFont && (
            <div className="absolute left-0 top-full mt-1.5 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated py-1 w-52 z-50 max-h-[320px] overflow-y-auto" style={{ animation: 'fadeUp 0.1s ease-out' }}>
              {SYSTEM_FONTS.map(group => (
                <div key={group.label}>
                  <div className="px-3 pt-2 pb-1 text-[10px] uppercase tracking-widest text-ink-400 font-semibold font-sans">
                    {group.label}
                  </div>
                  {group.fonts.map(f => (
                    <button
                      key={f.value}
                      onClick={() => handleSetFont(f.value)}
                      className={`w-full text-left px-3 py-1.5 text-[13px] spring-transition ${
                        currentFont === f.value
                          ? 'text-ink-900 bg-canvas-base font-medium'
                          : 'text-ink-600 hover:text-ink-900 hover:bg-canvas-base'
                      }`}
                      style={{ fontFamily: f.value }}
                    >
                      {f.label}
                    </button>
                  ))}
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Text size selector (per-selection) */}
        <div className="relative">
          <button
            onClick={() => { setShowSize(!showSize); setShowFont(false); setShowAI(false); }}
            className={`flex items-center gap-1 px-2 py-1 rounded text-[12px] font-medium spring-transition ${showSize ? 'bg-white/20' : 'hover:bg-white/10'}`}
            title="Dimensione testo"
          >
            <ALargeSmall size={14} />
            <span>{currentSizeLabel}</span>
            <ChevronDown size={10} />
          </button>
          {showSize && (
            <div className="absolute left-0 top-full mt-1.5 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated py-1 w-28 z-50 max-h-[280px] overflow-y-auto" style={{ animation: 'fadeUp 0.1s ease-out' }}>
              {TEXT_SIZES.map(s => (
                <button
                  key={s.value}
                  onClick={() => handleSetSize(s.value)}
                  className={`w-full text-left px-3 py-1.5 text-[13px] font-medium spring-transition ${
                    currentSize === s.value
                      ? 'text-ink-900 bg-canvas-base'
                      : 'text-ink-600 hover:text-ink-900 hover:bg-canvas-base'
                  }`}
                >
                  {s.label}
                </button>
              ))}
            </div>
          )}
        </div>

        <div className="w-px h-4 bg-white/20 mx-0.5" />

        {/* Formatting marks — available for all blocks including headings */}
        <Btn active={editor.isActive('bold')} onClick={() => editor.chain().focus().toggleBold().run()} title="Grassetto (⌘B)">
          <Bold size={14} />
        </Btn>
        <Btn active={editor.isActive('italic')} onClick={() => editor.chain().focus().toggleItalic().run()} title="Corsivo (⌘I)">
          <Italic size={14} />
        </Btn>
        <Btn active={editor.isActive('underline')} onClick={() => editor.chain().focus().toggleUnderline().run()} title="Sottolineato (⌘U)">
          <Underline size={14} />
        </Btn>
        <Btn active={editor.isActive('strike')} onClick={() => editor.chain().focus().toggleStrike().run()} title="Barrato">
          <Strikethrough size={14} />
        </Btn>
        <Btn active={editor.isActive('code')} onClick={() => editor.chain().focus().toggleCode().run()} title="Codice">
          <Code size={14} />
        </Btn>
        <Btn active={editor.isActive('link')} onClick={setLink} title="Link">
          <LinkIcon size={14} />
        </Btn>

        {onAIRewrite && (
          <>
            <div className="w-px h-4 bg-white/20 mx-0.5" />
            <Btn active={showAI} onClick={() => { setShowAI(!showAI); closeDropdowns(); }} title="Modifica con AI">
              <Sparkles size={14} />
            </Btn>
          </>
        )}
      </div>

      {showAI && (
        <div
          className="mt-2 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated p-3 w-80"
          style={{ animation: 'fadeUp 0.15s ease-out' }}
        >
          {isAILoading ? (
            <div className="flex items-center gap-2.5 py-2 justify-center">
              <Loader2 size={16} className="animate-spin text-ink-400" />
              <span className="text-[13px] text-ink-500 font-sans">Riscrivendo...</span>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap gap-1.5 mb-3">
                {AI_PRESETS.map((p) => (
                  <button
                    key={p.label}
                    onClick={() => handleAISubmit(p.instruction)}
                    className="px-2.5 py-1 text-[11px] font-medium rounded-full bg-canvas-base border border-canvas-border text-ink-600 hover:text-ink-900 hover:border-ink-400 spring-transition font-sans"
                  >
                    {p.label}
                  </button>
                ))}
              </div>

              <div className="flex items-center gap-2">
                <input
                  ref={aiInputRef}
                  type="text"
                  value={aiText}
                  onChange={(e) => setAiText(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' && aiText.trim()) {
                      e.preventDefault();
                      handleAISubmit(aiText.trim());
                    }
                    if (e.key === 'Escape') {
                      e.preventDefault();
                      setShowAI(false);
                      setAiText('');
                    }
                  }}
                  placeholder="Istruzione personalizzata..."
                  className="flex-1 text-[13px] text-ink-900 placeholder-ink-400 outline-none bg-transparent font-sans"
                />
                <button
                  onClick={() => aiText.trim() && handleAISubmit(aiText.trim())}
                  disabled={!aiText.trim()}
                  className="w-7 h-7 rounded-full flex items-center justify-center bg-ink-900 text-white hover:opacity-80 spring-transition disabled:opacity-40 shrink-0"
                >
                  <Send size={12} />
                </button>
                <button
                  onClick={() => { setShowAI(false); setAiText(''); }}
                  className="w-7 h-7 rounded-full flex items-center justify-center text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition shrink-0"
                >
                  <X size={12} />
                </button>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function Btn({ active, onClick, title, children }: { active: boolean; onClick: () => void; title: string; children: React.ReactNode }) {
  return (
    <button onClick={onClick} title={title} className={`p-1.5 rounded spring-transition ${active ? 'bg-white/20' : 'hover:bg-white/10'}`}>
      {children}
    </button>
  );
}
