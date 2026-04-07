import { useState, useCallback, useRef, useEffect } from 'react';
import { useParams, useNavigate } from 'react-router-dom';
import {
  enableAutoBeatVisualAsset,
  exportMaterial,
  getBeatImageCandidates,
  getMaterial,
  getMaterialCanonicalState,
  getMaterialModules,
  replaceBeatVisualAsset,
  suppressBeatVisualAsset,
  updateModule,
  regenerateSection,
  getMaterialImageAssetContentUrl,
} from '../api/materials.ts';
import type {
  BeatImageCandidateResponse,
  MaterialResponse,
  ModuleResponse,
} from '../api/materials.ts';

import { MarkdownContent } from '../components/ui/MarkdownContent.tsx';
import { SplitLayout } from '../layouts/SplitLayout.tsx';
import { apiClient } from '../api/client.ts';
import { BlockRichEditor } from '../components/studio/BlockRichEditor.tsx';
import { SectionGroup } from '../components/studio/SectionGroup.tsx';
import { SectionAIInput } from '../components/studio/SectionAIInput.tsx';
import { parseMarkdownToSections, replaceSectionMarkdown } from '../utils/markdownSections.ts';
import type { MarkdownSection } from '../utils/markdownSections.ts';
import { parseMarkdownToBlocks } from '../utils/markdownBlocks.ts';
import type { ContentBlock } from '../utils/markdownBlocks.ts';
import { normalizeCoursePackage } from '../utils/normalizeCoursePackage.ts';
import type { Beat, CoursePackage } from '../types/course.ts';
import {
  ChevronLeft,
  Pencil,
  Clock,
  RotateCcw,
  Plus,
  X,
  Trash2,
  GripVertical,
  History,
  ClipboardList,
  Download,
  ChevronDown,
  Send,
  Loader2,
  ChevronUp,
} from 'lucide-react';
import { Badge } from '../components/ui/Badge.tsx';
import { Button } from '../components/ui/Button.tsx';

/* ── Types ── */

type ModuleStatus = 'draft' | 'ready' | 'reviewing' | 'approved';
type VersionSource = 'ai' | 'user' | 'restore';
type QuestionType = 'mcq' | 'true_false' | 'open';

interface Module {
  id: string;
  canonical_module_id?: string | null;
  title: string;
  status: ModuleStatus;
  duration_minutes: number;
  bloom_level: string;
  content_md: string;
  notes_md: string;
  assessment: Assessment;
  versions: Version[];
}

interface Version {
  id: string;
  number: number;
  source: VersionSource;
  summary: string;
  created_at: string;
}

interface Assessment {
  questions: Question[];
}

interface Question {
  id: string;
  type: QuestionType;
  text: string;
  options?: string[];
  correct_answer: string;
}

/* ── Mock Data ── */

const STATUS_DOT: Record<ModuleStatus, string> = {
  draft: 'bg-fn-amber',
  ready: 'bg-fn-green',
  reviewing: 'bg-fn-blue',
  approved: 'bg-ink-900',
};


const SOURCE_BADGE: Record<VersionSource, { label: string; className: string }> = {
  ai: { label: 'AI', className: 'bg-purple-100 text-purple-700' },
  user: { label: 'Utente', className: 'bg-blue-100 text-blue-700' },
  restore: { label: 'Ripristino', className: 'bg-amber-100 text-amber-700' },
};

/* ── Sub-components ── */

interface StudioChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
}

