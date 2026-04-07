/**
 * Legacy BlockRichEditor — kept for CourseStudioPage compatibility.
 * New code should use InlineBlockEditor instead.
 */
import { useEditor, EditorContent } from '@tiptap/react';
import StarterKit from '@tiptap/starter-kit';
import { useCallback, useEffect } from 'react';
import { Check, X, Bold, Italic, Code, Link as LinkIcon } from 'lucide-react';

interface BlockRichEditorProps {
  html: string;
  onSave: (newHtml: string) => void;
  onCancel: () => void;
  className?: string;
}

export function BlockRichEditor({ html, onSave, onCancel, className = '' }: BlockRichEditorProps) {
  const editor = useEditor({
    extensions: [
      StarterKit.configure({
        heading: false,
        blockquote: false,
        codeBlock: false,
        horizontalRule: false,
      }),
    ],
    content: html,
    editorProps: {
      attributes: {
        class: `outline-none ${className}`,
      },
    },
    autofocus: 'end',
  });

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') { e.preventDefault(); onCancel(); }
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); if (editor) onSave(editor.getHTML()); }
    };
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [editor, onSave, onCancel]);

  const handleSave = useCallback(() => { if (editor) onSave(editor.getHTML()); }, [editor, onSave]);

  const setLink = useCallback(() => {
    if (!editor) return;
    const previousUrl = editor.getAttributes('link').href as string | undefined;
    const url = window.prompt('URL', previousUrl ?? 'https://');
    if (url === null) return;
    if (url === '') { editor.chain().focus().extendMarkRange('link').unsetLink().run(); return; }
    editor.chain().focus().extendMarkRange('link').setLink({ href: url }).run();
  }, [editor]);

  if (!editor) return null;

  return (
    <div className="relative">
      <div className="bg-canvas-base border border-canvas-border rounded-xl overflow-hidden focus-within:border-ink-900 spring-transition">
        <div className="flex items-center gap-0.5 px-3 py-2 border-b border-canvas-border bg-canvas-panel">
          <TBtn active={editor.isActive('bold')} onClick={() => editor.chain().focus().toggleBold().run()} title="Grassetto"><Bold size={14} /></TBtn>
          <TBtn active={editor.isActive('italic')} onClick={() => editor.chain().focus().toggleItalic().run()} title="Corsivo"><Italic size={14} /></TBtn>
          <TBtn active={editor.isActive('code')} onClick={() => editor.chain().focus().toggleCode().run()} title="Codice"><Code size={14} /></TBtn>
          <div className="w-px h-4 bg-canvas-border mx-1" />
          <TBtn active={editor.isActive('link')} onClick={setLink} title="Link"><LinkIcon size={14} /></TBtn>
        </div>
        <div className="p-4"><EditorContent editor={editor} /></div>
      </div>
      <div className="flex gap-2 mt-3">
        <button onClick={handleSave} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-medium rounded-full bg-ink-900 text-white hover:opacity-80 spring-transition font-sans"><Check size={14} /> Salva</button>
        <button onClick={onCancel} className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[12px] font-medium rounded-full text-ink-600 hover:text-ink-900 hover:bg-black/5 spring-transition font-sans"><X size={14} /> Annulla</button>
      </div>
    </div>
  );
}

function TBtn({ active, onClick, title, children }: { active: boolean; onClick: () => void; title: string; children: React.ReactNode }) {
  return <button onClick={onClick} title={title} className={`p-1.5 rounded spring-transition ${active ? 'bg-ink-900/10 text-ink-900' : 'text-ink-400 hover:text-ink-900 hover:bg-ink-900/5'}`}>{children}</button>;
}
