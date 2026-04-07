import { LivePreview } from './LivePreview.tsx';
import type { DocumentJson } from '../../types/documentJson';
import type { BlockAction } from './BlockHoverHandle.tsx';
import type { BlockType } from './BlockInsertMenu.tsx';

interface GeneratedModule {
  id: string;
  title: string;
  order_index: number;
  content_md: string | null;
  content_html: string | null;
  content_json: Record<string, unknown> | null;
  bloom_level: string | null;
  duration_minutes: number | null;
}

interface EditorCanvasProps {
  activeModule: GeneratedModule | null;
  onSaveBlockEdit: (blockId: string, content: string) => void;
  onAISubmitSection: (sectionId: string, instructions: string) => void;
  onSectionSelect?: (sectionId: string, sectionTitle: string) => void;
  onAIRewriteSelection?: (selectedText: string, instructions: string) => void;
  onBlockAction?: (blockId: string, action: BlockAction) => void;
  onAddBlock?: (blockType: BlockType, afterBlockId?: string) => void;
  onUpdateBlock?: (blockId: string, updates: Record<string, unknown>) => void;
  isAIRewriting?: boolean;
  pendingBlockIds?: Set<string>;
  onApprovePending?: (blockId: string) => void;
  onRejectPending?: (blockId: string) => void;
}

export function EditorCanvas({
  activeModule,
  onSaveBlockEdit,
  onAISubmitSection,
  onSectionSelect,
  onAIRewriteSelection,
  onBlockAction,
  onAddBlock,
  onUpdateBlock,
  isAIRewriting,
  pendingBlockIds,
  onApprovePending,
  onRejectPending,
}: EditorCanvasProps) {
  if (!activeModule) {
    return (
      <div className="flex-1 flex items-center justify-center">
        <p className="text-ink-400 text-[14px]">Seleziona un modulo</p>
      </div>
    );
  }

  const contentJson = activeModule.content_json as DocumentJson | null;

  return (
    <div className="h-full flex min-h-0" style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}>
      <div className="flex-1 overflow-y-auto overflow-x-hidden min-w-0 h-full scroll-smooth">
        <LivePreview
          contentHtml={activeModule.content_html || activeModule.content_md || ''}
          contentJson={contentJson ?? undefined}
          onSaveBlockEdit={onSaveBlockEdit}
          onAISubmitSection={onAISubmitSection}
          onSectionSelect={onSectionSelect}
          onAIRewriteSelection={onAIRewriteSelection}
          onBlockAction={onBlockAction}
          onAddBlock={onAddBlock}
          onUpdateBlock={onUpdateBlock}
          isAIRewriting={isAIRewriting}
          pendingBlockIds={pendingBlockIds}
          onApprovePending={onApprovePending}
          onRejectPending={onRejectPending}
        />
      </div>
    </div>
  );
}
