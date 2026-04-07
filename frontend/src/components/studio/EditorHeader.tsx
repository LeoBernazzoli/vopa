import { useCallback, useState, useRef } from 'react';
import {
  ArrowLeft,
  Download,
  Loader2,
  ChevronDown,
} from 'lucide-react';
import { getApiBaseUrl } from '../../api/base.ts';
import { apiClient } from '../../api/client.ts';

const API_BASE_URL = getApiBaseUrl();

const EXPORT_FORMATS = [
  { value: 'pdf', label: 'PDF' },
  { value: 'scorm2004', label: 'SCORM 2004' },
  { value: 'scorm12', label: 'SCORM 1.2' },
  { value: 'html5', label: 'HTML5' },
  { value: 'docx', label: 'DOCX' },
  { value: 'pptx', label: 'PPTX' },
];

const FORMAT_LABELS: Record<string, string> = {
  course: 'CORSO',
  podcast: 'PODCAST',
  flashcard: 'FLASHCARD',
  flashcards: 'FLASHCARD',
  quiz: 'QUIZ',
  slides: 'SLIDE',
  map: 'MAPPA',
};

interface ModuleTab {
  id: string;
  title: string;
  bloom_level?: string | null;
  duration_minutes?: number | null;
}

interface EditorHeaderProps {
  projectTitle: string;
  materialFormat: string;
  modules: ModuleTab[];
  activeModuleId: string | null;
  onModuleSelect: (id: string) => void;
  onBack: () => void;
  materialId: string | null;
  centerOffset?: number;
  onTitleChange?: (newTitle: string) => void;
}

