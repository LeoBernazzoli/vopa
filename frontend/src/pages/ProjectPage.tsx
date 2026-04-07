import { useState, useRef, useEffect, useCallback } from 'react';
import { useParams, useSearchParams, useNavigate } from 'react-router-dom';
import {
  FileText,
  Check,
  X,
  Users,
  Target,
  Clock,
  BookOpen,
  Download,
  Loader2,
  Eye,
  ExternalLink,
  ArrowLeft,
  Sparkles,
} from 'lucide-react';
import { SplitLayout } from '../layouts/SplitLayout.tsx';
import { Badge } from '../components/ui/Badge.tsx';
import { Button } from '../components/ui/Button.tsx';
import { ProgressBar } from '../components/ui/ProgressBar.tsx';
import { Spinner } from '../components/ui/Spinner.tsx';
import { SuggestedAnswers } from '../components/chat/SuggestedAnswers.tsx';
import { MarkdownContent } from '../components/ui/MarkdownContent.tsx';

import { EditorHeader } from '../components/studio/EditorHeader.tsx';
import { EditorCanvas } from '../components/studio/EditorCanvas.tsx';
import { parseHtmlToBlocks } from '../utils/htmlBlocks.ts';
import { parseHtmlToSections, replaceSectionHtml } from '../utils/htmlSections.ts';
import { patchBlock, documentJsonToBlocks } from '../utils/jsonBlocks.ts';
import type { DocumentJson, DocumentBlock } from '../types/documentJson.ts';
import type { BlockAction } from '../components/studio/BlockHoverHandle.tsx';
import { apiClient, getValidAccessToken } from '../api/client.ts';
import { getApiBaseUrl } from '../api/base.ts';
import { getLocalPublicRuntimeBootstrap } from '../api/dev.ts';
import {
  getProject,
  getProjectDocuments,
  getProjectChatSessions,
  createChatSession,
  updateProject,
} from '../api/projects.ts';
import { updateModule, regenerateSection } from '../api/materials.ts';
import { isLocalPublicRuntimeEnabled } from '../runtime/publicRuntime.ts';

const API_BASE_URL = getApiBaseUrl();

/* ── Types ── */

type Phase = 'loading' | 'chat' | 'config_ready' | 'approved' | 'structure' | 'generating' | 'ready' | 'error';

interface ChatMessage {
  id: string;
  role: 'user' | 'assistant' | 'system';
  content: string;
  message_type?: string;
  metadata?: Record<string, unknown>;
  options?: string[];
  created_at?: string;
}

interface ProjectDocument {
  id: string;
  filename: string;
  original_filename?: string;
  status: string;
  size_bytes: number;
  page_count: number | null;
  entity_count?: number;
  relation_count?: number;
}

interface StructureModule {
  title: string;
  order_index?: number;
  estimated_duration_min?: number;
  duration_minutes?: number;
  entities?: unknown[];
  entity_count?: number;
  bloom_target?: string;
  bloom_level?: string;
  description?: string;
}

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

/* ── Constants ── */

const FORMAT_LABELS: Record<string, string> = {
  course: 'Corso Completo',
  podcast: 'Copione Podcast',
  flashcard: 'Set di Flashcard',
  flashcards: 'Set di Flashcard',
  quiz: 'Schede di Verifica',
  slides: 'Slide/Presentazione',
  map: 'Mappa Concettuale',
};

const PHASE_STATUS_MAP: Record<Phase, { label: string; variant: 'default' | 'warning' | 'success' | 'error' }> = {
  loading: { label: 'Caricamento', variant: 'default' },
  chat: { label: 'Raccolta info', variant: 'default' },
  config_ready: { label: 'Config pronta', variant: 'warning' },
  approved: { label: 'Struttura...', variant: 'success' },
  structure: { label: 'Struttura pronta', variant: 'warning' },
  generating: { label: 'Generazione...', variant: 'success' },
  ready: { label: 'Completato', variant: 'success' },
  error: { label: 'Errore', variant: 'error' },
};

const BLOOM_COLORS: Record<string, string> = {
  remember: 'bg-blue-100 text-blue-700',
  understand: 'bg-emerald-100 text-emerald-700',
  apply: 'bg-amber-100 text-amber-700',
  analyze: 'bg-purple-100 text-purple-700',
  evaluate: 'bg-rose-100 text-rose-700',
  create: 'bg-ink-200 text-ink-900',
};

const EXPORT_FORMATS = [
  { value: 'pdf', label: 'PDF' },
  { value: 'pptx', label: 'PPTX' },
  { value: 'docx', label: 'DOCX' },
  { value: 'html5', label: 'HTML5' },
  { value: 'scorm12', label: 'SCORM 1.2' },
  { value: 'scorm2004', label: 'SCORM 2004' },
];

/* ── Helpers ── */

/**
 * Strip hidden protocol blocks from assistant content so they are never visible
 * during streaming or in final rendering.
 */
function stripHiddenTags(text: string): string {
  return text
    // Complete hidden blocks
    .replace(/:::OPTIONS:::[\s\S]*?:::END_OPTIONS:::/g, '')
    .replace(/<thinking>[\s\S]*?<\/thinking>/g, '')
    .replace(/<<<ACTION>>>[\s\S]*?<<<END_ACTION>>>/g, '')
    // Complete tags
    .replace(/<config_proposal>[\s\S]*?<\/config_proposal>/g, '')
    .replace(/<structure_proposal>[\s\S]*?<\/structure_proposal>/g, '')
    // Partial tags (streaming, closing tag not yet received)
    .replace(/:::OPTIONS:::[\s\S]*/g, '')
    .replace(/<thinking>[\s\S]*/g, '')
    .replace(/<<<ACTION>>>[\s\S]*/g, '')
    .replace(/<config_proposal[\s\S]*/g, '')
    .replace(/<structure_proposal[\s\S]*/g, '')
    .trim();
}

function parseOptionsBlock(text: string): { options: string[] | null; cleanText: string } {
  const startToken = ':::OPTIONS:::';
  const endToken = ':::END_OPTIONS:::';
  const startIdx = text.indexOf(startToken);
  if (startIdx === -1) return { options: null, cleanText: text };
  const endIdx = text.indexOf(endToken, startIdx);

  const before = text.slice(0, startIdx).trim();
  if (endIdx === -1) {
    // Keep streaming UI clean if block hasn't closed yet.
    return { options: null, cleanText: before };
  }

  const jsonStr = text.slice(startIdx + startToken.length, endIdx).trim();
  const after = text.slice(endIdx + endToken.length).trim();
  const cleanText = [before, after].filter(Boolean).join('\n\n');

  try {
    const arr = JSON.parse(jsonStr);
    if (Array.isArray(arr) && arr.every((o) => typeof o === 'string')) {
      return { options: arr.slice(0, 4), cleanText };
    }
  } catch {
    // ignore malformed options payload
  }
  return { options: null, cleanText };
}

function getMetadataOptions(metadata?: Record<string, unknown>): string[] | null {
  const raw = metadata?.options;
  if (!Array.isArray(raw)) return null;
  const opts = raw.filter((o): o is string => typeof o === 'string' && o.trim().length > 0).slice(0, 4);
  return opts.length > 0 ? opts : null;
}

function extractString(config: Record<string, unknown>, ...keys: string[]): string | null {
  for (const key of keys) {
    const val = config[key];
    if (typeof val === 'string' && val.trim()) return val;
    if (typeof val === 'number') return String(val);
  }
  return null;
}

function extractObjectAsString(config: Record<string, unknown>, ...keys: string[]): string {
  for (const key of keys) {
    const val = config[key];
    if (typeof val === 'string' && val.trim()) return val;
    if (typeof val === 'number') return String(val);
    if (typeof val === 'object' && val !== null && !Array.isArray(val)) {
      const obj = val as Record<string, unknown>;
      return [obj.role, obj.seniority, obj.department, obj.level]
        .filter((v) => typeof v === 'string' && v.trim())
        .join(' · ');
    }
  }
  return '';
}

function extractNumber(config: Record<string, unknown>, ...keys: string[]): number | null {
  for (const key of keys) {
    const val = config[key];
    if (typeof val === 'number') return val;
    if (typeof val === 'string') {
      const n = parseInt(val, 10);
      if (!isNaN(n)) return n;
    }
  }
  return null;
}

/* ── Sub-components ── */

