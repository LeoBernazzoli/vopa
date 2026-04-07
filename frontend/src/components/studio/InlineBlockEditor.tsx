import { useRef, useEffect, useCallback } from 'react';
import { useEditor, EditorContent } from '@tiptap/react';
import { BubbleMenu } from '@tiptap/react/menus';
import StarterKit from '@tiptap/starter-kit';
import Link from '@tiptap/extension-link';
import { TextStyle, FontFamily, FontSize } from '@tiptap/extension-text-style';
import { BlockBubbleMenu } from './BlockBubbleMenu.tsx';

interface InlineBlockEditorProps {
  blockId: string;
  html: string;
  editorClass: string;
  isHeading?: boolean;
  onBlurSave: (blockId: string, newHtml: string) => void;
  onAIRewrite?: (selectedText: string, instructions: string) => void;
  isAILoading?: boolean;
}

export function InlineBlockEditor({
  blockId,
  html,
  editorClass,
  isHeading = false,
  onBlurSave,
  onAIRewrite,
  isAILoading,
}: InlineBlockEditorProps) {
  const isDirtyRef = useRef(false);
  const saveTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const wrapperRef = useRef<HTMLDivElement>(null);

  const extensions = isHeading
    ? [
        StarterKit.configure({
          heading: false,
          blockquote: false,
          codeBlock: false,
          horizontalRule: false,
          bulletList: false,
          orderedList: false,
          listItem: false,
          link: false,
        }),
        Link.configure({
          openOnClick: false,
          HTMLAttributes: { class: 'underline text-ink-900' },
        }),
        TextStyle,
        FontFamily,
        FontSize,
      ]
    : [
        StarterKit.configure({
          heading: false,
          blockquote: false,
          codeBlock: false,
          horizontalRule: false,
          link: false,
        }),
        Link.configure({
          openOnClick: false,
          HTMLAttributes: { class: 'underline text-ink-900' },
        }),
        TextStyle,
        FontFamily,
        FontSize,
      ];

  const editor = useEditor({
    extensions,
    content: html,
    editorProps: {
      attributes: {
        class: `outline-none ${editorClass}`,
      },
    },
    autofocus: false,
  });

  // Track dirty state
  useEffect(() => {
    if (!editor) return;
    const handler = () => { isDirtyRef.current = true; };
    editor.on('update', handler);
    return () => { editor.off('update', handler); };
  }, [editor]);

  // Auto-save on blur
  const doSave = useCallback(() => {
    if (!editor || !isDirtyRef.current) return;
    const content = editor.getHTML();
    onBlurSave(blockId, content);
    isDirtyRef.current = false;
  }, [editor, blockId, onBlurSave]);

  useEffect(() => {
    if (!editor) return;

    const handleBlur = ({ event }: { event: FocusEvent }) => {
      // If focus moves to something inside our wrapper (BubbleMenu AI input), skip save
      const related = event?.relatedTarget as HTMLElement | null;
      if (related && wrapperRef.current?.contains(related)) return;

      if (!isDirtyRef.current) return;
      saveTimerRef.current = setTimeout(doSave, 300);
    };

    const handleFocus = () => {
      if (saveTimerRef.current) {
        clearTimeout(saveTimerRef.current);
        saveTimerRef.current = null;
      }
    };

    editor.on('blur', handleBlur);
    editor.on('focus', handleFocus);
    return () => {
      editor.off('blur', handleBlur);
      editor.off('focus', handleFocus);
      if (saveTimerRef.current) {
        clearTimeout(saveTimerRef.current);
      }
    };
  }, [editor, doSave]);

  // Sync content from outside (e.g. after AI rewrite)
  useEffect(() => {
    if (!editor) return;
    if (editor.isFocused) return;
    const currentHtml = editor.getHTML();
    if (currentHtml !== html) {
      editor.commands.setContent(html, false);
      isDirtyRef.current = false;
    }
  }, [html, editor]);

  if (!editor) return null;

  return (
    <div ref={wrapperRef}>
      <BubbleMenu
        editor={editor}
        tippyOptions={{
          duration: 100,
          placement: 'top',
          appendTo: () => document.body,
        }}
      >
        <BlockBubbleMenu
          editor={editor}
          onAIRewrite={onAIRewrite}
          isAILoading={isAILoading}
        />
      </BubbleMenu>
      <EditorContent editor={editor} />
    </div>
  );
}