export function EditorHeader({
  projectTitle,
  materialFormat,
  modules,
  activeModuleId,
  onModuleSelect,
  onBack,
  materialId,
  centerOffset = 0,
  onTitleChange,
}: EditorHeaderProps) {
  const [exportFormat, setExportFormat] = useState('pdf');
  const [isExporting, setIsExporting] = useState(false);
  const [exportResult, setExportResult] = useState<{ export_id: string; download_url?: string } | null>(null);
  const [chapterOpen, setChapterOpen] = useState(false);
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleDraft, setTitleDraft] = useState(projectTitle);
  const titleInputRef = useRef<HTMLInputElement>(null);

  const handleExport = useCallback(async () => {
    if (!materialId || isExporting) return;
    setIsExporting(true);
    setExportResult(null);

    try {
      const res = await apiClient.post(`/materials/${materialId}/export`, { format: exportFormat });
      setExportResult(res.data);

      if (res.data.export_id) {
        const checkExport = setInterval(async () => {
          try {
            const statusRes = await apiClient.get(`/materials/exports/${res.data.export_id}`);
            if (statusRes.data.status === 'ready') {
              clearInterval(checkExport);
              setExportResult({ ...res.data, download_url: `/api/v1/materials/exports/${res.data.export_id}/download` });
            } else if (statusRes.data.status === 'error') {
              clearInterval(checkExport);
            }
          } catch { /* keep polling */ }
        }, 2000);
        setTimeout(() => clearInterval(checkExport), 5 * 60 * 1000);
      }
    } catch (err) {
      console.error('Export error:', err);
    } finally {
      setIsExporting(false);
    }
  }, [materialId, exportFormat, isExporting]);

  const formatLabel = FORMAT_LABELS[materialFormat] || materialFormat?.toUpperCase() || '';

  const activeIdx = modules.findIndex(m => m.id === activeModuleId);
  const activeModule = activeIdx >= 0 ? modules[activeIdx] : null;

  return (
    <div className="h-16 flex items-center px-8 bg-canvas-panel/80 backdrop-blur-md z-20 shrink-0">
      {/* Left: Back + Title + Format badge */}
      <div className="flex items-center gap-4 shrink-0">
        <button
          onClick={onBack}
          className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-canvas-base spring-transition"
        >
          <ArrowLeft size={18} strokeWidth={1.5} />
        </button>
        <div className="flex items-center gap-3">
          {editingTitle ? (
            <input
              ref={titleInputRef}
              value={titleDraft}
              onChange={(e) => setTitleDraft(e.target.value)}
              onBlur={() => {
                setEditingTitle(false);
                const trimmed = titleDraft.trim();
                if (trimmed && trimmed !== projectTitle) {
                  onTitleChange?.(trimmed);
                } else {
                  setTitleDraft(projectTitle);
                }
              }}
              onKeyDown={(e) => {
                if (e.key === 'Enter') (e.target as HTMLInputElement).blur();
                if (e.key === 'Escape') { setTitleDraft(projectTitle); setEditingTitle(false); }
              }}
              className="text-[15px] font-medium text-ink-900 max-w-[200px] font-editorial bg-transparent border-b border-ink-300 outline-none px-0 py-0"
              autoFocus
            />
          ) : (
            <button
              onClick={() => { setTitleDraft(projectTitle); setEditingTitle(true); setTimeout(() => titleInputRef.current?.select(), 0); }}
              className="text-[15px] font-medium text-ink-900 truncate max-w-[200px] font-editorial hover:text-ink-600 spring-transition cursor-text"
            >
              {projectTitle}
            </button>
          )}
          {formatLabel && (
            <span className="text-[10px] uppercase tracking-[0.2em] font-semibold text-ink-400 bg-canvas-base px-2.5 py-0.5 rounded-full border border-canvas-border/60">
              {formatLabel}
            </span>
          )}
        </div>
      </div>

      {/* Center: Chapter selector + metadata — offset to align with editor zone */}
      <div className="flex-1 flex items-center justify-center gap-3" style={{ paddingLeft: centerOffset }}>
        {/* Chapter dropdown */}
        <div className="relative">
          <button
            onClick={() => setChapterOpen(!chapterOpen)}
            className={`flex items-center gap-2.5 px-4 py-2 rounded-xl text-[13px] font-medium spring-transition border ${
              chapterOpen
                ? 'bg-ink-900 text-white border-ink-900 shadow-sm'
                : 'bg-canvas-base border-canvas-border text-ink-900 hover:border-ink-400'
            }`}
          >
            <span className="text-[11px] font-mono opacity-60">{activeIdx >= 0 ? activeIdx + 1 : 0}/{modules.length}</span>
            <span className="max-w-[200px] truncate">{activeModule?.title || 'Seleziona'}</span>
            <ChevronDown size={14} className={`spring-transition ${chapterOpen ? 'rotate-180' : ''}`} />
          </button>
          {chapterOpen && (
            <div
              className="absolute left-1/2 -translate-x-1/2 top-full mt-2 bg-canvas-panel border border-canvas-border rounded-2xl shadow-elevated py-2 w-80 z-50"
              style={{ animation: 'fadeUp 0.12s ease-out' }}
            >
              {modules.map((mod, idx) => (
                <button
                  key={mod.id}
                  onClick={() => { onModuleSelect(mod.id); setChapterOpen(false); }}
                  className={`w-full text-left px-5 py-3 text-[13px] spring-transition flex items-center gap-3 ${
                    activeModuleId === mod.id
                      ? 'text-ink-900 bg-canvas-base'
                      : 'text-ink-600 hover:text-ink-900 hover:bg-canvas-base/60'
                  }`}
                >
                  <span className={`text-[11px] w-5 shrink-0 font-mono ${activeModuleId === mod.id ? 'text-ink-900 font-semibold' : 'text-ink-400'}`}>
                    {idx + 1}.
                  </span>
                  <span className={`truncate ${activeModuleId === mod.id ? 'font-medium' : ''}`}>{mod.title}</span>
                </button>
              ))}
            </div>
          )}
        </div>

      </div>

      {/* Right: Export controls */}
      <div className="flex items-center gap-2.5 shrink-0">
        {exportResult?.download_url && (
          <a
            href={`${API_BASE_URL}${exportResult.download_url}`}
            target="_blank"
            rel="noopener noreferrer"
            className="flex items-center gap-1.5 px-3.5 py-1.5 rounded-xl text-[12px] font-medium bg-ink-900 text-white hover:opacity-90 spring-transition"
          >
            <Download size={13} /> Scarica
          </a>
        )}
        <select
          value={exportFormat}
          onChange={(e) => setExportFormat(e.target.value)}
          className="text-[12px] border border-canvas-border/60 rounded-xl px-3 py-1.5 bg-canvas-base/50 text-ink-600 font-medium outline-none spring-transition hover:border-ink-400"
        >
          {EXPORT_FORMATS.map(f => (
            <option key={f.value} value={f.value}>{f.label}</option>
          ))}
        </select>
        <button
          onClick={handleExport}
          disabled={isExporting}
          className="flex items-center gap-1.5 px-4 py-1.5 rounded-xl text-[12px] font-medium bg-ink-900 text-white hover:opacity-90 spring-transition disabled:opacity-40"
        >
          {isExporting ? <Loader2 size={13} className="animate-spin" /> : <Download size={13} />}
          {isExporting ? 'Export...' : 'Esporta'}
        </button>
      </div>
    </div>
  );
}