function ConfigProposalCard({
  config,
  onApprove,
  onReject,
  isApproved,
}: {
  config: Record<string, unknown>;
  onApprove: () => void;
  onReject: () => void;
  isApproved: boolean;
}) {
  // Support both nested (course.title) and flat (title) structures
  const course = (config.course ?? config) as Record<string, unknown>;
  const chapters = (config.chapters ?? config.modules ?? config.moduli ?? config.capitoli ?? config.sections ?? []) as Record<string, unknown>[];

  const title = extractString(course, 'title', 'course_title', 'titolo', 'nome_corso', 'course_name') ?? '';
  const description = extractString(course, 'description', 'descrizione', 'overview', 'summary') ?? '';
  const audience = extractObjectAsString(course, 'target_audience', 'audience', 'pubblico', 'destinatari');
  const level = extractString(course, 'level', 'livello', 'difficulty', 'difficolta', 'seniority') ?? '';
  const totalHours = extractNumber(course, 'total_duration_hours', 'total_duration', 'durata_totale_ore');
  const totalMinutes = extractNumber(course, 'total_duration_minutes', 'duration_total_min', 'durata_totale', 'estimated_completion_time');
  const moduleMins = extractNumber(course, 'module_duration_minutes', 'duration_minutes', 'durata_modulo', 'module_length', 'module_duration_min');
  const structure = extractString(course, 'structure', 'struttura', 'module_structure') ?? '';
  const pedagogy = extractString(course, 'pedagogical_approach', 'approccio', 'methodology', 'metodo', 'approccio_pedagogico') ?? '';
  const assessment = extractString(course, 'assessment', 'valutazione', 'assessment_type', 'quiz_type', 'verifica') ?? '';
  const materialType = extractString(config as Record<string, unknown>, 'material_type') ?? '';

  return (
    <div
      className="bg-canvas-base border border-canvas-border rounded-2xl overflow-hidden"
      style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}
    >
      {/* Header */}
      <div className="px-5 pt-5 pb-4">
        <div className="flex items-center justify-between mb-3">
          <span className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
            Configurazione Proposta
          </span>
          {materialType && (
            <span className="text-[12px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1 rounded-full border border-canvas-border">
              {FORMAT_LABELS[materialType] || materialType}
            </span>
          )}
        </div>

        {title && (
          <h3 className="text-[16px] font-semibold text-ink-900 leading-snug">{title}</h3>
        )}
        {description && (
          <p className="text-[13px] text-ink-600 leading-relaxed mt-1.5">{description}</p>
        )}
      </div>

      {/* Meta chips */}
      {(audience || level || totalHours != null || totalMinutes != null || moduleMins != null) && (
        <div className="px-5 pb-4 flex flex-wrap gap-2">
          {audience && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1.5 rounded-lg border border-canvas-border">
              <Users size={12} className="text-ink-400" /> {audience}
            </span>
          )}
          {level && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1.5 rounded-lg border border-canvas-border">
              <Target size={12} className="text-ink-400" /> {level}
            </span>
          )}
          {totalHours != null && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1.5 rounded-lg border border-canvas-border">
              <Clock size={12} className="text-ink-400" /> {totalHours}h totali
            </span>
          )}
          {totalHours == null && totalMinutes != null && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1.5 rounded-lg border border-canvas-border">
              <Clock size={12} className="text-ink-400" /> {totalMinutes} min totali
            </span>
          )}
          {moduleMins != null && (
            <span className="inline-flex items-center gap-1.5 text-[11px] font-medium text-ink-600 bg-canvas-panel px-2.5 py-1.5 rounded-lg border border-canvas-border">
              <BookOpen size={12} className="text-ink-400" /> {moduleMins} min/modulo
            </span>
          )}
        </div>
      )}

      {/* Info rows */}
      {(pedagogy || assessment || structure) && (
        <div className="px-5 pb-4 space-y-2">
          {structure && (
            <div className="text-[12px]">
              <span className="font-semibold text-ink-600">Struttura: </span>
              <span className="text-ink-900">{structure}</span>
            </div>
          )}
          {pedagogy && (
            <div className="text-[12px]">
              <span className="font-semibold text-ink-600">Approccio: </span>
              <span className="text-ink-900">{pedagogy}</span>
            </div>
          )}
          {assessment && (
            <div className="text-[12px]">
              <span className="font-semibold text-ink-600">Valutazione: </span>
              <span className="text-ink-900">{assessment}</span>
            </div>
          )}
        </div>
      )}

      {/* Chapters */}
      {chapters.length > 0 && (
        <div className="border-t border-canvas-border px-5 py-4">
          <div className="flex items-center justify-between mb-3">
            <span className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
              {chapters.length} Capitoli
            </span>
          </div>
          <ol className="space-y-2">
            {chapters.map((ch, i) => {
              const chTitle = extractString(ch, 'title', 'titolo', 'name', 'nome') ?? `Capitolo ${i + 1}`;
              const chDur = extractNumber(ch, 'duration_minutes', 'durata', 'duration', 'durata_minuti');
              const chMods = extractNumber(ch, 'modules', 'module_count', 'moduli', 'num_modules');
              const chObjs = ((ch.learning_objectives ?? ch.objectives ?? ch.obiettivi) as string[] | undefined) ?? [];
              return (
                <li
                  key={i}
                  className="flex items-start gap-3 p-3 bg-canvas-panel rounded-xl border border-canvas-border"
                  style={{ animation: `slideIn 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${i * 0.06}s both` }}
                >
                  <span className="w-6 h-6 rounded-full bg-ink-900 text-white text-[11px] font-medium flex items-center justify-center shrink-0 mt-0.5">
                    {i + 1}
                  </span>
                  <div className="flex-1 min-w-0">
                    <p className="text-[13px] font-medium text-ink-900">{chTitle}</p>
                    <div className="flex items-center gap-3 mt-0.5">
                      {chDur != null && <span className="text-[11px] text-ink-400">{chDur} min</span>}
                      {chMods != null && <span className="text-[11px] text-ink-400">{chMods} moduli</span>}
                      {chObjs.length > 0 && <span className="text-[11px] text-ink-400">{chObjs.length} obiettivi</span>}
                    </div>
                  </div>
                </li>
              );
            })}
          </ol>
        </div>
      )}

      {/* Actions */}
      <div className="px-5 py-4 border-t border-canvas-border">
        {!isApproved ? (
          <div className="flex gap-2">
            <Button size="sm" onClick={onApprove} icon={<Check size={14} />}>
              Approva
            </Button>
            <Button size="sm" variant="ghost" onClick={onReject} icon={<X size={14} />}>
              Modifica
            </Button>
          </div>
        ) : (
          <div className="flex items-center gap-2 text-fn-green text-[13px] font-medium">
            <Check size={14} /> Configurazione approvata
          </div>
        )}
      </div>
    </div>
  );
}

function StructureProposalTree({
  modules,
  onApprove,
  onReject,
  isApproved,
}: {
  modules: StructureModule[];
  onApprove: () => void;
  onReject: () => void;
  isApproved: boolean;
}) {
  return (
    <div
      className="bg-canvas-base border border-canvas-border rounded-2xl p-5 space-y-4"
      style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}
    >
      <div className="flex items-center justify-between">
        <span className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
          Struttura Proposta
        </span>
        <span className="text-[12px] text-ink-400">{modules.length} moduli</span>
      </div>

      <ol className="space-y-2">
        {modules.map((mod, i) => {
          const bloomLevel = mod.bloom_target || mod.bloom_level || '';
          const duration = mod.estimated_duration_min || mod.duration_minutes || 0;
          const entityCount = Array.isArray(mod.entities)
            ? mod.entities.length
            : (mod.entity_count || 0);

          return (
            <li
              key={i}
              className="flex items-center gap-3 p-3 bg-canvas-panel rounded-xl border border-canvas-border"
              style={{ animation: `slideIn 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${i * 0.08}s both` }}
            >
              <span className="w-6 h-6 rounded-full bg-ink-900 text-white text-[11px] font-medium flex items-center justify-center shrink-0">
                {i + 1}
              </span>
              <div className="flex-1 min-w-0">
                <p className="text-[13px] font-medium text-ink-900 truncate">{mod.title}</p>
                <div className="flex items-center gap-3 mt-0.5">
                  {bloomLevel && (
                    <span className={`text-[10px] font-medium px-2 py-0.5 rounded-full ${BLOOM_COLORS[bloomLevel] ?? 'bg-stone-100 text-ink-600'}`}>
                      {bloomLevel}
                    </span>
                  )}
                  {duration > 0 && <span className="text-[11px] text-ink-400">{duration} min</span>}
                  {entityCount > 0 && <span className="text-[11px] text-ink-400">{entityCount} entit&agrave;</span>}
                </div>
              </div>
            </li>
          );
        })}
      </ol>

      {!isApproved && (
        <div className="flex flex-col gap-3 pt-6 border-t border-canvas-border mt-4">
          <button
            onClick={onApprove}
            className="w-full flex items-center justify-center gap-2 py-4 bg-gradient-to-br from-ink-900 to-indigo-900 text-white rounded-xl shadow-interaction hover:shadow-elevated hover:opacity-95 spring-transition relative overflow-hidden group"
          >
            <div className="absolute inset-0 bg-white/10 translate-y-full group-hover:translate-y-0 spring-transition rounded-xl" />
            <Sparkles size={18} className="relative z-10" />
            <span className="relative z-10 font-medium text-[15px] tracking-wide">Genera Corso</span>
          </button>

          <button
            onClick={onReject}
            className="w-full flex items-center justify-center py-3 text-[13px] font-medium text-ink-600 hover:text-ink-900 hover:bg-black/5 rounded-xl spring-transition"
          >
            Modifica parametri
          </button>
        </div>
      )}
      {isApproved && (
        <div className="flex items-center gap-2 pt-2 text-fn-green text-[13px] font-medium">
          <Check size={14} /> Struttura approvata
        </div>
      )}
    </div>
  );
}

