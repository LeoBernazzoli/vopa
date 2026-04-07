import { useState, useRef, useCallback, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore.ts';
import { FormatChip } from '../components/ui/FormatChip.tsx';
import { Card } from '../components/ui/Card.tsx';
import { getLocalPublicRuntimeBootstrap } from '../api/dev.ts';
import { listProjects, createProject, type ProjectResponse } from '../api/projects.ts';
import { apiClient } from '../api/client.ts';
import { useUIStore } from '../store/uiStore.ts';
import { isLocalPublicRuntimeEnabled } from '../runtime/publicRuntime.ts';
import {
  LayoutTemplate,
  Headphones,
  Copy,
  CheckSquare,
  ArrowUp,
  Plus,
  FileText,
  Film,
  Book,
  MoreHorizontal,
  ArrowRight,
  Clock,
  Layers,
  ArrowLeft,
  Paperclip,
  Presentation,
  Map,
  Search,
} from 'lucide-react';

/* ── Types ── */

interface DocDisplay {
  id: string;
  name: string;
  type: string;
  date: string;
  meta: string;
  status: string;
}

function formatBytes(bytes: number): string {
  if (bytes >= 1_000_000_000) return `${(bytes / 1_000_000_000).toFixed(1)} GB`;
  if (bytes >= 1_000_000) return `${(bytes / 1_000_000).toFixed(1)} MB`;
  if (bytes >= 1_000) return `${(bytes / 1_000).toFixed(0)} KB`;
  return `${bytes} B`;
}

function mimeToType(mime: string): string {
  if (mime.startsWith('video/')) return 'video';
  if (mime === 'application/pdf') return 'pdf';
  return 'doc';
}

function timeAgo(dateStr: string): string {
  const now = Date.now();
  const d = new Date(dateStr).getTime();
  const diffMs = now - d;
  const days = Math.floor(diffMs / 86400000);
  if (days < 1) return 'Caricato oggi';
  if (days === 1) return 'Caricato ieri';
  if (days < 7) return `Caricato ${days} giorni fa`;
  const weeks = Math.floor(days / 7);
  if (weeks === 1) return 'Caricato 1 sett fa';
  return `Caricato ${weeks} sett fa`;
}

// eslint-disable-next-line @typescript-eslint/no-explicit-any
function apiDocToDisplay(doc: any): DocDisplay {
  return {
    id: doc.id,
    name: doc.original_filename || doc.filename,
    type: mimeToType(doc.mime_type || ''),
    date: doc.uploaded_at ? timeAgo(doc.uploaded_at) : '',
    meta: formatBytes(doc.size_bytes || 0),
    status: doc.status || 'uploaded',
  };
}


const FORMAT_CHIPS = [
  { id: 'course', label: 'Corso Completo', icon: <LayoutTemplate className="w-3.5 h-3.5" /> },
  { id: 'podcast', label: 'Copione Podcast', icon: <Headphones className="w-3.5 h-3.5" /> },
  { id: 'flashcard', label: 'Set di Flashcard', icon: <Copy className="w-3.5 h-3.5" /> },
  { id: 'quiz', label: 'Schede di Verifica', icon: <CheckSquare className="w-3.5 h-3.5" /> },
  { id: 'slides', label: 'Slide', icon: <Presentation className="w-3.5 h-3.5" /> },
  { id: 'map', label: 'Mappa Concettuale', icon: <Map className="w-3.5 h-3.5" /> },
];

/* ── Helpers ── */

function FileIcon({ type }: { type: string }) {
  const className = "w-4 h-4";
  if (type === 'pdf') return <FileText className={className} />;
  if (type === 'video') return <Film className={className} />;
  return <Book className={className} />;
}

type View = 'home' | 'projects' | 'documents';

const PREVIEW_PROJECTS = 3;
const PREVIEW_DOCUMENTS = 5;

/* ── Main Component ── */

interface DashboardPageProps {
  initialView?: View;
}

export function DashboardPage({ initialView = 'home' }: DashboardPageProps) {
  const navigate = useNavigate();
  const fileInputRef = useRef<HTMLInputElement>(null);
  const [docSearchQuery, setDocSearchQuery] = useState('');
  const userName = useAuthStore((s) => s.user?.name) ?? 'Leo';
  const setSearchOpen = useUIStore((s) => s.setSearchOpen);
  const [view, setView] = useState<View>(initialView);
  const [selectedFormat, setSelectedFormat] = useState<string | null>(null);
  const [attachedDocs, setAttachedDocs] = useState<Set<string>>(new Set());
  const [showAttachPopover, setShowAttachPopover] = useState(false);
  const [textareaValue, setTextareaValue] = useState('');
  const [isCreating, setIsCreating] = useState(false);
  const [projects, setProjects] = useState<ProjectResponse[]>([]);
  const [documents, setDocuments] = useState<DocDisplay[]>([]);

  useEffect(() => {
    setView(initialView);
  }, [initialView]);

  useEffect(() => {
    if (initialView !== 'home' || !isLocalPublicRuntimeEnabled()) {
      return;
    }

    void getLocalPublicRuntimeBootstrap()
      .then((bootstrap) => {
        const projectId = bootstrap?.project?.id;
        if (projectId) {
          navigate(`/project/${projectId}`);
        }
      })
      .catch(() => {
        // Keep dashboard visible if local bootstrap fails.
      });
  }, [initialView, navigate]);

  // Load real projects and documents from API
  useEffect(() => {
    listProjects()
      .then(setProjects)
      .catch(() => {/* keep empty */});
    apiClient.get('/documents')
      .then((res) => setDocuments(res.data.map(apiDocToDisplay)))
      .catch(() => {/* keep empty */});
  }, []);

  const handleStart = useCallback(async () => {
    if (isCreating) return;
    setIsCreating(true);
    try {
      const title = textareaValue.trim() || 'Nuovo Progetto';
      const description = selectedFormat
        ? `Tipo: ${selectedFormat}. ${textareaValue.trim()}`
        : textareaValue.trim() || undefined;
      const project = await createProject(title, description);

      // Link selected documents to the new project
      if (attachedDocs.size > 0) {
        try {
          await apiClient.post(`/projects/${project.id}/documents`, {
            document_ids: [...attachedDocs],
          });
        } catch (err) {
          console.error('Failed to link documents to project:', err);
        }
      }

      const params = new URLSearchParams();
      if (selectedFormat) params.set('format', selectedFormat);
      if (textareaValue.trim()) params.set('prompt', textareaValue.trim());
      const qs = params.toString();
      navigate(`/project/${project.id}${qs ? `?${qs}` : ''}`);
    } catch (err) {
      console.error('Failed to create project:', err);
    } finally {
      setIsCreating(false);
    }
  }, [textareaValue, selectedFormat, attachedDocs, isCreating, navigate]);

  const handleOpenProject = useCallback((projectId: string) => {
    navigate(`/project/${projectId}`);
  }, [navigate]);

  const toggleDoc = useCallback((docId: string) => {
    setAttachedDocs((prev) => {
      const next = new Set(prev);
      if (next.has(docId)) next.delete(docId);
      else next.add(docId);
      return next;
    });
  }, []);

  const readyDocs = documents.filter((d) => d.status === 'ready');
  const filteredDocs = readyDocs.filter((d) =>
    !docSearchQuery || d.name.toLowerCase().includes(docSearchQuery.toLowerCase())
  );

  /* ── Full Projects Table ── */
  if (view === 'projects') {
    return (
      <div className="w-full flex flex-col items-center">
        <header className="px-16 pt-16 pb-8 max-w-5xl mx-auto w-full">
          <button onClick={() => navigate('/')} className="flex items-center gap-2 text-[13px] text-ink-400 hover:text-ink-900 spring-transition mb-6" aria-label="Torna alla Dashboard">
            <ArrowLeft size={14} /> Dashboard
          </button>
          <h1 className="font-editorial text-3xl text-ink-900 font-normal tracking-tight">
            Tutti i Progetti
          </h1>
        </header>

        <section className="px-16 max-w-5xl mx-auto w-full pb-32">
          <table className="w-full" aria-label="Tutti i progetti">
            <thead>
              <tr className="border-b border-canvas-border text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
                <th scope="col" className="text-left pb-3 pr-4">Nome</th>
                <th scope="col" className="text-left pb-3 pr-4 w-24">Moduli</th>
                <th scope="col" className="text-left pb-3 pr-4 w-24">Durata</th>
                <th scope="col" className="text-right pb-3 w-32">Modificato</th>
                <th scope="col" className="w-10 pb-3"><span className="sr-only">Azioni</span></th>
              </tr>
            </thead>
            <tbody>
              {projects.map((project) => (
                <tr
                  key={project.id}
                  onClick={() => handleOpenProject(project.id)}
                  className="group border-b border-canvas-border hover:bg-canvas-base spring-transition cursor-pointer"
                >
                  <td className="py-4 pr-4">
                    <span className="text-[14px] font-medium text-ink-900 group-hover:text-ink-600 spring-transition">
                      {project.title}
                    </span>
                  </td>
                  <td className="py-4 pr-4 text-[13px] text-ink-400">{project.material_count}</td>
                  <td className="py-4 pr-4 text-[13px] text-ink-400">{project.document_count} doc</td>
                  <td className="py-4 text-[13px] text-ink-400 text-right">{new Date(project.updated_at).toLocaleDateString('it-IT')}</td>
                  <td className="py-4 text-right">
                    <ArrowRight size={14} className="text-ink-400 opacity-0 group-hover:opacity-100 spring-transition inline-block" />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>
      </div>
    );
  }

  /* ── Full Documents Table ── */
  if (view === 'documents') {
    return (
      <div className="w-full flex flex-col items-center">
        <header className="px-16 pt-16 pb-8 max-w-5xl mx-auto w-full flex items-start justify-between">
          <div>
            <button onClick={() => setView('home')} className="flex items-center gap-2 text-[13px] text-ink-400 hover:text-ink-900 spring-transition mb-6" aria-label="Torna alla Dashboard">
              <ArrowLeft size={14} /> Dashboard
            </button>
            <h1 className="font-editorial text-3xl text-ink-900 font-normal tracking-tight">
              Libreria Documenti
            </h1>
          </div>
          <button
            onClick={() => fileInputRef.current?.click()}
            className="flex items-center gap-2 bg-ink-900 text-white px-4 py-2 rounded-full text-[13px] font-medium hover:opacity-80 spring-transition shadow-sm mt-10"
          >
            <Plus className="w-4 h-4" /> Carica documento
          </button>
        </header>

        <section className="px-16 max-w-5xl mx-auto w-full pb-32">
          <table className="w-full" aria-label="Libreria documenti">
            <thead>
              <tr className="border-b border-canvas-border text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
                <th scope="col" className="text-left pb-3 pr-4">Nome</th>
                <th scope="col" className="text-left pb-3 pr-4 w-28">Tipo</th>
                <th scope="col" className="text-left pb-3 pr-4 w-40">Data</th>
                <th scope="col" className="text-right pb-3 w-28">Dimensione</th>
                <th scope="col" className="w-10 pb-3"><span className="sr-only">Azioni</span></th>
              </tr>
            </thead>
            <tbody>
              {documents.map((file) => (
                <tr
                  key={file.id}
                  className="group border-b border-canvas-border hover:bg-canvas-base spring-transition cursor-pointer"
                >
                  <td className="py-4 pr-4">
                    <div className="flex items-center gap-3">
                      <div className="text-ink-400 group-hover:text-ink-900 transition-colors">
                        <FileIcon type={file.type} />
                      </div>
                      <span className="text-[14px] font-medium text-ink-900 group-hover:text-ink-600 spring-transition truncate">
                        {file.name}
                      </span>
                    </div>
                  </td>
                  <td className="py-4 pr-4 text-[13px] text-ink-400 uppercase">{file.type}</td>
                  <td className="py-4 pr-4 text-[13px] text-ink-400">{file.date}</td>
                  <td className="py-4 text-[13px] text-ink-400 text-right">{file.meta}</td>
                  <td className="py-4 text-right">
                    <button className="text-ink-400 opacity-0 group-hover:opacity-100 hover:text-ink-900 transition-all p-1" aria-label="Altre azioni">
                      <MoreHorizontal className="w-4 h-4" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </section>

        <input type="file" ref={fileInputRef} className="hidden" multiple aria-hidden="true" />
      </div>
    );
  }

  /* ── Home View (default) ── */

  const stagger = (delayMs: number): React.CSSProperties => ({
    animation: 'fadeUp 0.7s cubic-bezier(0.16, 1, 0.3, 1) both',
    animationDelay: `${delayMs}ms`,
  });

  return (
    <div className="w-full flex flex-col items-center relative min-h-full">

      {/* Floating search button */}
      <button
        onClick={() => setSearchOpen(true)}
        className="fixed top-5 right-8 z-30 flex items-center gap-2.5 bg-canvas-panel/80 backdrop-blur-sm
                   border border-canvas-border rounded-full px-4 py-2 shadow-craft
                   hover:shadow-interaction hover:border-ink-200 spring-transition group"
        aria-label="Cerca (Cmd+K)"
        style={stagger(100)}
      >
        <Search size={14} className="text-ink-400 group-hover:text-ink-900 spring-transition" />
        <span className="text-[13px] font-medium text-ink-400 group-hover:text-ink-900 spring-transition">Cerca...</span>
        <kbd className="text-[10px] font-medium text-ink-400 bg-canvas-base border border-canvas-border rounded px-1.5 py-0.5 font-sans">
          {navigator.platform?.includes('Mac') ? '⌘' : 'Ctrl'}K
        </kbd>
      </button>

      {/* Ambient top light — soft glow that lets dots show through */}
      <div
        className="absolute inset-x-0 top-0 h-64 pointer-events-none"
        aria-hidden="true"
        style={{ background: 'radial-gradient(ellipse 60% 50% at 50% 0%, rgba(255,255,255,0.35), transparent)' }}
      />

      {/* ── Greeting ── */}
      <header className="px-16 pt-24 pb-6 max-w-5xl mx-auto w-full relative" style={stagger(0)}>
        <div className="w-8 h-px bg-ink-400/30 mb-5" />
        <h1 className="font-editorial text-4xl text-ink-900 font-normal tracking-tight mb-3">
          Buongiorno, {userName}.
        </h1>
        <p className="font-editorial italic text-[17px] text-ink-600/80">
          Il tuo hub della conoscenza è pronto. Cosa creiamo oggi?
        </p>
      </header>

      {/* ── Hero Composer ── */}
      <section className="px-16 max-w-5xl mx-auto w-full mb-10 relative" style={stagger(80)}>
        <div className="bg-canvas-panel rounded-2xl p-3 hero-composer border border-canvas-border/80 flex flex-col relative">
          {/* Textarea */}
          <textarea
            rows={2}
            value={textareaValue}
            onChange={(e) => setTextareaValue(e.target.value)}
            placeholder="Scegli un formato o descrivi cosa vuoi creare..."
            className="w-full resize-none outline-none font-sans text-[15px] text-ink-900 placeholder-ink-400 bg-transparent px-5 pt-5 pb-2 leading-relaxed"
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleStart();
              }
            }}
          />

          {/* Format Chips */}
          <div className="flex flex-wrap gap-2 px-5 pb-4 mt-2">
            {FORMAT_CHIPS.map((chip) => (
              <FormatChip
                key={chip.id}
                icon={chip.icon}
                label={chip.label}
                selected={selectedFormat === chip.id}
                onClick={() => setSelectedFormat(selectedFormat === chip.id ? null : chip.id)}
              />
            ))}
          </div>

          {/* Actions Bar */}
          <div className="flex items-center justify-between border-t border-canvas-border pt-2.5 mt-1 px-3 pb-1.5 relative">
            {/* Attach from Library */}
            <div className="relative">
              <button
                onClick={() => setShowAttachPopover(!showAttachPopover)}
                aria-expanded={showAttachPopover}
                aria-label="Allega dalla Libreria"
                className="p-2 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition flex items-center gap-2 z-10"
              >
                <Paperclip className="w-4 h-4" />
                <span className="text-[12px] font-medium">
                  Allega dalla Libreria
                  {attachedDocs.size > 0 && (
                    <span className="ml-1.5 text-ink-900">({attachedDocs.size})</span>
                  )}
                </span>
              </button>

              {/* Attach Popover */}
              {showAttachPopover && (
                <>
                  <div className="fixed inset-0 z-40" onClick={() => setShowAttachPopover(false)} />
                  <div
                    className="absolute bottom-full left-0 mb-2 w-80 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated p-4 z-50"
                    style={{ animation: 'scaleIn 0.2s cubic-bezier(0.16, 1, 0.3, 1)' }}
                  >
                    <input
                      type="text"
                      placeholder="Cerca documento..."
                      value={docSearchQuery}
                      onChange={(e) => setDocSearchQuery(e.target.value)}
                      autoFocus
                      className="w-full text-[13px] font-medium text-ink-900 placeholder-ink-400 bg-canvas-base border border-canvas-border rounded-lg px-3 py-2 mb-2 outline-none focus:border-ink-400 spring-transition"
                    />
                    <div className="flex flex-col gap-1 max-h-48 overflow-y-auto">
                      {filteredDocs.length === 0 ? (
                        <p className="text-[12px] text-ink-400 p-2 text-center">
                          {readyDocs.length === 0 ? 'Nessun documento nella libreria' : 'Nessun risultato'}
                        </p>
                      ) : (
                        filteredDocs.map((doc) => (
                          <label
                            key={doc.id}
                            className="flex items-center gap-3 p-2 hover:bg-canvas-base rounded-lg cursor-pointer group/item"
                          >
                            <input
                              type="checkbox"
                              checked={attachedDocs.has(doc.id)}
                              onChange={() => toggleDoc(doc.id)}
                              className="accent-ink-900 w-4 h-4 rounded border-ink-200"
                            />
                            <span className={`text-[13px] font-medium flex-1 truncate ${attachedDocs.has(doc.id) ? 'text-ink-900' : 'text-ink-600 group-hover/item:text-ink-900'}`}>
                              {doc.name}
                            </span>
                          </label>
                        ))
                      )}
                    </div>
                  </div>
                </>
              )}
            </div>

            {/* Submit Button */}
            <button
              onClick={() => void handleStart()}
              disabled={isCreating}
              aria-label="Crea materiale"
              className="w-9 h-9 flex items-center justify-center rounded-xl bg-ink-900 text-canvas-base hover:opacity-90 spring-transition shadow-sm z-10 disabled:opacity-50"
            >
              {isCreating ? (
                <div className="w-4 h-4 border-2 border-canvas-base border-t-transparent rounded-full animate-spin" />
              ) : (
                <ArrowUp className="w-4 h-4" />
              )}
            </button>
          </div>
        </div>
      </section>

      {/* ── Ornamental separator ── */}
      <div className="flex items-center justify-center gap-3 mb-8 relative" style={stagger(140)}>
        <div className="h-px w-16 bg-gradient-to-r from-transparent to-ink-200" />
        <div className="w-1 h-1 rounded-full bg-ink-400/40" />
        <div className="h-px w-16 bg-gradient-to-l from-transparent to-ink-200" />
      </div>

      {/* ── Projects Preview ── */}
      {projects.length > 0 && (
      <section className="px-16 max-w-5xl mx-auto w-full mb-14 relative" style={stagger(200)}>
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-[10px] font-bold uppercase tracking-[0.2em] text-ink-400">
            I tuoi Progetti
          </h2>
          <button
            onClick={() => navigate('/projects')}
            className="text-[12px] font-medium text-ink-600 hover:text-ink-900 spring-transition border-b border-transparent hover:border-ink-900 pb-0.5"
          >
            Vedi tutti ({projects.length})
          </button>
        </div>

        <div className="flex flex-col gap-2">
          {projects.slice(0, PREVIEW_PROJECTS).map((project) => (
            <div
              key={project.id}
              onClick={() => handleOpenProject(project.id)}
              className="group bg-canvas-panel border border-canvas-border rounded-2xl shadow-craft cursor-pointer
                         hover:shadow-elevated hover:border-ink-200 hover:-translate-y-px
                         spring-transition px-6 py-5 flex items-center gap-6"
            >
              <div className="flex-1 min-w-0">
                <h3 className="text-[15px] font-medium text-ink-900 truncate group-hover:text-ink-600 spring-transition">
                  {project.title}
                </h3>
                <div className="flex items-center gap-4 mt-1.5">
                  <span className="flex items-center gap-1.5 text-[12px] text-ink-400">
                    <Layers size={12} /> {project.material_count} materiali
                  </span>
                  <span className="flex items-center gap-1.5 text-[12px] text-ink-400">
                    <Clock size={12} /> {new Date(project.updated_at).toLocaleDateString('it-IT')}
                  </span>
                </div>
              </div>

              <ArrowRight size={16} className="text-ink-400 opacity-0 group-hover:opacity-100 spring-transition shrink-0" />
            </div>
          ))}
        </div>
      </section>
      )}

      {/* ── Documents Preview ── */}
      <section className="px-16 max-w-5xl mx-auto w-full pb-24 relative" style={stagger(280)}>
        <div className="flex items-center justify-between mb-5">
          <h2 className="text-[10px] font-bold uppercase tracking-[0.2em] text-ink-400">
            La tua Libreria Documenti
          </h2>
          <button
            onClick={() => navigate('/documents')}
            className="text-[12px] font-medium text-ink-600 hover:text-ink-900 spring-transition border-b border-transparent hover:border-ink-900 pb-0.5"
          >
            Gestisci ({documents.length} file)
          </button>
        </div>

        <div className="grid grid-cols-3 gap-5">
          {documents.slice(0, PREVIEW_DOCUMENTS).map((file) => (
            <div
              key={file.id}
              className="group bg-canvas-panel border border-canvas-border rounded-2xl shadow-craft p-5 flex flex-col relative h-40
                         hover:shadow-elevated hover:border-ink-200 hover:-translate-y-px
                         spring-transition cursor-pointer"
            >
              <div className="flex items-start justify-between mb-auto">
                <div className="p-2 bg-canvas-base border border-canvas-border rounded-lg shadow-sm text-ink-600 group-hover:text-ink-900 spring-transition">
                  <FileIcon type={file.type} />
                </div>
                <button className="text-ink-400 opacity-0 group-hover:opacity-100 hover:text-ink-900 transition-all p-1" aria-label="Altre azioni">
                  <MoreHorizontal className="w-4 h-4" />
                </button>
              </div>
              <div>
                <h3 className="font-sans font-medium text-[14px] text-ink-900 leading-tight mb-1 truncate pr-4">
                  {file.name}
                </h3>
                <div className="flex items-center gap-3 text-[11px] text-ink-400 font-medium">
                  <span>{file.date}</span>
                  <span>&bull;</span>
                  <span>{file.meta}</span>
                </div>
              </div>
            </div>
          ))}
        </div>
      </section>
    </div>
  );
}