function StudioSidePanel({
  modules,
  activeId,
  onSelect,
  onReorder,
  materialId,
}: {
  modules: Module[];
  activeId: string;
  onSelect: (id: string) => void;
  onReorder: (fromIdx: number, toIdx: number) => void;
  materialId: string;
}) {
  const dragItem = useRef<number | null>(null);
  const dragOverItem = useRef<number | null>(null);
  const [modulesExpanded, setModulesExpanded] = useState(true);
  const [chatMessages, setChatMessages] = useState<StudioChatMessage[]>([]);
  const [chatInput, setChatInput] = useState('');
  const [isSending, setIsSending] = useState(false);
  const chatScrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (chatScrollRef.current) {
      chatScrollRef.current.scrollTop = chatScrollRef.current.scrollHeight;
    }
  }, [chatMessages.length, chatMessages[chatMessages.length - 1]?.content]);

  const handleDragStart = (idx: number) => { dragItem.current = idx; };
  const handleDragEnter = (idx: number) => { dragOverItem.current = idx; };
  const handleDragEnd = () => {
    if (dragItem.current !== null && dragOverItem.current !== null && dragItem.current !== dragOverItem.current) {
      onReorder(dragItem.current, dragOverItem.current);
    }
    dragItem.current = null;
    dragOverItem.current = null;
  };

  const activeModule = modules.find((m) => m.id === activeId);

  const handleSendChat = useCallback(async () => {
    const text = chatInput.trim();
    if (!text || isSending || !activeModule) return;

    const userMsg: StudioChatMessage = { id: `user-${Date.now()}`, role: 'user', content: text };
    setChatMessages((prev) => [...prev, userMsg]);
    setChatInput('');
    setIsSending(true);

    try {
      // Call the regenerate endpoint for the active module
      await apiClient.post(
        `/materials/${materialId}/modules/${activeModule.id}/regenerate`,
        { instructions: text },
      );

      const sysMsg: StudioChatMessage = {
        id: `sys-${Date.now()}`,
        role: 'assistant',
        content: `Rigenerazione del modulo "${activeModule.title}" avviata con le tue istruzioni. Il contenuto verra aggiornato automaticamente.`,
      };
      setChatMessages((prev) => [...prev, sysMsg]);
    } catch (err) {
      console.error('Regenerate failed:', err);
      setChatMessages((prev) => [
        ...prev,
        { id: `err-${Date.now()}`, role: 'system', content: 'Errore nella rigenerazione. Riprova.' },
      ]);
    } finally {
      setIsSending(false);
    }
  }, [chatInput, isSending, activeModule, materialId]);

  return (
    <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft flex flex-col overflow-hidden h-full">
      {/* Header */}
      <div className="px-6 pt-5 pb-3 flex items-center justify-between shrink-0">
        <h2 className="text-[15px] font-semibold text-ink-900 tracking-tight flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-ink-900 mt-0.5" />
          Course Studio
        </h2>
      </div>

      {/* Module List (collapsible) */}
      <div className="border-t border-canvas-border shrink-0">
        <button
          onClick={() => setModulesExpanded(!modulesExpanded)}
          className="w-full px-6 py-3 flex items-center justify-between text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 hover:text-ink-600 spring-transition"
        >
          <span>Moduli ({modules.length})</span>
          {modulesExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
        </button>

        {modulesExpanded && (
          <div className="px-3 pb-3 max-h-52 overflow-y-auto hide-scroll">
            {modules.map((mod, idx) => (
              <button
                key={mod.id}
                draggable
                onDragStart={() => handleDragStart(idx)}
                onDragEnter={() => handleDragEnter(idx)}
                onDragEnd={handleDragEnd}
                onDragOver={(e) => e.preventDefault()}
                onClick={() => onSelect(mod.id)}
                className={`w-full text-left px-3 py-2.5 rounded-xl flex items-start gap-2 group spring-transition mb-0.5 ${activeId === mod.id
                  ? 'bg-canvas-base border border-canvas-border'
                  : 'hover:bg-canvas-base border border-transparent'
                  }`}
              >
                <GripVertical
                  size={12}
                  className="text-ink-400 opacity-0 group-hover:opacity-100 spring-transition mt-0.5 shrink-0 cursor-grab"
                />
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <div className={`w-2 h-2 rounded-full shrink-0 ${STATUS_DOT[mod.status]}`} />
                    <span className="text-[12px] font-medium text-ink-900 truncate">
                      {mod.title}
                    </span>
                  </div>
                  <span className="text-[10px] text-ink-400 ml-4">{mod.duration_minutes} min</span>
                </div>
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Chat Messages */}
      <div
        ref={chatScrollRef}
        className="flex-1 overflow-y-auto px-6 py-4 space-y-4 hide-scroll border-t border-canvas-border"
      >
        {chatMessages.length === 0 && (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <p className="text-ink-400 text-[13px] font-medium mb-1">
              Modifica con AI
            </p>
            <p className="text-ink-400 text-[12px] max-w-xs">
              Scrivi istruzioni per modificare il modulo selezionato. Ad esempio: "Rendi piu conciso", "Aggiungi esempi pratici"
            </p>
          </div>
        )}

        {chatMessages.map((msg) => {
          if (msg.role === 'system') {
            return (
              <div key={msg.id} className="flex justify-center">
                <span className="text-[11px] text-ink-400 font-medium bg-canvas-base px-3 py-1 rounded-full">
                  {msg.content}
                </span>
              </div>
            );
          }

          if (msg.role === 'user') {
            return (
              <div key={msg.id} className="pl-4 border-l border-ink-900">
                <p className="text-[13px] text-ink-900 leading-relaxed">{msg.content}</p>
              </div>
            );
          }

          return (
            <div key={msg.id} className="space-y-1">
              <MarkdownContent content={msg.content} className="text-[13px] text-ink-600 leading-relaxed" />
            </div>
          );
        })}

        {isSending && (
          <div className="flex items-center text-[11px] font-medium text-ink-900 gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-ink-900" style={{ animation: 'pulse 1.5s ease-in-out infinite' }} />
            Elaborazione...
          </div>
        )}
      </div>

      {/* Chat Input */}
      <div className="px-6 pb-5 pt-2 shrink-0">
        <div className="flex items-end gap-2 border-b border-canvas-border pb-2 focus-within:border-ink-900 spring-transition">
          <textarea
            rows={1}
            value={chatInput}
            onChange={(e) => setChatInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleSendChat();
              }
            }}
            placeholder={activeModule ? `Istruzioni per "${activeModule.title}"...` : 'Seleziona un modulo...'}
            className="flex-1 bg-transparent py-2 text-[13px] text-ink-900 placeholder-ink-400 outline-none resize-none hide-scroll font-sans"
          />
          <button
            onClick={() => void handleSendChat()}
            disabled={isSending || !chatInput.trim()}
            className="w-8 h-8 rounded-full flex items-center justify-center text-ink-900 hover:bg-canvas-base spring-transition mb-1 shrink-0 disabled:opacity-40"
          >
            {isSending ? <Loader2 size={14} className="animate-spin" /> : <Send size={14} />}
          </button>
        </div>
      </div>
    </div>
  );
}

function ContentEditor({
  blocks,
  sections,
  editingBlockId,
  focusedSectionId,
  aiLoadingSectionId,
  onStartEdit,
  onCancelEdit,
  onSaveBlockEdit,
  onAIEditSection,
  onAICancelSection,
  onAISubmitSection,
}: {
  blocks: ContentBlock[];
  sections: MarkdownSection[];
  editingBlockId: string | null;
  focusedSectionId: string | null;
  aiLoadingSectionId: string | null;
  onStartEdit: (blockId: string, content: string) => void;
  onCancelEdit: () => void;
  onSaveBlockEdit: (newMarkdown: string) => void;
  onAIEditSection: (sectionId: string) => void;
  onAICancelSection: () => void;
  onAISubmitSection: (sectionId: string, instructions: string) => void;
}) {
  // Map each block to its section based on position in the blocks array
  // We render by section, and within each section render its blocks
  const sectionBlockMap = buildSectionBlockMap(blocks, sections);

  return (
    <div className="w-full max-w-[640px] mx-auto">
      {sections.map((section) => {
        const sectionBlocks = sectionBlockMap.get(section.id) ?? [];
        const isFocused = focusedSectionId === section.id;
        const isDimmed = focusedSectionId !== null && focusedSectionId !== section.id;
        const isAILoading = aiLoadingSectionId === section.id;

        return (
          <SectionGroup
            key={section.id}
            title={section.title}
            isFocused={isFocused}
            isDimmed={isDimmed}
            onAIEdit={() => onAIEditSection(section.id)}
            isAILoading={isAILoading}
          >
            {/* AI Input (when focused) */}
            {isFocused && !isAILoading && (
              <SectionAIInput
                sectionTitle={section.title}
                onSubmit={(instructions) => onAISubmitSection(section.id, instructions)}
                onCancel={onAICancelSection}
                isLoading={false}
              />
            )}

            {sectionBlocks.map((block) => {
              const isEditing = editingBlockId === block.id;

              if (block.type === 'heading') {
                return (
                  <div key={block.id} className="mb-20 text-center group relative">
                    {/* Edit button — pill with label */}
                    {!isEditing && (
                      <div className="absolute -left-14 top-1/2 -translate-y-1/2 opacity-0 group-hover:opacity-100 spring-transition">
                        <button
                          onClick={() => onStartEdit(block.id, block.content)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full bg-canvas-panel border border-canvas-border shadow-craft text-ink-600 hover:text-ink-900 hover:shadow-interaction spring-transition text-[11px] font-medium font-sans"
                        >
                          <Pencil size={12} /> Modifica
                        </button>
                      </div>
                    )}

                    {isEditing ? (
                      <BlockRichEditor
                        html={block.content}
                        onSave={onSaveBlockEdit}
                        onCancel={onCancelEdit}
                        className="text-center font-editorial text-[3rem] leading-tight text-ink-900 font-light"
                      />
                    ) : (
                      <>
                        <div className="text-[11px] font-sans font-medium tracking-[0.1em] text-ink-600 uppercase mb-8">
                          Learning Module 01
                        </div>
                        <h1 className="text-[3rem] font-editorial leading-tight text-ink-900 font-light">
                          {block.content}
                        </h1>
                      </>
                    )}
                  </div>
                );
              }

              if (block.type === 'callout') {
                return (
                  <div key={block.id} className="border-l border-ink-900 pl-6 py-2 my-10 group relative">
                    {!isEditing && (
                      <div className="absolute -left-14 top-2 opacity-0 group-hover:opacity-100 spring-transition">
                        <button
                          onClick={() => onStartEdit(block.id, block.content)}
                          className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full bg-canvas-panel border border-canvas-border shadow-craft text-ink-600 hover:text-ink-900 hover:shadow-interaction spring-transition text-[11px] font-medium font-sans"
                        >
                          <Pencil size={12} /> Modifica
                        </button>
                      </div>
                    )}

                    {isEditing ? (
                      <BlockRichEditor
                        html={block.content}
                        onSave={onSaveBlockEdit}
                        onCancel={onCancelEdit}
                        className="font-editorial italic text-xl text-ink-900"
                      />
                    ) : (
                      <MarkdownContent content={block.content} className="text-ink-900 text-xl font-editorial italic" />
                    )}
                  </div>
                );
              }

              if (block.type === 'figure') {
                return (
                  <div key={block.id} className="my-16 group relative">
                    <figure className="m-0 p-0">
                      <div className="w-full bg-canvas-base rounded-2xl p-10 flex items-center justify-center mb-4 border border-canvas-border/50">
                        <svg viewBox="0 0 100 100" className="w-48 h-auto opacity-30" fill="none" stroke="#111111" strokeWidth="1">
                          <rect x="10" y="10" width="80" height="80" />
                          <path d="M50 10 v80" strokeDasharray="2 2" />
                          <path d="M10 50 h80" />
                          <circle cx="80" cy="20" r="3" fill="#111111" />
                          <circle cx="20" cy="80" r="3" fill="#111111" />
                        </svg>
                      </div>
                      <figcaption className="font-sans text-[12px] text-ink-400 flex justify-between items-start">
                        <span>{block.caption}</span>
                        <span className="flex items-center gap-1.5">
                          <span className="w-1.5 h-1.5 rounded-full bg-ink-900 opacity-50" /> Vision AI Parsed
                        </span>
                      </figcaption>
                    </figure>
                  </div>
                );
              }

              // paragraph
              return (
                <div key={block.id} className="mb-0 group relative">
                  {!isEditing && (
                    <div className="absolute -left-14 top-1 opacity-0 group-hover:opacity-100 spring-transition">
                      <button
                        onClick={() => onStartEdit(block.id, block.content)}
                        className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded-full bg-canvas-panel border border-canvas-border shadow-craft text-ink-600 hover:text-ink-900 hover:shadow-interaction spring-transition text-[11px] font-medium font-sans"
                      >
                        <Pencil size={12} /> Modifica
                      </button>
                    </div>
                  )}

                  {isEditing ? (
                    <BlockRichEditor
                      html={block.content}
                      onSave={onSaveBlockEdit}
                      onCancel={onCancelEdit}
                      className="font-editorial text-[19px] leading-[1.65] text-ink-600"
                    />
                  ) : (
                    <MarkdownContent content={block.content} className="font-editorial text-[19px] leading-[1.65] text-ink-600" />
                  )}
                </div>
              );
            })}
          </SectionGroup>
        );
      })}

      {/* Add Block */}
      <div className="mt-20 border-t border-canvas-border pt-10 flex justify-center">
        <button className="font-sans text-[13px] font-medium text-ink-600 hover:text-ink-900 spring-transition flex items-center gap-2 px-4 py-2 opacity-50 hover:opacity-100">
          <Plus size={16} /> Aggiungi contenuto con AI
        </button>
      </div>
      <div className="h-20" />
    </div>
  );
}

/* ── Helper: map blocks to their sections ── */
function buildSectionBlockMap(blocks: ContentBlock[], sections: MarkdownSection[]): Map<string, ContentBlock[]> {
  const map = new Map<string, ContentBlock[]>();
  if (sections.length === 0) return map;

  // Simple approach: distribute blocks across sections based on heading boundaries
  // A block belongs to a section if it's between that section's heading and the next section's heading
  let sectionIdx = 0;
  let blockIdx = 0;

  for (const section of sections) {
    map.set(section.id, []);
  }

  // For each block, find which section it belongs to
  // If a block is a heading that matches a section title, it starts that section
  for (const block of blocks) {
    // Check if this block's heading matches a later section
    if (block.type === 'heading') {
      const matchIdx = sections.findIndex(
        (s, i) => i >= sectionIdx && s.title === block.content,
      );
      if (matchIdx >= 0 && matchIdx !== sectionIdx) {
        sectionIdx = matchIdx;
      }
    }

    const currentSection = sections[sectionIdx];
    if (currentSection) {
      map.get(currentSection.id)!.push(block);
    }

    blockIdx++;

    // Check if next block would be in a new section
    if (blockIdx < blocks.length) {
      const nextBlock = blocks[blockIdx];
      if (nextBlock.type === 'heading') {
        const nextMatch = sections.findIndex(
          (s, i) => i > sectionIdx && s.title === nextBlock.content,
        );
        if (nextMatch >= 0) {
          sectionIdx = nextMatch;
        }
      }
    }
  }

  return map;
}

function VersionHistoryPanel({
  versions,
  open,
  onClose,
  onRestore,
}: {
  versions: Version[];
  open: boolean;
  onClose: () => void;
  onRestore: (versionId: string) => void;
}) {
  return (
    <div
      className={`absolute top-0 right-0 h-full w-[320px] bg-canvas-panel border-l border-canvas-border shadow-elevated z-30 flex flex-col spring-transition ${open ? 'translate-x-0' : 'translate-x-full'
        }`}
    >
      <div className="px-6 pt-6 pb-4 flex items-center justify-between border-b border-canvas-border">
        <h3 className="text-[14px] font-semibold text-ink-900">Cronologia Versioni</h3>
        <button
          onClick={onClose}
          className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
          aria-label="Chiudi cronologia versioni"
        >
          <X size={16} />
        </button>
      </div>
      <div className="flex-1 overflow-y-auto hide-scroll px-6 py-4 space-y-3">
        {versions.map((version) => {
          const badge = SOURCE_BADGE[version.source];
          return (
            <div
              key={version.id}
              className="p-4 bg-canvas-base rounded-xl border border-canvas-border group"
              style={{ animation: 'fadeUp 0.3s cubic-bezier(0.16, 1, 0.3, 1)' }}
            >
              <div className="flex items-center justify-between mb-2">
                <div className="flex items-center gap-2">
                  <span className="text-[13px] font-semibold text-ink-900">v{version.number}</span>
                  <span className={`text-[10px] font-medium px-2 py-0.5 rounded-full ${badge.className}`}>
                    {badge.label}
                  </span>
                </div>
                <span className="text-[11px] text-ink-400">{version.created_at}</span>
              </div>
              <p className="text-[12px] text-ink-600 mb-3">{version.summary}</p>
              <button
                onClick={() => onRestore(version.id)}
                className="text-[12px] font-medium text-ink-600 hover:text-ink-900 spring-transition flex items-center gap-1.5 opacity-0 group-hover:opacity-100"
              >
                <RotateCcw size={12} /> Ripristina questa versione
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}

function AssessmentPanel({
  assessment,
  open,
  onClose,
  onUpdateQuestion,
  onAddQuestion,
  onRemoveQuestion,
}: {
  assessment: Assessment;
  open: boolean;
  onClose: () => void;
  onUpdateQuestion: (qId: string, updates: Partial<Question>) => void;
  onAddQuestion: (type: QuestionType) => void;
  onRemoveQuestion: (qId: string) => void;
}) {
  const [addMenuOpen, setAddMenuOpen] = useState(false);

  const questionTypeLabel: Record<QuestionType, string> = {
    mcq: 'Scelta multipla',
    true_false: 'Vero/Falso',
    open: 'Risposta aperta',
  };

  return (
    <div
      className={`absolute top-0 right-0 h-full w-[380px] bg-canvas-panel border-l border-canvas-border shadow-elevated z-30 flex flex-col spring-transition ${open ? 'translate-x-0' : 'translate-x-full'
        }`}
    >
      <div className="px-6 pt-6 pb-4 flex items-center justify-between border-b border-canvas-border">
        <h3 className="text-[14px] font-semibold text-ink-900">Valutazione</h3>
        <button
          onClick={onClose}
          className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
          aria-label="Chiudi valutazione"
        >
          <X size={16} />
        </button>
      </div>

      <div className="flex-1 overflow-y-auto hide-scroll px-6 py-4 space-y-4">
        {assessment.questions.map((q, idx) => (
          <div
            key={q.id}
            className="p-4 bg-canvas-base rounded-xl border border-canvas-border"
            style={{ animation: `fadeUp 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${idx * 0.05}s both` }}
          >
            <div className="flex items-center justify-between mb-3">
              <Badge>{questionTypeLabel[q.type]}</Badge>
              <button
                onClick={() => onRemoveQuestion(q.id)}
                className="p-1 rounded text-ink-400 hover:text-ink-600 spring-transition"
                aria-label="Elimina domanda"
              >
                <Trash2 size={14} />
              </button>
            </div>

            {/* Question text */}
            <textarea
              value={q.text}
              onChange={(e) => onUpdateQuestion(q.id, { text: e.target.value })}
              className="w-full text-[13px] text-ink-900 bg-canvas-panel border border-canvas-border rounded-lg p-3 outline-none focus:border-ink-900 resize-none mb-3 font-sans"
              rows={2}
            />

            {/* MCQ options */}
            {q.type === 'mcq' && q.options && (
              <div className="space-y-2">
                {q.options.map((opt, optIdx) => (
                  <div key={optIdx} className="flex items-center gap-2">
                    <input
                      type="radio"
                      name={`q-${q.id}`}
                      checked={q.correct_answer === opt}
                      onChange={() => onUpdateQuestion(q.id, { correct_answer: opt })}
                      className="accent-ink-900"
                    />
                    <input
                      value={opt}
                      onChange={(e) => {
                        const newOpts = [...(q.options ?? [])];
                        newOpts[optIdx] = e.target.value;
                        onUpdateQuestion(q.id, { options: newOpts });
                      }}
                      className="flex-1 text-[12px] text-ink-900 bg-canvas-panel border border-canvas-border rounded-lg px-3 py-1.5 outline-none focus:border-ink-900 font-sans"
                    />
                  </div>
                ))}
              </div>
            )}

            {/* True/False */}
            {q.type === 'true_false' && (
              <div className="flex gap-3">
                {['true', 'false'].map((val) => (
                  <label key={val} className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="radio"
                      name={`q-${q.id}`}
                      checked={q.correct_answer === val}
                      onChange={() => onUpdateQuestion(q.id, { correct_answer: val })}
                      className="accent-ink-900"
                    />
                    <span className="text-[12px] font-medium text-ink-900">
                      {val === 'true' ? 'Vero' : 'Falso'}
                    </span>
                  </label>
                ))}
              </div>
            )}

            {/* Open-ended */}
            {q.type === 'open' && (
              <p className="text-[11px] text-ink-400 italic">Risposta libera — valutazione manuale</p>
            )}
          </div>
        ))}

        {/* Add question */}
        <div className="relative">
          <button
            onClick={() => setAddMenuOpen(!addMenuOpen)}
            aria-expanded={addMenuOpen}
            aria-label="Aggiungi domanda"
            className="w-full flex items-center justify-center gap-2 py-3 border border-dashed border-ink-200 rounded-xl text-[13px] font-medium text-ink-600 hover:text-ink-900 hover:border-ink-400 spring-transition"
          >
            <Plus size={14} /> Aggiungi domanda
            <ChevronDown size={14} className={`spring-transition ${addMenuOpen ? 'rotate-180' : ''}`} />
          </button>

          {addMenuOpen && (
            <div
              className="absolute top-full left-0 right-0 mt-2 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated overflow-hidden z-10"
              style={{ animation: 'scaleIn 0.2s cubic-bezier(0.16, 1, 0.3, 1)' }}
            >
              {(['mcq', 'true_false', 'open'] as QuestionType[]).map((type) => (
                <button
                  key={type}
                  onClick={() => {
                    onAddQuestion(type);
                    setAddMenuOpen(false);
                  }}
                  className="w-full text-left px-4 py-3 text-[13px] text-ink-600 hover:bg-canvas-base hover:text-ink-900 spring-transition"
                >
                  {questionTypeLabel[type]}
                </button>
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function BeatVisualPreview({
  materialId,
  documentImageAssetId,
  alt,
}: {
  materialId: string;
  documentImageAssetId: string;
  alt: string;
}) {
  const [objectUrl, setObjectUrl] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    let localUrl: string | null = null;

    async function loadImage() {
      try {
        const response = await apiClient.get(
          getMaterialImageAssetContentUrl(materialId, documentImageAssetId),
          { responseType: 'blob' },
        );
        if (cancelled) return;
        localUrl = URL.createObjectURL(response.data as Blob);
        setObjectUrl(localUrl);
      } catch (error) {
        console.error('Failed to load beat image preview', error);
        if (!cancelled) setObjectUrl(null);
      }
    }

    void loadImage();
    return () => {
      cancelled = true;
      if (localUrl) URL.revokeObjectURL(localUrl);
    };
  }, [documentImageAssetId, materialId]);

  if (!objectUrl) return null;

  return (
    <img
      src={objectUrl}
      alt={alt}
      className="w-full h-40 object-cover rounded-xl border border-canvas-border"
    />
  );
}

function BeatVisualAssetPanel({
  materialId,
  beats,
  warnings,
  candidateState,
  actionBeatId,
  onLoadCandidates,
  onReplace,
  onSuppress,
  onEnableAuto,
}: {
  materialId: string;
  beats: Beat[];
  warnings: Array<{
    module_id: string;
    old_beat_id: string;
    reason: string;
    dropped_asset_document_image_asset_id?: string;
  }>;
  candidateState: Record<string, BeatImageCandidateResponse | undefined>;
  actionBeatId: string | null;
  onLoadCandidates: (beatId: string) => Promise<void>;
  onReplace: (beatId: string, documentImageAssetId: string) => Promise<void>;
  onSuppress: (beatId: string) => Promise<void>;
  onEnableAuto: (beatId: string) => Promise<void>;
}) {
  if (!beats.length) return null;

  return (
    <div className="mt-8 rounded-3xl border border-canvas-border bg-canvas-panel shadow-craft overflow-hidden">
      <div className="px-6 py-4 border-b border-canvas-border">
        <h2 className="text-[15px] font-semibold text-ink-900 tracking-tight">Immagini beat</h2>
        <p className="text-[12px] text-ink-400 mt-1">
          Stato canonico delle immagini legate ai beat del modulo.
        </p>
      </div>

      <div className="px-6 py-5 space-y-5">
        {beats.map((beat) => {
          const currentAsset = beat.visual_assets[0];
          const candidatePayload = candidateState[beat.id];
          const beatWarnings = warnings.filter((warning) => warning.old_beat_id === beat.id);

          return (
            <div key={beat.id} className="rounded-2xl border border-canvas-border p-4 bg-canvas-base">
              <div className="flex items-start justify-between gap-4">
                <div>
                  <div className="text-[11px] font-bold uppercase tracking-[0.14em] text-ink-400">
                    {beat.beat_type}
                  </div>
                  <div className="text-[15px] font-semibold text-ink-900 mt-1">{beat.title}</div>
                  <div className="text-[12px] text-ink-400 mt-1">
                    stato: {beat.visual_asset_state ?? 'auto_eligible'}
                  </div>
                </div>
                <div className="flex gap-2 shrink-0">
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => void onLoadCandidates(beat.id)}
                    disabled={actionBeatId === beat.id}
                  >
                    Candidati
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void onSuppress(beat.id)}
                    disabled={actionBeatId === beat.id}
                  >
                    Sopprimi
                  </Button>
                  <Button
                    size="sm"
                    variant="ghost"
                    onClick={() => void onEnableAuto(beat.id)}
                    disabled={actionBeatId === beat.id}
                  >
                    Riabilita auto
                  </Button>
                </div>
              </div>

              {currentAsset && (
                <div className="mt-4 grid gap-3">
                  <BeatVisualPreview
                    materialId={materialId}
                    documentImageAssetId={currentAsset.document_image_asset_id}
                    alt={currentAsset.alt_text ?? currentAsset.caption ?? beat.title}
                  />
                  <div className="text-[12px] text-ink-400">
                    {currentAsset.caption ?? currentAsset.source_heading ?? currentAsset.document_image_asset_id}
                  </div>
                </div>
              )}

              {beatWarnings.length > 0 && (
                <div className="mt-3 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[12px] text-amber-800">
                  Lo stato manuale dell’immagine precedente e decaduto per cambio identita del beat.
                  {beatWarnings[0]?.dropped_asset_document_image_asset_id && (
                    <div className="mt-1 text-[11px] text-amber-700">
                      asset precedente: {beatWarnings[0].dropped_asset_document_image_asset_id}
                    </div>
                  )}
                </div>
              )}

              {candidatePayload && candidatePayload.candidates.length > 0 && (
                <div className="mt-4 grid gap-3">
                  {candidatePayload.candidates.map((candidate) => (
                    <button
                      key={candidate.document_image_asset_id}
                      type="button"
                      onClick={() => void onReplace(beat.id, candidate.document_image_asset_id)}
                      disabled={actionBeatId === beat.id}
                      className="text-left rounded-2xl border border-canvas-border bg-canvas-panel p-3 hover:border-ink-900 spring-transition"
                    >
                      <div className="flex items-center justify-between gap-4">
                        <div>
                          <div className="text-[13px] font-medium text-ink-900">
                            {candidate.caption ?? candidate.source_heading ?? `Pagina ${candidate.page ?? '-'}`}
                          </div>
                          <div className="text-[12px] text-ink-400 mt-1">
                            pagina {candidate.page ?? '-'} · score {candidate.analysis_confidence?.toFixed(2) ?? '0.00'}
                          </div>
                        </div>
                        {candidate.selected && <Badge variant="success">Selezionata</Badge>}
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}

/* ── Main Page ── */

/* ── Helper: convert backend module to frontend Module type ── */

/* ── Helper: convert backend module to frontend Module type ── */
function toFrontendModule(m: ModuleResponse): Module {
  return {
    id: m.id,
    canonical_module_id: m.canonical_module_id ?? null,
    title: m.title,
    status: m.content_md ? 'ready' : 'draft',
    duration_minutes: m.duration_minutes ?? 0,
    bloom_level: m.bloom_level ?? 'understand',
    content_md: m.content_md ?? '',
    notes_md: m.notes_md ?? '',
    assessment: m.assessment ? (m.assessment as unknown as Assessment) : { questions: [] },
    versions: [],
  };
}

export function CourseStudioPage() {
  const { id, mid } = useParams<{ id: string; mid?: string }>();
  const navigate = useNavigate();
  const materialId = mid || id || '';

  const [modules, setModules] = useState<Module[]>([]);
  const [activeModuleId, setActiveModuleId] = useState<string>('');
  const [contentBlocks, setContentBlocks] = useState<Record<string, ContentBlock[]>>({});
  const [contentSections, setContentSections] = useState<Record<string, MarkdownSection[]>>({});
  const [editingBlockId, setEditingBlockId] = useState<string | null>(null);
  const [focusedSectionId, setFocusedSectionId] = useState<string | null>(null);
  const [aiLoadingSectionId, setAiLoadingSectionId] = useState<string | null>(null);
  const [versionPanelOpen, setVersionPanelOpen] = useState(false);
  const [assessmentPanelOpen, setAssessmentPanelOpen] = useState(false);
  const [exportMenuOpen, setExportMenuOpen] = useState(false);
  const [isExporting, setIsExporting] = useState(false);
  const [isLoading, setIsLoading] = useState(true);
  const [materialTitle, setMaterialTitle] = useState('');
  const [, setMaterial] = useState<MaterialResponse | null>(null);
  const [canonicalPackage, setCanonicalPackage] = useState<CoursePackage | null>(null);
  const [visualAssetWarnings, setVisualAssetWarnings] = useState<
    Array<{
      module_id: string;
      old_beat_id: string;
      reason: string;
      dropped_asset_document_image_asset_id?: string;
    }>
  >([]);
  const [beatCandidates, setBeatCandidates] = useState<Record<string, BeatImageCandidateResponse | undefined>>({});
  const [beatActionId, setBeatActionId] = useState<string | null>(null);

  const loadCanonicalState = useCallback(async () => {
    if (!materialId) return;
    try {
      const state = await getMaterialCanonicalState(materialId);
      const normalized = normalizeCoursePackage(state.package_json);
      setCanonicalPackage(normalized);
      setVisualAssetWarnings(
        (normalized.visual_asset_warnings ?? []).map((warning) => ({
          module_id: warning.module_id,
          old_beat_id: warning.old_beat_id,
          reason: warning.reason,
          dropped_asset_document_image_asset_id: warning.dropped_asset_document_image_asset_id,
        })),
      );
    } catch (error) {
      console.error('Failed to load canonical material state:', error);
      setCanonicalPackage(null);
      setVisualAssetWarnings([]);
    }
  }, [materialId]);

  // Load material and modules from backend
  useEffect(() => {
    if (!materialId) return;
    let cancelled = false;

    async function load() {
      try {
        const [mat, mods] = await Promise.all([
          getMaterial(materialId),
          getMaterialModules(materialId),
          loadCanonicalState(),
        ]);
        if (cancelled) return;

        setMaterial(mat);
        setMaterialTitle(mat.title);

        const frontendModules = mods
          .sort((a, b) => a.order_index - b.order_index)
          .map(toFrontendModule);

        setModules(frontendModules);

        // Parse content blocks and sections for all modules
        const blocks: Record<string, ContentBlock[]> = {};
        const sections: Record<string, MarkdownSection[]> = {};
        for (const m of frontendModules) {
          blocks[m.id] = parseMarkdownToBlocks(m.content_md);
          sections[m.id] = parseMarkdownToSections(m.content_md);
        }
        setContentBlocks(blocks);
        setContentSections(sections);

        if (frontendModules.length > 0) {
          setActiveModuleId(frontendModules[0].id);
        }
      } catch (err) {
        console.error('Failed to load material:', err);
        setMaterialTitle('Errore caricamento');
      } finally {
        if (!cancelled) setIsLoading(false);
      }
    }

    load();
    return () => { cancelled = true; };
  }, [materialId, loadCanonicalState]);

  const activeModule = modules.find((m) => m.id === activeModuleId) ?? modules[0];
  const activeBlocks = contentBlocks[activeModuleId] ?? [];
  const activeSections = contentSections[activeModuleId] ?? [];
  const activeCanonicalModule = canonicalPackage?.modules.find(
    (module) => module.module_id === (activeModule?.canonical_module_id ?? activeModule?.id),
  );
  const activeCanonicalBeats = activeCanonicalModule?.beats ?? [];
  const activeVisualWarnings = visualAssetWarnings.filter(
    (warning) => warning.module_id === activeCanonicalModule?.module_id,
  );

  const handleReorder = useCallback((fromIdx: number, toIdx: number) => {
    setModules((prev) => {
      const next = [...prev];
      const [moved] = next.splice(fromIdx, 1);
      next.splice(toIdx, 0, moved);
      return next;
    });
  }, []);

  /* ── Helper: persist markdown to backend and re-parse ── */
  const persistMarkdown = useCallback(async (moduleId: string, newMarkdown: string) => {
    // Update local state immediately
    setModules((prev) => prev.map((m) => m.id === moduleId ? { ...m, content_md: newMarkdown } : m));
    setContentBlocks((prev) => ({ ...prev, [moduleId]: parseMarkdownToBlocks(newMarkdown) }));
    setContentSections((prev) => ({ ...prev, [moduleId]: parseMarkdownToSections(newMarkdown) }));

    // Save to backend
    try {
      await updateModule(materialId, moduleId, { content_md: newMarkdown });
    } catch (err) {
      console.error('Failed to save module:', err);
    }
  }, [materialId]);

  const handleLoadBeatCandidates = useCallback(async (beatId: string) => {
    try {
      setBeatActionId(beatId);
      const payload = await getBeatImageCandidates(materialId, beatId);
      setBeatCandidates((prev) => ({ ...prev, [beatId]: payload }));
    } catch (error) {
      console.error('Failed to load beat image candidates:', error);
    } finally {
      setBeatActionId(null);
    }
  }, [materialId]);

  const handleReplaceBeatVisualAsset = useCallback(async (beatId: string, documentImageAssetId: string) => {
    try {
      setBeatActionId(beatId);
      await replaceBeatVisualAsset(materialId, beatId, { document_image_asset_id: documentImageAssetId });
      await loadCanonicalState();
      const payload = await getBeatImageCandidates(materialId, beatId);
      setBeatCandidates((prev) => ({ ...prev, [beatId]: payload }));
    } catch (error) {
      console.error('Failed to replace beat visual asset:', error);
    } finally {
      setBeatActionId(null);
    }
  }, [loadCanonicalState, materialId]);

  const handleSuppressBeatVisualAsset = useCallback(async (beatId: string) => {
    try {
      setBeatActionId(beatId);
      await suppressBeatVisualAsset(materialId, beatId);
      await loadCanonicalState();
      const payload = await getBeatImageCandidates(materialId, beatId);
      setBeatCandidates((prev) => ({ ...prev, [beatId]: payload }));
    } catch (error) {
      console.error('Failed to suppress beat visual asset:', error);
    } finally {
      setBeatActionId(null);
    }
  }, [loadCanonicalState, materialId]);

  const handleEnableAutoBeatVisualAsset = useCallback(async (beatId: string) => {
    try {
      setBeatActionId(beatId);
      await enableAutoBeatVisualAsset(materialId, beatId);
      await loadCanonicalState();
      const payload = await getBeatImageCandidates(materialId, beatId);
      setBeatCandidates((prev) => ({ ...prev, [beatId]: payload }));
    } catch (error) {
      console.error('Failed to re-enable auto beat visual asset:', error);
    } finally {
      setBeatActionId(null);
    }
  }, [loadCanonicalState, materialId]);

  /* ── Block editing handlers ── */
  const handleStartEdit = useCallback((blockId: string, _content: string) => {
    setEditingBlockId(blockId);
    setFocusedSectionId(null); // cancel any AI edit
  }, []);

  const handleSaveBlockEdit = useCallback((newBlockMarkdown: string) => {
    if (!editingBlockId || !activeModule) return;

    // Find the original block to know what to replace
    const block = activeBlocks.find((b) => b.id === editingBlockId);
    if (!block) return;

    // Reconstruct the original markdown line(s) for this block
    let originalLine: string;
    if (block.type === 'heading') {
      originalLine = `## ${block.content}`;
    } else if (block.type === 'callout') {
      originalLine = `> ${block.content}`;
    } else {
      originalLine = block.content;
    }

    // Build new line(s)
    let newLine: string;
    if (block.type === 'heading') {
      newLine = `## ${newBlockMarkdown}`;
    } else if (block.type === 'callout') {
      newLine = `> ${newBlockMarkdown}`;
    } else {
      newLine = newBlockMarkdown;
    }

    // Replace in full markdown
    const fullMd = activeModule.content_md;
    const newMd = fullMd.replace(originalLine, newLine);

    setEditingBlockId(null);
    void persistMarkdown(activeModuleId, newMd);
  }, [editingBlockId, activeModule, activeBlocks, activeModuleId, persistMarkdown]);

  const handleCancelEdit = useCallback(() => {
    setEditingBlockId(null);
  }, []);

  /* ── Section AI editing handlers ── */
  const handleAIEditSection = useCallback((sectionId: string) => {
    setFocusedSectionId(sectionId);
    setEditingBlockId(null); // cancel any block edit
  }, []);

  const handleAICancelSection = useCallback(() => {
    setFocusedSectionId(null);
  }, []);

  const handleAISubmitSection = useCallback(async (sectionId: string, instructions: string) => {
    if (!activeModule) return;
    const section = activeSections.find((s) => s.id === sectionId);
    if (!section) return;

    setAiLoadingSectionId(sectionId);

    try {
      // Get context (adjacent sections)
      const sectionIdx = activeSections.indexOf(section);
      const contextBefore = sectionIdx > 0 ? activeSections[sectionIdx - 1].markdown : undefined;
      const contextAfter = sectionIdx < activeSections.length - 1 ? activeSections[sectionIdx + 1].markdown : undefined;

      const result = await regenerateSection(materialId, activeModuleId, {
        section_markdown: section.markdown,
        instructions,
        context_before: contextBefore,
        context_after: contextAfter,
      });

      // Splice new section into full markdown
      const newFullMd = replaceSectionMarkdown(activeModule.content_md, section, result.new_section_markdown);
      await persistMarkdown(activeModuleId, newFullMd);
    } catch (err) {
      console.error('Section regeneration failed:', err);
    } finally {
      setAiLoadingSectionId(null);
      setFocusedSectionId(null);
    }
  }, [activeModule, activeSections, materialId, activeModuleId, persistMarkdown]);

  const handleUpdateQuestion = useCallback(
    (qId: string, updates: Partial<Question>) => {
      setModules((prev) =>
        prev.map((m) =>
          m.id === activeModuleId
            ? {
              ...m,
              assessment: {
                ...m.assessment,
                questions: m.assessment.questions.map((q) => (q.id === qId ? { ...q, ...updates } : q)),
              },
            }
            : m,
        ),
      );
    },
    [activeModuleId],
  );

  const handleAddQuestion = useCallback(
    (type: QuestionType) => {
      const newQ: Question = {
        id: `q-${Date.now()}`,
        type,
        text: '',
        options: type === 'mcq' ? ['Opzione A', 'Opzione B', 'Opzione C'] : undefined,
        correct_answer: type === 'mcq' ? 'Opzione A' : type === 'true_false' ? 'true' : '',
      };
      setModules((prev) =>
        prev.map((m) =>
          m.id === activeModuleId
            ? { ...m, assessment: { ...m.assessment, questions: [...m.assessment.questions, newQ] } }
            : m,
        ),
      );
    },
    [activeModuleId],
  );

  const handleRemoveQuestion = useCallback(
    (qId: string) => {
      setModules((prev) =>
        prev.map((m) =>
          m.id === activeModuleId
            ? {
              ...m,
              assessment: {
                ...m.assessment,
                questions: m.assessment.questions.filter((q) => q.id !== qId),
              },
            }
            : m,
        ),
      );
    },
    [activeModuleId],
  );

  if (isLoading) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="text-ink-400 animate-pulse text-lg">Loading course...</div>
      </div>
    );
  }

  if (!activeModule) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="text-ink-400 text-lg">No modules found</div>
      </div>
    );
  }

  return (
    <div className="flex-1 flex flex-col h-full overflow-hidden relative">
      {/* Top Bar */}
      <div className="h-14 px-6 flex items-center justify-between shrink-0 border-b border-canvas-border">
        <button
          onClick={() => navigate(-1)}
          className="flex items-center gap-2 text-[13px] text-ink-400 hover:text-ink-900 spring-transition"
          aria-label="Torna al progetto"
        >
          <ChevronLeft size={16} /> {materialTitle || 'Torna al progetto'}
        </button>

        <div className="flex items-center gap-3">
          <div className="flex items-center gap-1.5 text-[12px] text-ink-400">
            <Clock size={14} />
            <span>{activeModule.duration_minutes} min</span>
          </div>

          <Badge variant={activeModule.status === 'approved' ? 'success' : activeModule.status === 'ready' ? 'success' : 'default'}>
            {activeModule.status}
          </Badge>

          <div className="w-px h-5 bg-canvas-border" />

          {/* Version History toggle */}
          <button
            onClick={() => {
              setVersionPanelOpen(!versionPanelOpen);
              setAssessmentPanelOpen(false);
            }}
            className={`p-2 rounded-lg spring-transition ${versionPanelOpen ? 'bg-canvas-base text-ink-900' : 'text-ink-400 hover:text-ink-900 hover:bg-black/5'}`}
            aria-label="Cronologia versioni"
            aria-expanded={versionPanelOpen}
          >
            <History size={16} />
          </button>

          {/* Assessment toggle */}
          <button
            onClick={() => {
              setAssessmentPanelOpen(!assessmentPanelOpen);
              setVersionPanelOpen(false);
            }}
            className={`p-2 rounded-lg spring-transition ${assessmentPanelOpen ? 'bg-canvas-base text-ink-900' : 'text-ink-400 hover:text-ink-900 hover:bg-black/5'}`}
            aria-label="Valutazione"
            aria-expanded={assessmentPanelOpen}
          >
            <ClipboardList size={16} />
          </button>

          <div className="w-px h-5 bg-canvas-border" />

          {/* Export */}
          <div className="relative">
            <Button
              size="sm"
              onClick={() => setExportMenuOpen(!exportMenuOpen)}
              icon={<Download size={14} />}
              aria-expanded={exportMenuOpen}
            >
              Esporta
              <ChevronDown size={12} className={`ml-1 spring-transition ${exportMenuOpen ? 'rotate-180' : ''}`} />
            </Button>

            {exportMenuOpen && (
              <div
                className="absolute top-full right-0 mt-2 w-48 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated overflow-hidden z-40"
                style={{ animation: 'scaleIn 0.2s cubic-bezier(0.16, 1, 0.3, 1)' }}
              >
                {[
                  { id: 'scorm12', label: 'SCORM 1.2' },
                  { id: 'pdf', label: 'PDF' },
                  { id: 'pptx', label: 'PPTX' },
                  { id: 'docx', label: 'DOCX' },
                  { id: 'html5', label: 'HTML5' },
                ].map((fmt) => (
                  <button
                    key={fmt.id}
                    disabled={isExporting}
                    onClick={async () => {
                      setExportMenuOpen(false);
                      setIsExporting(true);
                      try {
                        const res = await exportMaterial(materialId, fmt.id);
                        const data = res as Record<string, unknown>;
                        setIsExporting(false);
                        if (data.download_url) {
                          const a = document.createElement('a');
                          a.href = data.download_url as string;
                          a.download = '';
                          document.body.appendChild(a);
                          a.click();
                          a.remove();
                        }
                      } catch (err) {
                        console.error('Export failed:', err);
                        setIsExporting(false);
                      }
                    }}
                    className="w-full text-left px-4 py-2.5 text-[13px] text-ink-600 hover:bg-canvas-base hover:text-ink-900 spring-transition disabled:opacity-50"
                  >
                    {fmt.label}
                  </button>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>

      {/* Split Layout: Side Panel (modules+chat) | Content Editor */}
      <SplitLayout
        defaultLeftWidth={420}
        minLeftWidth={360}
        maxLeftWidth={520}
        left={
          <StudioSidePanel
            modules={modules}
            activeId={activeModuleId}
            onSelect={(modId) => {
              setActiveModuleId(modId);
              setEditingBlockId(null);
            }}
            onReorder={handleReorder}
            materialId={materialId}
          />
        }
        right={
          <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft overflow-hidden h-full flex flex-col relative">
            {/* The Paper Canvas */}
            <div className="flex-1 overflow-y-auto hide-scroll relative">
              <div className="px-20 py-24 flex flex-col items-center">
                <ContentEditor
                  blocks={activeBlocks}
                  sections={activeSections}
                  editingBlockId={editingBlockId}
                  focusedSectionId={focusedSectionId}
                  aiLoadingSectionId={aiLoadingSectionId}
                  onStartEdit={handleStartEdit}
                  onCancelEdit={handleCancelEdit}
                  onSaveBlockEdit={handleSaveBlockEdit}
                  onAIEditSection={handleAIEditSection}
                  onAICancelSection={handleAICancelSection}
                  onAISubmitSection={handleAISubmitSection}
                />
                <div className="w-full max-w-[640px]">
                  <BeatVisualAssetPanel
                    materialId={materialId}
                    beats={activeCanonicalBeats}
                    warnings={activeVisualWarnings}
                    candidateState={beatCandidates}
                    actionBeatId={beatActionId}
                    onLoadCandidates={handleLoadBeatCandidates}
                    onReplace={handleReplaceBeatVisualAsset}
                    onSuppress={handleSuppressBeatVisualAsset}
                    onEnableAuto={handleEnableAutoBeatVisualAsset}
                  />
                </div>
              </div>

              {/* Version History Slide-in */}
              <VersionHistoryPanel
                versions={activeModule.versions}
                open={versionPanelOpen}
                onClose={() => setVersionPanelOpen(false)}
                onRestore={() => { }}
              />

              {/* Assessment Slide-in */}
              <AssessmentPanel
                assessment={activeModule.assessment}
                open={assessmentPanelOpen}
                onClose={() => setAssessmentPanelOpen(false)}
                onUpdateQuestion={handleUpdateQuestion}
                onAddQuestion={handleAddQuestion}
                onRemoveQuestion={handleRemoveQuestion}
              />
            </div>
          </div>
        }
      />
    </div>
  );
}