function DocumentSelector({
  documents,
  selectedIds,
  onToggle,
  projectId,
  onDocumentsLinked,
}: {
  documents: ProjectDocument[];
  selectedIds: Set<string>;
  onToggle: (id: string) => void;
  projectId: string;
  onDocumentsLinked: (newDocs: ProjectDocument[]) => void;
}) {
  const [showLibrary, setShowLibrary] = useState(false);
  const [userDocs, setUserDocs] = useState<ProjectDocument[]>([]);
  const [loadingLibrary, setLoadingLibrary] = useState(false);
  const [linking, setLinking] = useState(false);
  const [librarySelected, setLibrarySelected] = useState<Set<string>>(new Set());

  const readyDocs = documents.filter((d) => d.status === 'ready');
  const linkedIds = new Set(documents.map((d) => d.id));

  const loadUserDocs = useCallback(async () => {
    setLoadingLibrary(true);
    try {
      const res = await apiClient.get('/documents');
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      const docs: ProjectDocument[] = res.data.map((d: any) => ({
        id: d.id,
        filename: d.filename,
        original_filename: d.original_filename,
        status: d.status,
        size_bytes: d.size_bytes || 0,
        page_count: d.page_count ?? null,
        entity_count: d.entity_count || 0,
        relation_count: d.relation_count || 0,
      }));
      setUserDocs(docs.filter((d) => !linkedIds.has(d.id)));
    } catch {
      // ignore
    } finally {
      setLoadingLibrary(false);
    }
  }, [linkedIds]);

  const handleShowLibrary = useCallback(() => {
    setShowLibrary(true);
    setLibrarySelected(new Set());
    loadUserDocs();
  }, [loadUserDocs]);

  const handleLinkSelected = useCallback(async () => {
    if (librarySelected.size === 0 || linking) return;
    setLinking(true);
    try {
      await apiClient.post(`/projects/${projectId}/documents`, {
        document_ids: [...librarySelected],
      });
      const linked = userDocs.filter((d) => librarySelected.has(d.id));
      onDocumentsLinked(linked);
      setShowLibrary(false);
      setLibrarySelected(new Set());
    } catch (err) {
      console.error('Failed to link documents:', err);
    } finally {
      setLinking(false);
    }
  }, [librarySelected, linking, projectId, userDocs, onDocumentsLinked]);

  const toggleLibraryDoc = useCallback((id: string) => {
    setLibrarySelected((prev) => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
  }, []);

  return (
    <div className="px-6 py-3 border-b border-canvas-border">
      <div className="flex items-center justify-between mb-2">
        <span className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
          Documenti sorgente
        </span>
        <div className="flex items-center gap-2">
          {documents.length > 0 && (
            <span className="text-[11px] text-ink-400">
              {selectedIds.size}/{readyDocs.length} selezionati
            </span>
          )}
          <button
            onClick={handleShowLibrary}
            className="text-[11px] font-medium text-ink-600 hover:text-ink-900 spring-transition"
          >
            + Aggiungi
          </button>
        </div>
      </div>

      {/* Linked documents */}
      {documents.length > 0 && (
        <div className="flex flex-col gap-1 max-h-32 overflow-y-auto hide-scroll">
          {documents.map((doc) => {
            const isReady = doc.status === 'ready';
            return (
              <label
                key={doc.id}
                className={`flex items-center gap-2.5 py-1.5 px-2 rounded-lg cursor-pointer hover:bg-canvas-base spring-transition ${!isReady ? 'opacity-50 cursor-not-allowed' : ''}`}
              >
                <input
                  type="checkbox"
                  checked={selectedIds.has(doc.id)}
                  onChange={() => isReady && onToggle(doc.id)}
                  disabled={!isReady}
                  className="accent-ink-900 w-3.5 h-3.5 rounded"
                />
                <FileText size={14} className="text-ink-400 shrink-0" />
                <span className="text-[12px] text-ink-900 font-medium truncate flex-1">
                  {doc.original_filename || doc.filename}
                </span>
                {!isReady && (
                  <span className="text-[10px] text-fn-amber font-medium">
                    {doc.status === 'processing' ? 'In elaborazione' : doc.status}
                  </span>
                )}
              </label>
            );
          })}
        </div>
      )}

      {/* Empty state */}
      {documents.length === 0 && !showLibrary && (
        <button
          onClick={handleShowLibrary}
          className="w-full py-3 text-center text-[12px] text-ink-400 hover:text-ink-600 spring-transition"
        >
          Nessun documento collegato. Clicca per aggiungere dalla libreria.
        </button>
      )}

      {/* Library picker */}
      {showLibrary && (
        <div className="mt-2 bg-canvas-base rounded-xl border border-canvas-border p-3" style={{ animation: 'fadeUp 0.3s ease-out' }}>
          <div className="flex items-center justify-between mb-2">
            <span className="text-[11px] font-bold uppercase tracking-[0.12em] text-ink-400">
              Libreria documenti
            </span>
            <button onClick={() => setShowLibrary(false)} className="text-ink-400 hover:text-ink-900 spring-transition">
              <X size={14} />
            </button>
          </div>
          {loadingLibrary ? (
            <div className="py-4 text-center text-[12px] text-ink-400">Caricamento...</div>
          ) : userDocs.length === 0 ? (
            <div className="py-4 text-center text-[12px] text-ink-400">
              Nessun documento disponibile. Caricane dalla pagina Documenti.
            </div>
          ) : (
            <>
              <div className="flex flex-col gap-1 max-h-32 overflow-y-auto hide-scroll">
                {userDocs.map((doc) => {
                  const isReady = doc.status === 'ready';
                  return (
                    <label
                      key={doc.id}
                      className={`flex items-center gap-2.5 py-1.5 px-2 rounded-lg cursor-pointer hover:bg-canvas-panel spring-transition ${!isReady ? 'opacity-40' : ''}`}
                    >
                      <input
                        type="checkbox"
                        checked={librarySelected.has(doc.id)}
                        onChange={() => isReady && toggleLibraryDoc(doc.id)}
                        disabled={!isReady}
                        className="accent-ink-900 w-3.5 h-3.5 rounded"
                      />
                      <FileText size={14} className="text-ink-400 shrink-0" />
                      <span className="text-[12px] text-ink-900 font-medium truncate flex-1">
                        {doc.original_filename || doc.filename}
                      </span>
                      {!isReady && (
                        <span className="text-[10px] text-fn-amber font-medium">
                          {doc.status === 'processing' ? 'Elaborazione' : doc.status}
                        </span>
                      )}
                    </label>
                  );
                })}
              </div>
              {librarySelected.size > 0 && (
                <button
                  onClick={handleLinkSelected}
                  disabled={linking}
                  className="mt-2 w-full py-2 bg-ink-900 text-white rounded-lg text-[12px] font-medium hover:opacity-90 spring-transition disabled:opacity-50"
                >
                  {linking ? 'Collegamento...' : `Aggiungi ${librarySelected.size} documento${librarySelected.size > 1 ? 'i' : ''}`}
                </button>
              )}
            </>
          )}
        </div>
      )}
    </div>
  );
}

/* ── Chat Panel (Left) ── */

interface SelectionContext {
  type: 'section' | 'text' | 'module';
  label: string;
  moduleId: string;
  sectionId?: string;
  selectedText?: string;
}

/** Build a text summary of document blocks for LLM context */
function buildDocumentContext(doc: DocumentJson): string {
  return doc.blocks.map((b, i) => {
    const r = b as Record<string, unknown>;
    switch (b.type) {
      case 'heading': return `[${i}] HEADING: "${r.text}"`;
      case 'paragraph': return `[${i}] PARAGRAPH: ${String(r.html || '').replace(/<[^>]+>/g, '').slice(0, 80)}`;
      case 'callout': return `[${i}] CALLOUT: ${String(r.html || '').replace(/<[^>]+>/g, '').slice(0, 60)}`;
      case 'quiz_mc': case 'quiz_mr': return `[${i}] ${b.type.toUpperCase()}: "${r.question}"`;
      case 'quiz_tf': return `[${i}] QUIZ_TF: "${r.statement}"`;
      case 'quiz_open': return `[${i}] QUIZ_OPEN: "${r.question}"`;
      case 'quiz_match': return `[${i}] QUIZ_MATCH: ${(r.pairs as {left:string}[])?.length || 0} pairs`;
      case 'quiz_fill': return `[${i}] QUIZ_FILL: "${r.text}"`;
      case 'columns': return `[${i}] COLUMNS: ${(r.content as string[])?.length || 0} cols`;
      default: return `[${i}] ${b.type.toUpperCase()}`;
    }
  }).join('\n');
}

/** Extract text content of blocks belonging to a section */
function getSectionContent(doc: DocumentJson, sectionTitle: string): string {
  const blocks = doc.blocks;
  let inSection = false;
  let headingLevel = 2;
  const parts: string[] = [];

  for (const b of blocks) {
    const r = b as Record<string, unknown>;
    if (b.type === 'heading' && String(r.text || '').toLowerCase() === sectionTitle.toLowerCase()) {
      inSection = true;
      headingLevel = (r.level as number) || 2;
      parts.push(String(r.text));
      continue;
    }
    if (inSection && b.type === 'heading') {
      const level = ((r as Record<string, unknown>).level as number) || 2;
      if (level <= headingLevel) break;
    }
    if (inSection) {
      if ('html' in r) parts.push(String(r.html || '').replace(/<[^>]+>/g, ''));
      else if ('text' in r) parts.push(String(r.text));
      else if ('question' in r) parts.push(String(r.question));
      else if ('statement' in r) parts.push(String(r.statement));
    }
  }
  return parts.join('\n');
}

/** Find the last block ID in a section identified by heading title */
function findLastBlockInSection(doc: DocumentJson, sectionTitle: string): string | null {
  const blocks = doc.blocks;
  // Find the heading block matching the section title
  let headingIdx = -1;
  for (let i = 0; i < blocks.length; i++) {
    const b = blocks[i] as Record<string, unknown>;
    if (b.type === 'heading' && (b.text as string)?.toLowerCase() === sectionTitle.toLowerCase()) {
      headingIdx = i;
      break;
    }
  }
  if (headingIdx < 0) return null;

  const headingLevel = ((blocks[headingIdx] as Record<string, unknown>).level as number) || 2;
  // Find the last block before the next heading of same or higher level
  let lastIdx = headingIdx;
  for (let i = headingIdx + 1; i < blocks.length; i++) {
    const b = blocks[i] as Record<string, unknown>;
    if (b.type === 'heading') {
      const level = (b.level as number) || 2;
      if (level <= headingLevel) break;
    }
    lastIdx = i;
  }
  return (blocks[lastIdx] as Record<string, unknown>).id as string;
}

function ChatPanel({
  messages,
  phase,
  isStreaming,
  onSend,
  onApproveConfig,
  onRejectConfig,
  onApproveStructure,
  onRejectStructure,
  configApproved,
  structureApproved,
  structureModules,
  documents,
  selectedDocIds,
  onToggleDoc,
  projectId,
  onDocumentsLinked,
  selectionContext,
  onClearSelection,
}: {
  messages: ChatMessage[];
  phase: Phase;
  isStreaming: boolean;
  onSend: (text: string) => void;
  onApproveConfig: () => void;
  onRejectConfig: () => void;
  onApproveStructure: () => void;
  onRejectStructure: () => void;
  configApproved: boolean;
  structureApproved: boolean;
  structureModules: StructureModule[];
  documents: ProjectDocument[];
  selectedDocIds: Set<string>;
  onToggleDoc: (id: string) => void;
  projectId: string;
  onDocumentsLinked: (newDocs: ProjectDocument[]) => void;
  selectionContext?: SelectionContext | null;
  onClearSelection?: () => void;
}) {
  const [inputText, setInputText] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages.length, messages[messages.length - 1]?.content]);

  const handleSubmit = () => {
    const text = (inputRef.current?.value || inputText).trim();
    if (!text || isStreaming) return;
    // Prepend selection context if present
    let messageText = text;
    if (selectionContext) {
      const ctx = selectionContext.type === 'section'
        ? `[Contesto: sezione "${selectionContext.label}"]`
        : selectionContext.type === 'text'
          ? `[Contesto: testo selezionato "${selectionContext.selectedText?.slice(0, 80)}..."]`
          : '';
      if (ctx) messageText = `${ctx}\n${text}`;
    }
    onSend(messageText);
    setInputText('');
    if (inputRef.current) inputRef.current.value = '';
  };

  const pendingOptions = (() => {
    if (messages.length === 0) return null;
    const lastMsg = messages[messages.length - 1];
    if (lastMsg.role !== 'assistant') return null;
    const direct = lastMsg.options && lastMsg.options.length > 0 ? lastMsg.options : null;
    if (direct) return direct;
    const fromMetadata = getMetadataOptions(lastMsg.metadata);
    if (fromMetadata) return fromMetadata;
    const parsed = parseOptionsBlock(lastMsg.content || '').options;
    return parsed && parsed.length > 0 ? parsed : null;
  })();

  const status = PHASE_STATUS_MAP[phase];

  return (
    <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft flex flex-col overflow-hidden h-full">
      {/* Header */}
      <div className="px-6 pt-5 pb-3 flex items-center justify-between">
        <h2 className="text-[15px] font-semibold text-ink-900 tracking-tight flex items-center gap-2">
          <div className="w-2 h-2 rounded-full bg-ink-900 mt-0.5" />
          VOPA Engine
        </h2>
        <Badge variant={status.variant}>{status.label}</Badge>
      </div>

      {/* Document Selector */}
      <DocumentSelector
        documents={documents}
        selectedIds={selectedDocIds}
        onToggle={onToggleDoc}
        projectId={projectId}
        onDocumentsLinked={onDocumentsLinked}
      />

      {/* Messages */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto px-6 py-5 space-y-6 hide-scroll"
      >
        {messages.length === 0 && !isStreaming && phase !== 'loading' && (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <p className="text-ink-400 text-[15px] font-medium mb-2">
              Descrivi il materiale che vuoi creare
            </p>
            <p className="text-ink-400 text-[13px] max-w-xs">
              L'AI ti guider&agrave; nella configurazione, raccogliendo tutte le informazioni necessarie.
            </p>
          </div>
        )}

        {phase === 'loading' && (
          <div className="flex items-center justify-center h-full">
            <Spinner size={24} />
          </div>
        )}

        {messages.map((msg) => {
          if (msg.message_type === 'config_proposal' && msg.metadata?.proposed_config) {
            const textContent = stripHiddenTags(msg.content || '');
            return (
              <div key={msg.id} className="space-y-4">
                {textContent && (
                  <div className="space-y-1">
                    <MarkdownContent content={textContent} className="font-editorial text-[15px] text-ink-600 leading-relaxed" />
                  </div>
                )}
                <ConfigProposalCard
                  config={msg.metadata.proposed_config as Record<string, unknown>}
                  onApprove={onApproveConfig}
                  onReject={onRejectConfig}
                  isApproved={configApproved}
                />
              </div>
            );
          }

          if (msg.message_type === 'structure_proposal') {
            const textContent = stripHiddenTags(msg.content || '');
            // Only show the structure card if modules have been loaded (from backend build_structure)
            // Otherwise just show the AI's text content as a regular message
            if (structureModules.length === 0) {
              if (!textContent) return null;
              return (
                <div key={msg.id} className="space-y-1">
                  <MarkdownContent content={textContent} className="font-editorial text-[15px] text-ink-600 leading-relaxed" />
                </div>
              );
            }
            return (
              <div key={msg.id} className="space-y-4">
                {textContent && (
                  <div className="space-y-1">
                    <MarkdownContent content={textContent} className="font-editorial text-[15px] text-ink-600 leading-relaxed" />
                  </div>
                )}
                <StructureProposalTree
                  modules={structureModules}
                  onApprove={onApproveStructure}
                  onReject={onRejectStructure}
                  isApproved={structureApproved}
                />
              </div>
            );
          }

          if (msg.role === 'system') {
            return (
              <div key={msg.id} className="flex justify-center my-2">
                <span className="text-[12px] text-ink-400 font-medium bg-canvas-base px-3 py-1 rounded-full">
                  {msg.content}
                </span>
              </div>
            );
          }

          if (msg.role === 'user') {
            return (
              <div key={msg.id} className="pl-4 border-l border-ink-900">
                <p className="text-[14px] text-ink-900 leading-relaxed">{msg.content}</p>
              </div>
            );
          }

          // Strip hidden protocol blocks from assistant text (safety net for server-loaded messages).
          const cleanContent = stripHiddenTags(msg.content || '');
          if (!cleanContent) return null;
          return (
            <div key={msg.id} className="space-y-1">
              <MarkdownContent content={cleanContent} className="font-editorial text-[15px] text-ink-600 leading-relaxed" />
            </div>
          );
        })}

        {isStreaming && (
          <div className="flex items-center text-[12px] font-medium text-ink-900 gap-2">
            <span className="w-1.5 h-1.5 rounded-full bg-ink-900" style={{ animation: 'pulse 1.5s ease-in-out infinite' }} />
            Sta scrivendo...
          </div>
        )}
      </div>

      {/* Input */}
      <div className="px-6 pb-5 pt-2">
        {pendingOptions && pendingOptions.length > 0 && (
          <div className="mb-3">
            <p className="text-[10px] uppercase tracking-[0.12em] text-ink-400 font-semibold mb-1.5">
              Risposte suggerite
            </p>
            <SuggestedAnswers
              options={pendingOptions}
              onSelect={(opt) => onSend(opt)}
              disabled={isStreaming}
            />
          </div>
        )}

        {/* Selection context chip */}
        {selectionContext && (
          <div className="flex items-center gap-2 px-3 py-1.5 mb-2 bg-canvas-base rounded-lg border border-canvas-border" style={{ animation: 'scaleIn 0.15s ease-out' }}>
            <span className="text-[12px]">📌</span>
            <span className="text-[12px] text-ink-600 truncate flex-1">
              {selectionContext.type === 'section' && `Sezione: "${selectionContext.label}"`}
              {selectionContext.type === 'text' && `"${selectionContext.selectedText?.slice(0, 60)}..."`}
              {selectionContext.type === 'module' && `Modulo: ${selectionContext.label}`}
            </span>
            <button
              onClick={onClearSelection}
              className="text-ink-400 hover:text-ink-900 spring-transition shrink-0"
            >
              <X size={12} />
            </button>
          </div>
        )}

        <div className="border-b border-canvas-border pb-1 focus-within:border-ink-900 spring-transition">
          <div className="flex items-start gap-2">
            <span className="pt-2 text-[13px] font-semibold text-ink-400 select-none">&gt;</span>
            <textarea
              ref={inputRef}
              rows={1}
              value={inputText}
              onChange={(e) => setInputText(e.target.value)}
              onInput={(e) => setInputText((e.target as HTMLTextAreaElement).value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder={phase === 'ready' ? 'Modifica il corso...' : 'Scrivi la tua risposta...'}
              className="flex-1 bg-transparent py-2 text-[14px] text-ink-900 placeholder-ink-400 outline-none resize-none hide-scroll font-sans"
            />
            <button
              onClick={handleSubmit}
              disabled={isStreaming}
              className="mt-1 px-2 py-1 text-[11px] font-semibold uppercase tracking-[0.1em] text-ink-900 hover:bg-canvas-base spring-transition shrink-0 disabled:opacity-40"
            >
              {isStreaming ? <Loader2 size={14} className="animate-spin" /> : 'Invia'}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

/* ── Canvas (Right) ── */

function CanvasPanel({
  phase,
  project,
  documents,
  selectedDocCount,
  entityCount,
  relationCount,
  structureApproved,
  generatedModules,
}: {
  phase: Phase;
  project: { title: string; description: string | null } | null;
  documents: ProjectDocument[];
  selectedDocCount: number;
  entityCount: number;
  relationCount: number;
  structureApproved: boolean;
  generatedModules: GeneratedModule[];
}) {
  const [previewDoc, setPreviewDoc] = useState<{ url: string; filename: string; mimeType: string } | null>(null);

  const handleDocPreview = useCallback(async (docId: string) => {
    try {
      const { data } = await apiClient.get(`/documents/${docId}/download`);
      const d = data as Record<string, string>;
      setPreviewDoc({ url: d.url, filename: d.filename, mimeType: d.mime_type });
    } catch (err) {
      console.error('Preview failed:', err);
    }
  }, []);

  if (phase === 'loading') {
    return (
      <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft flex items-center justify-center h-full">
        <Spinner size={24} />
      </div>
    );
  }

  // ── Inline PDF Preview ──
  if (previewDoc) {
    const isPdf = previewDoc.mimeType === 'application/pdf';
    const isText = previewDoc.mimeType.startsWith('text/');
    return (
      <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft flex flex-col h-full overflow-hidden">
        {/* Preview header */}
        <div className="flex items-center gap-3 px-6 py-3 border-b border-canvas-border shrink-0">
          <button
            onClick={() => setPreviewDoc(null)}
            className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
            aria-label="Torna indietro"
          >
            <ArrowLeft size={16} />
          </button>
          <span className="text-[14px] font-medium text-ink-900 truncate flex-1">
            {previewDoc.filename}
          </span>
          <a
            href={previewDoc.url}
            target="_blank"
            rel="noopener noreferrer"
            className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
            aria-label="Apri in nuova scheda"
          >
            <ExternalLink size={16} />
          </a>
          <a
            href={previewDoc.url}
            download={previewDoc.filename}
            className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
            aria-label="Scarica"
          >
            <Download size={16} />
          </a>
        </div>
        {/* Preview content fills remaining space */}
        <div className="flex-1 min-h-0">
          {isPdf ? (
            <iframe
              src={`${previewDoc.url}#toolbar=0&navpanes=0`}
              className="w-full h-full rounded-b-3xl"
              title={previewDoc.filename}
            />
          ) : isText ? (
            <iframe
              src={previewDoc.url}
              className="w-full h-full rounded-b-3xl bg-white"
              title={previewDoc.filename}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-full gap-4 text-ink-400">
              <p className="text-[14px]">Anteprima non disponibile per questo formato.</p>
              <a
                href={previewDoc.url}
                download={previewDoc.filename}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-ink-900 text-white text-[13px] font-medium hover:opacity-90 spring-transition"
              >
                <Download size={14} /> Scarica file
              </a>
            </div>
          )}
        </div>
      </div>
    );
  }

  return (
    <div className="bg-canvas-panel flex-1 rounded-3xl border border-canvas-border shadow-craft flex flex-col h-full overflow-hidden">
      {/* Top bar */}
      <div className="px-8 pt-6 pb-4 flex items-center justify-between shrink-0">
          <div>
            <h1 className="text-[18px] font-semibold text-ink-900 tracking-tight">
              {project?.title || 'Progetto'}
            </h1>
            {project?.description && (
              <p className="text-[13px] text-ink-400 mt-0.5">{project.description}</p>
            )}
          </div>
          {phase === 'generating' && (
            <Button size="sm" variant="primary" disabled>
              <Spinner size={14} className="mr-1.5" /> Generazione
            </Button>
          )}
        </div>

      <div className="flex-1 min-h-0 min-w-0 px-8 pb-8 overflow-y-auto">
        {/* Default: Overview */}
        {(phase === 'chat' || phase === 'config_ready' || phase === 'structure') && !structureApproved && (
          <div className="space-y-8" style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}>
            {/* Stats */}
            <div className="grid grid-cols-3 gap-4">
              <div className="bg-canvas-base rounded-2xl p-5 border border-canvas-border">
                <div className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 mb-2">Documenti</div>
                <div className="text-[28px] font-light text-ink-900 tracking-tight">{selectedDocCount}</div>
                <div className="text-[12px] text-ink-400 mt-1">selezionati</div>
              </div>
              <div className="bg-canvas-base rounded-2xl p-5 border border-canvas-border">
                <div className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 mb-2">Entit&agrave; KG</div>
                <div className="text-[28px] font-light text-ink-900 tracking-tight">{entityCount.toLocaleString()}</div>
                <div className="text-[12px] text-ink-400 mt-1">estratte</div>
              </div>
              <div className="bg-canvas-base rounded-2xl p-5 border border-canvas-border">
                <div className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 mb-2">Relazioni</div>
                <div className="text-[28px] font-light text-ink-900 tracking-tight">{relationCount.toLocaleString()}</div>
                <div className="text-[12px] text-ink-400 mt-1">mappate</div>
              </div>
            </div>

            {/* Document Preview */}
            <div className="bg-canvas-base rounded-2xl border border-canvas-border p-6">
              <div className="flex items-center gap-2 mb-4">
                <FileText size={16} className="text-ink-400" />
                <span className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
                  Documenti sorgente
                </span>
              </div>
              {documents.length === 0 ? (
                <p className="text-[13px] text-ink-400 text-center py-8">
                  Nessun documento collegato al progetto.
                </p>
              ) : (
                <div className="space-y-2">
                  {documents.map((doc) => (
                    <div
                      key={doc.id}
                      className="flex items-center gap-3 p-3 bg-canvas-panel rounded-xl border border-canvas-border group"
                    >
                      <div className="w-9 h-9 rounded-lg bg-canvas-base border border-canvas-border flex items-center justify-center shrink-0">
                        <FileText size={16} className="text-ink-400" />
                      </div>
                      <div className="flex-1 min-w-0">
                        <p className="text-[13px] font-medium text-ink-900 truncate">
                          {doc.original_filename || doc.filename}
                        </p>
                        <div className="flex items-center gap-3 mt-0.5">
                          {doc.entity_count != null && doc.entity_count > 0 && (
                            <span className="text-[11px] text-ink-400">{doc.entity_count} entit&agrave;</span>
                          )}
                          {doc.relation_count != null && doc.relation_count > 0 && (
                            <span className="text-[11px] text-ink-400">{doc.relation_count.toLocaleString()} relazioni</span>
                          )}
                          {doc.status !== 'ready' && (
                            <span className="text-[10px] text-fn-amber font-medium">
                              {doc.status === 'processing' ? 'In elaborazione' : doc.status}
                            </span>
                          )}
                        </div>
                      </div>
                      {doc.status === 'ready' && (
                        <button
                          onClick={() => handleDocPreview(doc.id)}
                          className="p-2 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-canvas-base spring-transition opacity-0 group-hover:opacity-100"
                          aria-label="Anteprima documento"
                        >
                          <Eye size={16} />
                        </button>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>
        )}

        {/* Structure approved → awaiting generation */}
        {phase === 'approved' && (
          <div
            className="flex flex-col items-center justify-center h-full text-center"
            style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}
          >
            <div className="w-16 h-16 rounded-full bg-canvas-base border border-canvas-border flex items-center justify-center mb-6">
              <BookOpen size={24} className="text-ink-600" />
            </div>
            <p className="text-[16px] font-medium text-ink-900 mb-2">Configurazione approvata</p>
            <p className="text-[13px] text-ink-400 max-w-sm">
              Costruzione della struttura in corso...
            </p>
            <Spinner size={20} className="mt-4" />
          </div>
        )}

        {/* Generation in progress */}
        {phase === 'generating' && (
          <div className="space-y-6" style={{ animation: 'fadeUp 0.4s cubic-bezier(0.16, 1, 0.3, 1)' }}>
            <div>
              <div className="text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 mb-4">
                Progresso Generazione
              </div>
              <div className="space-y-4">
                {generatedModules.map((mod, i) => {
                  const hasContent = mod.content_html || mod.content_md;
                  const progress = hasContent ? 100 : 0;
                  const prevHasContent = generatedModules[i - 1]?.content_html || generatedModules[i - 1]?.content_md;
                  const isActive = !hasContent && (i === 0 || prevHasContent != null);
                  return (
                    <div
                      key={mod.id || i}
                      className="bg-canvas-base rounded-xl p-4 border border-canvas-border"
                      style={{ animation: `slideIn 0.3s cubic-bezier(0.16, 1, 0.3, 1) ${i * 0.1}s both` }}
                    >
                      <div className="flex items-center justify-between mb-2">
                        <div className="flex items-center gap-2">
                          <span className="w-5 h-5 rounded-full bg-ink-900 text-white text-[10px] font-medium flex items-center justify-center">
                            {i + 1}
                          </span>
                          <span className="text-[13px] font-medium text-ink-900">{mod.title}</span>
                        </div>
                        {progress === 100 && <Check size={16} className="text-fn-green" />}
                        {isActive && <Spinner size={14} className="text-ink-600" />}
                      </div>
                      <ProgressBar value={progress} />
                    </div>
                  );
                })}
              </div>
            </div>
          </div>
        )}

        {/* Error */}
        {phase === 'error' && (
          <div className="flex flex-col items-center justify-center h-full text-center">
            <p className="text-[14px] text-red-600 font-medium">Si &egrave; verificato un errore</p>
            <p className="text-[13px] text-ink-400 mt-1">Riprova o controlla la console per dettagli</p>
          </div>
        )}
      </div>

    </div>
  );
}

/* ── Main Page ── */

export function ProjectPage() {
  const { id: projectId } = useParams<{ id: string }>();
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  // Core data
  const [project, setProject] = useState<{ title: string; description: string | null } | null>(null);
  const [documents, setDocuments] = useState<ProjectDocument[]>([]);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [phase, setPhase] = useState<Phase>('loading');

  // Config
  const [configApproved, setConfigApproved] = useState(false);

  // Material & Structure
  const [materialId, setMaterialId] = useState<string | null>(null);
  const [structureModules, setStructureModules] = useState<StructureModule[]>([]);
  const [structureApproved, setStructureApproved] = useState(false);
  const [generatedModules, setGeneratedModules] = useState<GeneratedModule[]>([]);
  const [activeModuleId, setActiveModuleId] = useState<string | null>(null);

  // Auto-select first module with content if none selected
  useEffect(() => {
    if (!activeModuleId) {
      const first = generatedModules.find(m => m.content_html || m.content_md);
      if (first) setActiveModuleId(first.id);
    }
  }, [generatedModules, activeModuleId]);

  // KG stats
  const [entityCount, setEntityCount] = useState(0);
  const [relationCount, setRelationCount] = useState(0);

  // Selection context (preview → chat)
  const [selectionContext, setSelectionContext] = useState<SelectionContext | null>(null);

  // Track last interacted block for smart insertion from chat
  const lastInteractedBlockRef = useRef<string | null>(null);

  // Editor UI state (lifted from CanvasPanel for phase === 'ready')
  const [materialFormat, setMaterialFormat] = useState('course');
  const [chatOpen, setChatOpen] = useState(true);
  const [aiRewriting, setAiRewriting] = useState(false);
  const [pendingApprovals, setPendingApprovals] = useState<Map<string, { type: 'new_block' | 'ai_rewrite'; originalBlock?: DocumentBlock }>>(new Map());

  // UI
  const [selectedDocIds, setSelectedDocIds] = useState<Set<string>>(new Set());
  const sentInitialMessage = useRef(false);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const initCalledRef = useRef(false);

  useEffect(() => {
    if (projectId || !isLocalPublicRuntimeEnabled()) return;

    let cancelled = false;

    async function bootstrapProjectContext() {
      try {
        const bootstrap = await getLocalPublicRuntimeBootstrap();
        const bootstrapProjectId = bootstrap?.project?.id;
        if (!cancelled && bootstrapProjectId) {
          navigate(`/project/${bootstrapProjectId}`, { replace: true });
        }
      } catch (err) {
        console.error('ProjectPage local public runtime bootstrap error:', err);
        if (!cancelled) {
          setPhase('error');
        }
      }
    }

    void bootstrapProjectContext();

    return () => {
      cancelled = true;
    };
  }, [projectId, navigate]);

  // ── Initialization ──
  useEffect(() => {
    if (!projectId) return;
    // Guard against StrictMode double-mount causing duplicate session creation
    if (initCalledRef.current) return;
    initCalledRef.current = true;

    async function init() {
      try {
        // 1. Load project
        const proj = await getProject(projectId!);
        setProject({ title: proj.title, description: proj.description });

        // 2. Load documents
        try {
          const docs: ProjectDocument[] = await getProjectDocuments(projectId!);
          setDocuments(docs);
          setSelectedDocIds(new Set(docs.filter((d) => d.status === 'ready').map((d) => d.id)));
          let entities = 0, relations = 0;
          for (const doc of docs) {
            entities += doc.entity_count || 0;
            relations += doc.relation_count || 0;
          }
          setEntityCount(entities);
          setRelationCount(relations);
        } catch (err) {
          console.error('Failed to load project documents:', err);
        }

        // 3. Get or create chat session
        let sid: string;
        const sessions = await getProjectChatSessions(projectId!, 'configuration');
        if (sessions.length > 0) {
          // Backend sorts DESC by created_at — first element is the most recent
          sid = sessions[0].id;
        } else {
          const newSession = await createChatSession(projectId!, 'configuration');
          sid = newSession.id;
        }
        setSessionId(sid);

        // 4. Load messages
        const msgsRes = await apiClient.get(`/chat/sessions/${sid}/messages`);
        const msgs: ChatMessage[] = (msgsRes.data as ChatMessage[]).map((m) => {
          const { options: parsedOpts, cleanText } = parseOptionsBlock(m.content || '');
          const metadataOpts = getMetadataOptions(m.metadata);
          const options = metadataOpts ?? parsedOpts ?? undefined;
          return {
            ...m,
            content: m.role === 'assistant' ? stripHiddenTags(cleanText) : m.content,
            ...(options ? { options } : {}),
          };
        });
        setMessages(msgs);

        // 5. Load session detail
        const sessionRes = await apiClient.get(`/chat/sessions/${sid}`);
        const session = sessionRes.data;

        // 6. Determine phase based on session state
        if (session.material_id) {
          setMaterialId(session.material_id);
          setConfigApproved(true);

          const matRes = await apiClient.get(`/materials/${session.material_id}`);
          const matStatus = matRes.data.status;
          if (matRes.data.material_type) setMaterialFormat(matRes.data.material_type);

          if (matStatus === 'ready') {
            setStructureApproved(true);
            setPhase('ready');
            const modsRes = await apiClient.get(`/materials/${session.material_id}/modules`);
            setGeneratedModules(modsRes.data);
          } else if (matStatus === 'generating') {
            setStructureApproved(true);
            setPhase('generating');
            // Load modules immediately so progress is visible
            try {
              const modsRes = await apiClient.get(`/materials/${session.material_id}/modules`);
              setGeneratedModules(modsRes.data);
            } catch { /* poll will handle it */ }
            startPollingFn(session.material_id);
          } else if (matStatus === 'awaiting_approval' || matStatus === 'pending') {
            // Call structure endpoint — for 'pending' this also triggers build_structure on the backend
            const loadInitStructure = async (): Promise<StructureModule[]> => {
              const structRes = await apiClient.get(`/materials/${session.material_id}/structure`);
              return structRes.data.modules || [];
            };

            try {
              let mods = await loadInitStructure();
              console.log('[init] structure modules (first attempt):', mods.length, mods);

              // If empty and status was 'pending', backend may still be building — retry once
              if (mods.length === 0 && matStatus === 'pending') {
                await new Promise((r) => setTimeout(r, 1500));
                mods = await loadInitStructure();
                console.log('[init] structure modules (retry):', mods.length, mods);
              }

              if (mods.length > 0) {
                setStructureModules(mods);
                setPhase('structure');
                const hasStructureMsg = msgs.some((m: ChatMessage) => m.message_type === 'structure_proposal');
                if (!hasStructureMsg) {
                  setMessages((prev) => [
                    ...prev,
                    { id: `sys-struct-${Date.now()}`, role: 'assistant', content: 'Ecco la struttura proposta:', message_type: 'text', created_at: new Date().toISOString() },
                    { id: `struct-${Date.now()}`, role: 'assistant', content: '', message_type: 'structure_proposal', created_at: new Date().toISOString() },
                  ]);
                }
              } else {
                setPhase('approved');
              }
            } catch {
              setPhase('approved');
            }
          } else if (matStatus === 'error') {
            setPhase('error');
          }
        } else if (session.config_status === 'ready') {
          setPhase('config_ready');
        } else {
          setPhase('chat');
        }
      } catch (err) {
        console.error('ProjectPage init error:', err);
        setPhase('error');
      }
    }

    init();

    return () => {
      if (pollRef.current) clearInterval(pollRef.current);
    };
  }, [projectId]);

  // ── Auto-send initial message ──
  useEffect(() => {
    if (sentInitialMessage.current || !sessionId || phase !== 'chat' || messages.length > 0 || isStreaming) return;
    const format = searchParams.get('format');
    const prompt = searchParams.get('prompt');
    if (!format && !prompt) return;
    sentInitialMessage.current = true;
    const label = format ? (FORMAT_LABELS[format] || format) : '';
    const message = prompt
      ? (format ? `Vorrei creare: ${label}. ${prompt}` : prompt)
      : `Vorrei creare: ${label}`;
    setTimeout(() => sendMessage(message), 500);
  }, [sessionId, phase, messages.length, isStreaming, searchParams]);

  // ── Send message with SSE streaming ──
  const sendMessage = useCallback(async (content: string) => {
    if (!sessionId || !content.trim() || isStreaming) return;
    const text = content.trim();

    const userMsg: ChatMessage = {
      id: `temp-${Date.now()}`,
      role: 'user',
      content: text,
      message_type: 'text',
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, userMsg]);
    setIsStreaming(true);

    try {
      const accessToken = await getValidAccessToken();
      const response = await fetch(
        `${API_BASE_URL}/api/v1/chat/sessions/${sessionId}/messages`,
        {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${accessToken}`,
          },
          body: JSON.stringify({
            content: text,
            ...(phase === 'ready' ? (() => {
              const currentMod = generatedModules.find(m => m.id === activeModuleId);
              const currentDoc = currentMod?.content_json as unknown as DocumentJson | null;
              return currentDoc ? {
                document_context: buildDocumentContext(currentDoc),
                active_section: selectionContext?.label || undefined,
              } : {};
            })() : {}),
          }),
        },
      );

      if (!response.ok) throw new Error(`Chat failed: ${response.status}`);

      const reader = response.body?.getReader();
      if (!reader) throw new Error('No stream');

      const decoder = new TextDecoder();
      let buffer = '';
      let assistantContent = '';
      const assistantId = `assistant-${Date.now()}`;

      setMessages((prev) => [
        ...prev,
        { id: assistantId, role: 'assistant', content: '', created_at: new Date().toISOString() },
      ]);

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split('\n');
        buffer = lines.pop() ?? '';

        for (const line of lines) {
          if (!line.startsWith('data: ')) continue;
          const raw = line.slice(6).trim();
          if (!raw) continue;

          try {
            const data = JSON.parse(raw);

            if (data.token) {
              assistantContent += data.token;
              // Strip hidden protocol blocks before display during streaming.
              const cleanedContent = stripHiddenTags(assistantContent);
              setMessages((prev) =>
                prev.map((m) => (m.id === assistantId ? { ...m, content: cleanedContent } : m)),
              );
            }

            if (data.done) {
              const { options: parsedOptions, cleanText: withoutOptions } = parseOptionsBlock(assistantContent);
              const metadataOptions = getMetadataOptions(
                typeof data.metadata === 'object' && data.metadata !== null
                  ? (data.metadata as Record<string, unknown>)
                  : undefined,
              );
              const finalOptions = metadataOptions ?? parsedOptions ?? undefined;
              const cleanedFinalContent = stripHiddenTags(withoutOptions);
              setMessages((prev) =>
                prev.map((m) =>
                  m.id === assistantId
                    ? {
                      ...m,
                      content: cleanedFinalContent,
                      message_type: data.message_type,
                      metadata: data.metadata,
                      ...(finalOptions ? { options: finalOptions } : {}),
                    }
                    : m,
                ),
              );

              if (data.metadata?.proposed_config || data.message_type === 'config_proposal') {
                try {
                  const sessionRes = await apiClient.get(`/chat/sessions/${sessionId}`);
                  if (sessionRes.data.config_status === 'ready') {
                    setPhase('config_ready');
                  }
                } catch { /* ignore */ }
              }

              // Handle executed_actions from tool-use editor agent
              if (phase === 'ready' && data.metadata?.executed_actions && materialId && activeModuleId) {
                const actions = data.metadata.executed_actions as Array<Record<string, unknown>>;
                for (const action of actions) {
                  try {
                    if (action.action === 'add_block' && action.block) {
                      const mod = generatedModules.find(m => m.id === activeModuleId);
                      const doc = mod?.content_json as unknown as DocumentJson | null;

                      const afterBlockId = action.after_section && doc
                        ? findLastBlockInSection(doc, action.after_section as string)
                        : lastInteractedBlockRef.current;

                      handleAddBlock(action.block as Record<string, unknown>, afterBlockId ?? undefined, true);
                    } else if (action.action === 'rewrite_block' && action.section_title) {
                      // Trigger section regeneration via existing API
                      try {
                        const mod = generatedModules.find(m => m.id === activeModuleId);
                        if (mod) {
                          await regenerateSection(materialId, activeModuleId, {
                            section_title: action.section_title as string,
                            instructions: (action.instructions as string) || '',
                          });
                          // Reload module content
                          const modRes = await apiClient.get(`/materials/${materialId}/modules/${activeModuleId}`);
                          setGeneratedModules(prev => prev.map(m =>
                            m.id === activeModuleId ? { ...m, ...modRes.data } : m
                          ));
                        }
                      } catch (e) {
                        console.error('[rewrite_block] Failed:', e);
                      }
                    }
                  } catch (e) {
                    console.error('[executed_actions] Failed to apply action:', e);
                  }
                }
              }
            }
          } catch {
            // Ignore parse errors
          }
        }
      }
    } catch (err) {
      console.error('Stream error:', err);
      // Remove the optimistic user message on failure
      setMessages((prev) => prev.filter((m) => m.id !== userMsg.id));
    } finally {
      setIsStreaming(false);
    }
  }, [sessionId, isStreaming]);

  // ── Approve config ──
  const handleApproveConfig = useCallback(async () => {
    if (!sessionId) return;
    setConfigApproved(true);
    setPhase('approved');

    try {
      const res = await apiClient.post(`/chat/sessions/${sessionId}/config/approve`, {
        document_ids: Array.from(selectedDocIds),
      });
      const mid = res.data.material_id;
      setMaterialId(mid);

      setMessages((prev) => [
        ...prev,
        { id: `sys-approve-${Date.now()}`, role: 'system', content: 'Configurazione approvata. Costruzione struttura...', message_type: 'text', created_at: new Date().toISOString() },
      ]);

      // Load structure
      await loadStructure(mid);
    } catch (err) {
      console.error('Approve config error:', err);
      setPhase('error');
    }
  }, [sessionId, selectedDocIds]);

  // ── Load structure ──
  const loadStructure = async (mid: string) => {
    try {
      const res = await apiClient.get(`/materials/${mid}/structure`);
      let mods: StructureModule[] = res.data.modules || [];
      console.log('[loadStructure] modules (first attempt):', mods.length, mods);

      // Backend build_structure is synchronous but may return empty if not yet built — retry once
      if (mods.length === 0) {
        await new Promise((r) => setTimeout(r, 1500));
        const res2 = await apiClient.get(`/materials/${mid}/structure`);
        mods = res2.data.modules || [];
        console.log('[loadStructure] modules (retry):', mods.length, mods);
      }

      setStructureModules(mods);

      if (mods.length > 0) {
        setPhase('structure');
        setMessages((prev) => [
          ...prev,
          { id: `sys-struct-intro-${Date.now()}`, role: 'assistant', content: 'Ecco la struttura proposta basata sulla tua configurazione:', message_type: 'text', created_at: new Date().toISOString() },
          { id: `struct-${Date.now()}`, role: 'assistant', content: '', message_type: 'structure_proposal', created_at: new Date().toISOString() },
        ]);
      } else {
        setPhase('approved');
        setMessages((prev) => [
          ...prev,
          { id: `sys-struct-wait-${Date.now()}`, role: 'system', content: 'Costruzione struttura in corso...', message_type: 'text', created_at: new Date().toISOString() },
        ]);
      }
    } catch (err) {
      console.error('Structure error:', err);
      setPhase('error');
    }
  };

  // ── Approve structure ──
  const handleApproveStructure = useCallback(async () => {
    if (!materialId) return;
    setStructureApproved(true);
    setPhase('generating');

    // Initialize progress from current structure modules
    setGeneratedModules(structureModules.map((m, i) => ({
      id: `temp-${i}`,
      title: m.title,
      order_index: m.order_index || i,
      content_md: null,
      content_html: null,
      content_json: null,
      bloom_level: m.bloom_target || m.bloom_level || null,
      duration_minutes: m.estimated_duration_min || m.duration_minutes || null,
    })));

    const doApprove = async () => {
      await apiClient.post(`/materials/${materialId}/structure/approve`);
    };

    try {
      try {
        await doApprove();
      } catch (firstErr: unknown) {
        // 409 Conflict means the material status is wrong (e.g. still 'pending').
        // Calling GET /structure triggers build_structure which sets status to 'awaiting_approval'.
        const status = (firstErr as { response?: { status?: number } })?.response?.status;
        if (status === 409) {
          console.warn('[approveStructure] 409 conflict — loading structure to trigger status update, then retrying');
          await apiClient.get(`/materials/${materialId}/structure`);
          // Small delay for status to propagate
          await new Promise((r) => setTimeout(r, 800));
          await doApprove();
        } else {
          throw firstErr;
        }
      }

      setMessages((prev) => [
        ...prev,
        { id: `sys-gen-${Date.now()}`, role: 'system', content: 'Struttura approvata. Generazione contenuti in corso...', message_type: 'text', created_at: new Date().toISOString() },
      ]);
      startPollingFn(materialId);
    } catch (err) {
      console.error('Structure approve error:', err);
      setStructureApproved(false);
      setPhase('structure');
    }
  }, [materialId, structureModules]);

  // ── Poll generation status ──
  function startPollingFn(mid: string) {
    if (pollRef.current) clearInterval(pollRef.current);

    pollRef.current = setInterval(async () => {
      try {
        const [matRes, modsRes] = await Promise.all([
          apiClient.get(`/materials/${mid}`),
          apiClient.get(`/materials/${mid}/modules`),
        ]);

        const mods: GeneratedModule[] = modsRes.data;
        if (mods.length > 0) setGeneratedModules(mods);

        const status = matRes.data.status;
        if (status === 'ready') {
          if (pollRef.current) clearInterval(pollRef.current);
          setPhase('ready');
          setMessages((prev) => [
            ...prev,
            { id: `sys-done-${Date.now()}`, role: 'system', content: 'Generazione completata! Il materiale \u00e8 pronto.', message_type: 'text', created_at: new Date().toISOString() },
          ]);
        } else if (status === 'error') {
          if (pollRef.current) clearInterval(pollRef.current);
          setPhase('error');
        }
      } catch {
        // Keep polling
      }
    }, 5000);

    setTimeout(() => { if (pollRef.current) clearInterval(pollRef.current); }, 30 * 60 * 1000);
  }

  // ── Toggle document selection ──
  const handleToggleDoc = useCallback((docId: string) => {
    setSelectedDocIds((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  }, []);

  // ── Handle new documents linked from library ──
  const handleDocumentsLinked = useCallback((newDocs: ProjectDocument[]) => {
    setDocuments((prev) => [...prev, ...newDocs]);
    setSelectedDocIds((prev) => {
      const next = new Set(prev);
      for (const doc of newDocs) {
        if (doc.status === 'ready') next.add(doc.id);
      }
      return next;
    });
    // Update KG stats
    let entities = 0, relations = 0;
    for (const doc of newDocs) {
      entities += doc.entity_count || 0;
      relations += doc.relation_count || 0;
    }
    setEntityCount((prev) => prev + entities);
    setRelationCount((prev) => prev + relations);
  }, []);

  // ── Inline Editing Handlers ──

  /** Helper: get the active module's HTML content */
  const getActiveContentHtml = useCallback(() => {
    const mod = generatedModules.find((m) => m.id === activeModuleId);
    return mod?.content_html || mod?.content_md || '';
  }, [activeModuleId, generatedModules]);

  /** Persist updated HTML for a module (local state + API) */
  const persistContent = useCallback(async (modId: string, newHtml: string, newJson?: Record<string, unknown>) => {
    setGeneratedModules((prev) =>
      prev.map((m) => (m.id === modId ? { ...m, content_html: newHtml, ...(newJson ? { content_json: newJson } : {}) } : m))
    );
    if (!materialId) return;
    try {
      if (newJson) {
        await updateModule(materialId, modId, { content_json: newJson });
      } else {
        await updateModule(materialId, modId, { content_html: newHtml });
      }
    } catch (err) {
      console.error('Failed to save module:', err);
    }
  }, [materialId]);

  const handleSaveBlockEdit = useCallback((blockId: string, newHtml: string) => {
    lastInteractedBlockRef.current = blockId;
    if (!activeModuleId) return;
    const mod = generatedModules.find((m) => m.id === activeModuleId);
    if (!mod) return;

    // JSON path: use patchBlock for immutable update
    if (mod.content_json) {
      const doc = mod.content_json as unknown as DocumentJson;
      const block = doc.blocks.find((b) => b.id === blockId);
      if (!block) return;

      let updates: Partial<typeof block>;
      if (block.type === 'heading') {
        // Extract plain text for `text` field, keep full HTML for styling
        const tmp = document.createElement('div');
        tmp.innerHTML = newHtml;
        updates = { text: tmp.textContent?.trim() || '', html: newHtml };
      } else if (block.type === 'callout') {
        updates = { html: newHtml };
      } else if (block.type === 'paragraph') {
        // Tiptap returns full HTML with wrapper tag (e.g. <p>...</p>)
        // Extract inner content to avoid double-wrapping
        const tmp = document.createElement('div');
        tmp.innerHTML = newHtml;
        const firstChild = tmp.firstElementChild;
        updates = { html: firstChild ? firstChild.innerHTML : newHtml };
      } else {
        return;
      }

      const newDoc = patchBlock(doc, blockId, updates);
      const newContentHtml = documentJsonToBlocks(newDoc)
        .map(b => b.sourceHtml)
        .join('\n');
      void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);
      return;
    }

    // Legacy HTML path (fallback)
    const contentHtml = getActiveContentHtml();
    if (!contentHtml) return;
    const blocks = parseHtmlToBlocks(contentHtml);
    const block = blocks.find((b) => b.id === blockId);
    if (!block) return;

    let replacementHtml: string;
    if (block.type === 'heading') {
      const tmp = document.createElement('div');
      tmp.innerHTML = newHtml;
      const text = tmp.textContent?.trim() || '';
      const levelMatch = block.sourceHtml.match(/<(h[1-6])/i);
      const tag = levelMatch?.[1] || 'h2';
      replacementHtml = `<${tag}>${text}</${tag}>`;
    } else if (block.type === 'callout') {
      replacementHtml = `<blockquote>${newHtml}</blockquote>`;
    } else {
      replacementHtml = newHtml;
    }

    const newFullHtml = contentHtml.replace(block.sourceHtml, replacementHtml);
    void persistContent(activeModuleId, newFullHtml);
  }, [activeModuleId, generatedModules, getActiveContentHtml, persistContent]);

  const handleAISubmitSection = useCallback(async (sectionId: string, instructions: string) => {
    if (!activeModuleId || !materialId) return;
    const contentHtml = getActiveContentHtml();
    if (!contentHtml) return;

    const activeSections = parseHtmlToSections(contentHtml);
    const section = activeSections.find((s) => s.id === sectionId);
    if (!section) return;

    try {
      const sectionIdx = activeSections.indexOf(section);
      const contextBefore = sectionIdx > 0 ? activeSections[sectionIdx - 1].html : undefined;
      const contextAfter = sectionIdx < activeSections.length - 1 ? activeSections[sectionIdx + 1].html : undefined;

      const result = await regenerateSection(materialId, activeModuleId, {
        section_markdown: section.html,
        section_html: section.html,
        instructions,
        context_before: contextBefore,
        context_after: contextAfter,
      });

      const newSectionHtml = result.new_section_html || result.new_section_markdown;
      const newFullHtml = replaceSectionHtml(contentHtml, section, newSectionHtml);
      await persistContent(activeModuleId, newFullHtml);
    } catch (err) {
      console.error('Section regeneration failed:', err);
    }
  }, [activeModuleId, materialId, getActiveContentHtml, persistContent]);

  // ── Section selection → chat context ──
  const handleSectionSelect = useCallback((sectionId: string, sectionTitle: string) => {
    if (!activeModuleId) return;
    // Track position: find the last block of this section for smart insertion
    const mod = generatedModules.find(m => m.id === activeModuleId);
    if (mod?.content_json) {
      const doc = mod.content_json as unknown as DocumentJson;
      const lastId = findLastBlockInSection(doc, sectionTitle);
      if (lastId) lastInteractedBlockRef.current = lastId;
    }
    setSelectionContext({
      type: 'section',
      label: sectionTitle,
      moduleId: activeModuleId,
      sectionId,
    });
  }, [activeModuleId, generatedModules]);

  // ── Update project title ──
  const handleUpdateProjectTitle = useCallback(async (newTitle: string) => {
    if (!projectId) return;
    try {
      await updateProject(projectId, { title: newTitle });
      setProject(prev => prev ? { ...prev, title: newTitle } : prev);
    } catch (err) {
      console.error('[Title] Update failed:', err);
    }
  }, [projectId]);

  // ── AI rewrite of selected text (from floating toolbar) ──
  const handleAIRewriteSelection = useCallback(async (selectedText: string, instructions: string) => {
    if (!activeModuleId || !materialId) {
      console.warn('[AIRewrite] No activeModuleId or materialId');
      return;
    }
    setAiRewriting(true);
    try {
    const mod = generatedModules.find(m => m.id === activeModuleId);
    const doc = mod?.content_json as unknown as DocumentJson | null;

    if (doc) {
      // JSON doc path — find the block containing the selected text
      const matchBlock = doc.blocks.find(b => {
        const text = ('html' in b ? (b as Record<string, unknown>).html : '') as string ||
                     ('text' in b ? (b as Record<string, unknown>).text : '') as string ||
                     ('question' in b ? (b as Record<string, unknown>).question : '') as string ||
                     ('statement' in b ? (b as Record<string, unknown>).statement : '') as string;
        return text.includes(selectedText) || text.replace(/\s+/g, ' ').includes(selectedText.replace(/\s+/g, ' '));
      });

      const blockHtml = matchBlock
        ? documentJsonToBlocks({ ...doc, blocks: [matchBlock] })[0]?.sourceHtml || ''
        : documentJsonToBlocks(doc).map(b => b.sourceHtml).join('\n');

      try {
        const result = await regenerateSection(materialId, activeModuleId, {
          section_markdown: blockHtml,
          section_html: blockHtml,
          instructions: `Modifica SOLO il seguente testo: "${selectedText}"\n\nIstruzione: ${instructions}\n\nRiscrivi l'intera sezione mantenendo tutto il resto uguale.`,
        });
        const newHtml = result.new_section_html || result.new_section_markdown;

        if (matchBlock) {
          // Save original for revert
          const originalBlock = { ...matchBlock };
          // Update just the matched block
          const updates: Record<string, unknown> = {};
          if (matchBlock.type === 'paragraph') updates.html = newHtml.replace(/^<[^>]+>/, '').replace(/<\/[^>]+>$/, '');
          else if (matchBlock.type === 'heading') { updates.html = newHtml; updates.text = newHtml.replace(/<[^>]+>/g, ''); }
          else if ('html' in matchBlock) updates.html = newHtml;
          const newDoc = patchBlock(doc, matchBlock.id, updates as Partial<DocumentBlock>);
          const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
          await persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);

          // Mark as pending approval
          setPendingApprovals(prev => {
            const next = new Map(prev);
            next.set(matchBlock.id, { type: 'ai_rewrite', originalBlock: originalBlock as DocumentBlock });
            return next;
          });
        } else {
          await persistContent(activeModuleId, newHtml);
        }
      } catch (err) {
        console.error('[AIRewrite] JSON doc rewrite failed:', err);
      }
      return;
    }

    // Legacy HTML path fallback
    const contentHtml = getActiveContentHtml();
    if (!contentHtml) {
      console.warn('[AIRewrite] No active module content');
      return;
    }

    const activeSections = parseHtmlToSections(contentHtml);
    let section = activeSections.find((s) => s.html.includes(selectedText));
    if (!section) {
      const normalized = selectedText.replace(/\s+/g, ' ').trim();
      section = activeSections.find((s) => s.html.replace(/\s+/g, ' ').includes(normalized));
    }
    if (!section) {
      try {
        const result = await regenerateSection(materialId, activeModuleId, {
          section_markdown: contentHtml,
          section_html: contentHtml,
          instructions: `Modifica SOLO il seguente testo: "${selectedText}"\n\nIstruzione: ${instructions}\n\nRiscrivi l'intero contenuto mantenendo tutto il resto uguale.`,
        });
        const newHtml = result.new_section_html || result.new_section_markdown;
        await persistContent(activeModuleId, newHtml);
      } catch (err) {
        console.error('[AIRewrite] Failed with full content fallback:', err);
      }
      return;
    }

    try {
      const sectionIdx = activeSections.indexOf(section);
      const contextBefore = sectionIdx > 0 ? activeSections[sectionIdx - 1].html : undefined;
      const contextAfter = sectionIdx < activeSections.length - 1 ? activeSections[sectionIdx + 1].html : undefined;

      const result = await regenerateSection(materialId, activeModuleId, {
        section_markdown: section.html,
        section_html: section.html,
        instructions: `Modifica SOLO il seguente testo: "${selectedText}"\n\nIstruzione: ${instructions}\n\nRiscrivi l'intera sezione mantenendo tutto il resto uguale.`,
        context_before: contextBefore,
        context_after: contextAfter,
      });

      const newSectionHtml = result.new_section_html || result.new_section_markdown;
      const newFullHtml = replaceSectionHtml(contentHtml, section, newSectionHtml);
      await persistContent(activeModuleId, newFullHtml);
    } catch (err) {
      console.error('[AIRewrite] Section regeneration failed:', err);
    }
    } finally {
      setAiRewriting(false);
    }
  }, [activeModuleId, materialId, generatedModules, getActiveContentHtml, persistContent]);

  // ── Block actions (delete, move, duplicate) ──
  const handleBlockAction = useCallback((blockId: string, action: BlockAction) => {
    lastInteractedBlockRef.current = blockId;
    if (!activeModuleId) return;
    const mod = generatedModules.find((m) => m.id === activeModuleId);
    if (!mod?.content_json) return;

    const doc = mod.content_json as unknown as DocumentJson;
    const blocks = [...doc.blocks];
    const idx = blocks.findIndex((b) => b.id === blockId);
    if (idx === -1) return;

    let newBlocks = blocks;

    if (action === 'delete') {
      newBlocks = blocks.filter((_, i) => i !== idx);
    } else if (action === 'move-up' && idx > 0) {
      newBlocks = [...blocks];
      [newBlocks[idx - 1], newBlocks[idx]] = [newBlocks[idx], newBlocks[idx - 1]];
    } else if (action === 'move-down' && idx < blocks.length - 1) {
      newBlocks = [...blocks];
      [newBlocks[idx], newBlocks[idx + 1]] = [newBlocks[idx + 1], newBlocks[idx]];
    } else if (action === 'duplicate') {
      const clone = { ...blocks[idx], id: crypto.randomUUID().replace(/-/g, '').slice(0, 12) };
      newBlocks = [...blocks.slice(0, idx + 1), clone, ...blocks.slice(idx + 1)];
    } else {
      return;
    }

    const newDoc: DocumentJson = { ...doc, blocks: newBlocks };
    const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
    void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);
  }, [activeModuleId, generatedModules, persistContent]);

  // ── Update arbitrary fields on a block (for quiz, video, image, columns, etc.) ──
  const handleUpdateBlock = useCallback((blockId: string, updates: Record<string, unknown>) => {
    lastInteractedBlockRef.current = blockId;
    if (!activeModuleId) return;
    const mod = generatedModules.find((m) => m.id === activeModuleId);
    if (!mod?.content_json) return;

    const doc = mod.content_json as unknown as DocumentJson;
    const newDoc = patchBlock(doc, blockId, updates as Partial<DocumentBlock>);
    const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
    void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);
  }, [activeModuleId, generatedModules, persistContent]);

  // ── Approve / reject pending AI change ──
  const handleApprovePending = useCallback((blockId: string) => {
    setPendingApprovals(prev => {
      const next = new Map(prev);
      next.delete(blockId);
      return next;
    });
  }, []);

  const handleRejectPending = useCallback((blockId: string) => {
    const pending = pendingApprovals.get(blockId);
    if (!pending || !activeModuleId) {
      setPendingApprovals(prev => { const next = new Map(prev); next.delete(blockId); return next; });
      return;
    }

    const mod = generatedModules.find(m => m.id === activeModuleId);
    if (!mod?.content_json) return;
    const doc = mod.content_json as unknown as DocumentJson;

    if (pending.type === 'new_block') {
      // Remove the block entirely
      const newBlocks = doc.blocks.filter(b => b.id !== blockId);
      const newDoc: DocumentJson = { ...doc, blocks: newBlocks };
      const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
      void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);
    } else if (pending.type === 'ai_rewrite' && pending.originalBlock) {
      // Restore original block
      const newDoc = patchBlock(doc, blockId, pending.originalBlock);
      const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
      void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);
    }

    setPendingApprovals(prev => { const next = new Map(prev); next.delete(blockId); return next; });
  }, [pendingApprovals, activeModuleId, generatedModules, persistContent]);

  // ── Add block by type, optionally after a specific block ──
  const handleAddBlock = useCallback((blockTypeOrBlock: string | Record<string, unknown>, afterBlockId?: string, fromAI?: boolean) => {
    if (!activeModuleId) return;
    const mod = generatedModules.find((m) => m.id === activeModuleId);
    if (!mod?.content_json) return;

    const doc = mod.content_json as unknown as DocumentJson;
    const id = crypto.randomUUID().replace(/-/g, '').slice(0, 12);

    let newBlock: Record<string, unknown>;
    if (typeof blockTypeOrBlock === 'object') {
      // Pre-built block from generate-block API
      newBlock = { ...blockTypeOrBlock, id };
    } else {
    const blockType = blockTypeOrBlock;
    switch (blockType) {
      case 'heading':
        newBlock = { id, type: 'heading', level: 2, text: 'Nuovo titolo di sezione' };
        break;
      case 'callout':
        newBlock = { id, type: 'callout', html: 'Questo è un punto chiave da ricordare. Evidenzia qui le informazioni più importanti per lo studente.' };
        break;
      case 'image':
        newBlock = { id, type: 'image', src: '', caption: 'Descrizione dell\'immagine', alt: 'Immagine illustrativa' };
        break;
      case 'doc_image':
        newBlock = { id, type: 'doc_image', src: '', caption: 'Immagine dal documento originale', alt: 'Immagine dal documento' };
        break;
      case 'ai_image':
        newBlock = { id, type: 'ai_image', prompt: 'Un\'illustrazione professionale che rappresenta il concetto principale di questa sezione', src: '', caption: 'Immagine generata dall\'AI' };
        break;
      case 'video':
        newBlock = { id, type: 'video', url: '', caption: 'Video di approfondimento' };
        break;
      case 'columns':
        newBlock = { id, type: 'columns', columns: 2, content: [
          '<strong>Aspetti positivi</strong><br>Descrivi qui i vantaggi, i punti di forza o gli aspetti a favore dell\'argomento trattato.',
          '<strong>Aspetti critici</strong><br>Descrivi qui le limitazioni, i rischi o gli aspetti da considerare con attenzione.',
        ] };
        break;
      case 'quiz_mc':
        newBlock = { id, type: 'quiz_mc', question: 'Quale delle seguenti affermazioni è corretta riguardo all\'argomento trattato?', options: [
          { text: 'La risposta corretta è questa opzione, che descrive accuratamente il concetto', correct: true },
          { text: 'Questa opzione contiene un errore comune che gli studenti fanno spesso', correct: false },
          { text: 'Questa opzione è parzialmente vera ma incompleta o fuorviante', correct: false },
          { text: 'Questa opzione è chiaramente sbagliata e serve come distrattore', correct: false },
        ], explanation: 'La risposta corretta è la prima perché descrive accuratamente il concetto principale trattato nella sezione.' };
        break;
      case 'quiz_mr':
        newBlock = { id, type: 'quiz_mr', question: 'Seleziona tutte le affermazioni corrette riguardo all\'argomento trattato:', options: [
          { text: 'Prima affermazione corretta che lo studente deve identificare', correct: true },
          { text: 'Seconda affermazione corretta da selezionare', correct: true },
          { text: 'Affermazione sbagliata che funge da distrattore', correct: false },
          { text: 'Altra affermazione errata per verificare la comprensione', correct: false },
        ], explanation: 'Le prime due opzioni sono corrette perché riflettono i concetti chiave della sezione.' };
        break;
      case 'quiz_tf':
        newBlock = { id, type: 'quiz_tf', statement: 'L\'argomento principale di questa sezione afferma che il concetto descritto è fondamentale per la comprensione del tema.', correct: true, explanation: 'L\'affermazione è vera perché il concetto trattato è alla base della comprensione dell\'intero argomento.' };
        break;
      case 'quiz_open':
        newBlock = { id, type: 'quiz_open', question: 'Spiega con parole tue i concetti principali trattati in questa sezione e fornisci un esempio pratico di applicazione.', rubric: 'La risposta deve menzionare i concetti chiave, dimostrare comprensione del tema e includere almeno un esempio concreto.' };
        break;
      case 'quiz_match':
        newBlock = { id, type: 'quiz_match', pairs: [
          { left: 'Concetto A', right: 'La definizione precisa del primo concetto trattato' },
          { left: 'Concetto B', right: 'La definizione precisa del secondo concetto trattato' },
          { left: 'Concetto C', right: 'La definizione precisa del terzo concetto trattato' },
        ] };
        break;
      case 'quiz_fill':
        newBlock = { id, type: 'quiz_fill', text: 'Il concetto principale di questa sezione è ___ che si applica nel contesto di ___ per ottenere risultati migliori.', gaps: [{ position: 0, answer: 'termine chiave' }, { position: 1, answer: 'ambito specifico' }] };
        break;
      default: // paragraph
        newBlock = { id, type: 'paragraph', html: 'Inserisci qui il contenuto del nuovo paragrafo. Puoi descrivere concetti, fornire esempi o approfondire gli argomenti trattati nella sezione.', outerTag: 'p' };
        break;
    }
    }

    let newBlocks: DocumentJson['blocks'];
    if (afterBlockId) {
      const idx = doc.blocks.findIndex(b => b.id === afterBlockId);
      if (idx >= 0) {
        newBlocks = [...doc.blocks.slice(0, idx + 1), newBlock as DocumentJson['blocks'][number], ...doc.blocks.slice(idx + 1)];
      } else {
        newBlocks = [...doc.blocks, newBlock as DocumentJson['blocks'][number]];
      }
    } else {
      newBlocks = [...doc.blocks, newBlock as DocumentJson['blocks'][number]];
    }
    const newDoc: DocumentJson = { ...doc, blocks: newBlocks };
    const newContentHtml = documentJsonToBlocks(newDoc).map(b => b.sourceHtml).join('\n');
    void persistContent(activeModuleId, newContentHtml, newDoc as unknown as Record<string, unknown>);

    if (fromAI) {
      setPendingApprovals(prev => {
        const next = new Map(prev);
        next.set(id, { type: 'new_block' });
        return next;
      });
    }
  }, [activeModuleId, generatedModules, persistContent]);

  // Active module for EditorCanvas
  const activeModule = generatedModules.find(m => m.id === activeModuleId) || null;

  // ── Ready phase: full-width header + floating chat + editor ──
  if (phase === 'ready') {
    const chatW = 380;
    const chatGap = 16;
    const editorOffset = chatOpen ? chatW + chatGap : 0;

    return (
      <div className="h-full flex flex-col overflow-hidden relative">
        {/* Header — full width, but center content aligned to editor zone */}
        <EditorHeader
          projectTitle={project?.title || 'Progetto'}
          materialFormat={materialFormat}
          modules={generatedModules.map(m => ({ id: m.id, title: m.title }))}
          activeModuleId={activeModuleId}
          onModuleSelect={setActiveModuleId}
          onBack={() => navigate('/')}
          materialId={materialId}
          centerOffset={editorOffset}
          onTitleChange={handleUpdateProjectTitle}
        />

        {/* Below header: chat (floating) + editor (offset) */}
        <div className="flex-1 min-h-0 overflow-hidden relative">
          {/* Floating chat */}
          {chatOpen && (
            <div
              className="absolute left-3 top-3 bottom-3 z-30 flex flex-col overflow-hidden rounded-2xl"
              style={{ width: chatW, animation: 'fadeUp 0.15s ease-out' }}
            >
              <ChatPanel
                messages={messages}
                phase={phase}
                isStreaming={isStreaming}
                onSend={sendMessage}
                onApproveConfig={handleApproveConfig}
                onRejectConfig={() => { }}
                onApproveStructure={handleApproveStructure}
                onRejectStructure={() => {}}
                configApproved={configApproved}
                structureApproved={structureApproved}
                structureModules={structureModules}
                documents={documents}
                selectedDocIds={selectedDocIds}
                onToggleDoc={handleToggleDoc}
                projectId={projectId || ''}
                onDocumentsLinked={handleDocumentsLinked}
                selectionContext={selectionContext}
                onClearSelection={() => setSelectionContext(null)}
              />
            </div>
          )}

          {/* Editor — offset when chat is open */}
          <div
            className="h-full overflow-hidden spring-transition"
            style={{ marginLeft: editorOffset }}
          >
            <EditorCanvas
              activeModule={activeModule}
              onSaveBlockEdit={handleSaveBlockEdit}
              onAISubmitSection={handleAISubmitSection}
              onSectionSelect={handleSectionSelect}
              onAIRewriteSelection={handleAIRewriteSelection}
              onBlockAction={handleBlockAction}
              onAddBlock={handleAddBlock}
              onUpdateBlock={handleUpdateBlock}
              isAIRewriting={aiRewriting}
              pendingBlockIds={new Set(pendingApprovals.keys())}
              onApprovePending={handleApprovePending}
              onRejectPending={handleRejectPending}
            />
          </div>
        </div>

        {/* Toggle chat button — visible when chat is closed */}
        {!chatOpen && (
          <button
            onClick={() => setChatOpen(true)}
            className="absolute left-4 bottom-4 z-30 w-11 h-11 rounded-2xl flex items-center justify-center bg-canvas-panel border border-canvas-border text-ink-400 hover:text-ink-900 hover:border-ink-400 shadow-elevated spring-transition"
            title="Apri chat AI"
          >
            <Sparkles size={18} />
          </button>
        )}
      </div>
    );
  }

  // ── Pre-ready phases: original layout ──
  return (
    <div className="h-full flex flex-col overflow-hidden">
      <SplitLayout
        defaultLeftWidth={420}
        minLeftWidth={360}
        maxLeftWidth={520}
        left={
          <ChatPanel
            messages={messages}
            phase={phase}
            isStreaming={isStreaming}
            onSend={sendMessage}
            onApproveConfig={handleApproveConfig}
            onRejectConfig={() => { }}
            onApproveStructure={handleApproveStructure}
            onRejectStructure={() => {
              setStructureApproved(false);
              setPhase('config_ready');
              setMessages((prev) => [
                ...prev,
                { id: `sys-reject-struct-${Date.now()}`, role: 'system', content: 'Struttura rifiutata. Puoi inviare ulteriori istruzioni per modificare la configurazione.', message_type: 'text', created_at: new Date().toISOString() },
              ]);
            }}
            configApproved={configApproved}
            structureApproved={structureApproved}
            structureModules={structureModules}
            documents={documents}
            selectedDocIds={selectedDocIds}
            onToggleDoc={handleToggleDoc}
            projectId={projectId || ''}
            onDocumentsLinked={handleDocumentsLinked}
            selectionContext={selectionContext}
            onClearSelection={() => setSelectionContext(null)}
          />
        }
        right={
          <CanvasPanel
            phase={phase}
            project={project}
            documents={documents}
            selectedDocCount={selectedDocIds.size}
            entityCount={entityCount}
            relationCount={relationCount}
            structureApproved={structureApproved}
            generatedModules={generatedModules}
          />
        }
      />
    </div>
  );
}
