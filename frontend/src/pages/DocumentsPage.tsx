import { useState, useCallback, useMemo, useEffect, useRef } from 'react';
import {
  FileText,
  FileType,
  FileCode,
  Eye,
  Trash2,
  ArrowUpDown,
  Filter,
} from 'lucide-react';
import { DragDropZone } from '../components/ui/DragDropZone';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { FormatChip } from '../components/ui/FormatChip';
import { ProgressBar } from '../components/ui/ProgressBar';
import { apiClient } from '../api/client.ts';
import { DocumentPreview } from '../components/ui/DocumentPreview';

/* -- Types -- */

type DocStatus = 'uploading' | 'uploaded' | 'processing' | 'ready' | 'error';
type FileType_ = 'pdf' | 'docx' | 'doc' | 'md' | 'html' | 'txt';
type SortKey = 'date' | 'name' | 'status';

interface DocDisplay {
  id: string;
  filename: string;
  originalFilename: string;
  mimeType: string;
  fileType: FileType_;
  sizeBytes: number;
  status: DocStatus;
  errorMessage?: string;
  entityCount: number;
  relationCount: number;
  detectedLanguage: string;
  pipelineVersion?: string;
  uploadedAt: string;
  uploadProgress?: number;
}

/* -- Helpers -- */

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1_048_576) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / 1_048_576).toFixed(1)} MB`;
}

function formatDate(dateStr: string): string {
  const d = new Date(dateStr);
  return d.toLocaleDateString('it-IT', { day: 'numeric', month: 'short', year: 'numeric' });
}

function mimeToFileType(mime: string, filename: string): FileType_ {
  if (mime === 'application/pdf') return 'pdf';
  if (mime.includes('wordprocessingml')) return 'docx';
  if (mime === 'application/msword') return 'doc';
  if (mime === 'text/markdown') return 'md';
  if (mime === 'text/html') return 'html';
  if (mime === 'text/plain') return 'txt';
  const ext = filename.split('.').pop()?.toLowerCase();
  if (ext && ext in FILE_TYPE_CONFIG) return ext as FileType_;
  return 'txt';
}

function apiDocToDisplay(doc: Record<string, unknown>): DocDisplay {
  const filename = (doc.original_filename ?? doc.filename ?? 'unknown') as string;
  const mime = (doc.mime_type ?? '') as string;
  return {
    id: String(doc.id),
    filename: (doc.filename ?? filename) as string,
    originalFilename: filename,
    mimeType: mime,
    fileType: mimeToFileType(mime, filename),
    sizeBytes: (doc.size_bytes ?? 0) as number,
    status: (doc.status ?? 'uploaded') as DocStatus,
    errorMessage: (doc.error_message ?? undefined) as string | undefined,
    entityCount: (doc.entity_count ?? 0) as number,
    relationCount: (doc.relation_count ?? 0) as number,
    detectedLanguage: (doc.detected_language ?? 'it') as string,
    pipelineVersion: (doc.pipeline_version ?? undefined) as string | undefined,
    uploadedAt: (doc.uploaded_at ?? new Date().toISOString()) as string,
  };
}

const FILE_TYPE_CONFIG: Record<FileType_, { icon: typeof FileText; color: string; label: string }> = {
  pdf: { icon: FileText, color: 'text-ink-600', label: 'PDF' },
  docx: { icon: FileType, color: 'text-ink-600', label: 'DOCX' },
  doc: { icon: FileType, color: 'text-ink-600', label: 'DOC' },
  md: { icon: FileCode, color: 'text-ink-600', label: 'MD' },
  html: { icon: FileCode, color: 'text-ink-400', label: 'HTML' },
  txt: { icon: FileText, color: 'text-ink-400', label: 'TXT' },
};

const STATUS_CONFIG: Record<DocStatus, { variant: 'default' | 'success' | 'warning' | 'error'; label: string; pulse?: boolean }> = {
  uploading: { variant: 'default', label: 'Caricamento' },
  uploaded: { variant: 'default', label: 'Caricato' },
  processing: { variant: 'warning', label: 'Elaborazione', pulse: true },
  ready: { variant: 'success', label: 'Pronto' },
  error: { variant: 'error', label: 'Errore' },
};

const LANG_LABELS: Record<string, string> = {
  it: 'IT',
  en: 'EN',
  es: 'ES',
  fr: 'FR',
  de: 'DE',
};

/* -- Document Card -- */

function DocumentCard({ doc, onPreview, onDelete }: { doc: DocDisplay; onPreview: (id: string) => void; onDelete: (id: string) => void }) {
  const typeConfig = FILE_TYPE_CONFIG[doc.fileType];
  const statusConfig = STATUS_CONFIG[doc.status] ?? STATUS_CONFIG.uploaded;
  const Icon = typeConfig.icon;

  return (
    <Card interactive className="p-5 flex flex-col h-48 group relative">
      {/* Top: icon + actions */}
      <div className="flex items-start justify-between mb-auto">
        <div className={`p-2.5 bg-canvas-base border border-canvas-border rounded-lg shadow-sm ${typeConfig.color}`}>
          <Icon size={18} />
        </div>
        <div className="flex items-center gap-1 opacity-0 group-hover:opacity-100 spring-transition">
          <button
            onClick={(e) => { e.stopPropagation(); onPreview(doc.id); }}
            className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-canvas-base spring-transition"
            aria-label="Anteprima"
          >
            <Eye size={14} />
          </button>
          <button
            onClick={(e) => { e.stopPropagation(); onDelete(doc.id); }}
            className="p-1.5 rounded-lg text-ink-400 hover:text-fn-red hover:bg-red-50 spring-transition"
            aria-label="Elimina"
          >
            <Trash2 size={14} />
          </button>
        </div>
      </div>

      {/* Upload progress */}
      {doc.status === 'uploading' && doc.uploadProgress != null && (
        <ProgressBar value={doc.uploadProgress} className="mb-2" />
      )}

      {/* Bottom: metadata */}
      <div>
        <h3 className="font-sans font-medium text-[13px] text-ink-900 leading-tight mb-2 truncate pr-4">
          {doc.originalFilename}
        </h3>
        <div className="flex items-center gap-2 flex-wrap">
          <Badge variant={statusConfig.variant} className={statusConfig.pulse ? 'animate-pulse' : ''}>
            {statusConfig.label}
          </Badge>
          {doc.pipelineVersion && (
            <span className="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium bg-canvas-base border border-canvas-border text-ink-600">
              v{doc.pipelineVersion}
            </span>
          )}
          {doc.detectedLanguage && (
            <span className="inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-medium bg-canvas-base border border-canvas-border text-ink-600">
              {LANG_LABELS[doc.detectedLanguage] ?? doc.detectedLanguage.toUpperCase()}
            </span>
          )}
        </div>
        <div className="flex items-center gap-3 text-[11px] text-ink-400 font-medium mt-3">
          <span>{formatDate(doc.uploadedAt)}</span>
          <span className="opacity-50">&bull;</span>
          <span>{formatBytes(doc.sizeBytes)}</span>
          {doc.status === 'ready' && (
            <>
              <span className="opacity-50">&bull;</span>
              <span>{doc.entityCount} entit&agrave;</span>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

/* -- Sort Button -- */

function SortButton({ currentSort, sortKey, label, onSort }: { currentSort: SortKey; sortKey: SortKey; label: string; onSort: (key: SortKey) => void }) {
  return (
    <button
      onClick={() => onSort(sortKey)}
      className={`text-[12px] font-medium spring-transition ${currentSort === sortKey ? 'text-ink-900' : 'text-ink-400 hover:text-ink-600'
        }`}
    >
      {label}
    </button>
  );
}

/* -- Main Page -- */

export function DocumentsPage() {
  const [documents, setDocuments] = useState<DocDisplay[]>([]);
  const [loading, setLoading] = useState(true);
  const [sortBy, setSortBy] = useState<SortKey>('date');
  const [filterStatus, setFilterStatus] = useState<DocStatus | null>(null);
  const [filterType, setFilterType] = useState<FileType_ | null>(null);
  const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

  // Load documents from API
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const { data } = await apiClient.get('/documents');
        if (!cancelled) {
          const docs = (data as Record<string, unknown>[]).map(apiDocToDisplay);
          setDocuments(docs);
        }
      } catch (err) {
        console.error('Failed to load documents:', err);
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);

  // Poll for processing documents
  useEffect(() => {
    const hasProcessing = documents.some((d) => d.status === 'processing' || d.status === 'uploaded');
    if (!hasProcessing) {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
      return;
    }
    if (pollRef.current) return; // already polling
    pollRef.current = setInterval(async () => {
      try {
        const { data } = await apiClient.get('/documents');
        const docs = (data as Record<string, unknown>[]).map(apiDocToDisplay);
        setDocuments((prev) => {
          // Merge: keep local uploading entries, update everything else
          const uploading = prev.filter((d) => d.status === 'uploading');
          const uploadingIds = new Set(uploading.map((d) => d.id));
          const remote = docs.filter((d) => !uploadingIds.has(d.id));
          return [...uploading, ...remote];
        });
      } catch {
        // ignore poll errors
      }
    }, 5000);
    return () => {
      if (pollRef.current) { clearInterval(pollRef.current); pollRef.current = null; }
    };
  }, [documents]);

  const handleFiles = useCallback(async (files: File[]) => {
    for (const file of files) {
      const tempId = `upload-${Date.now()}-${Math.random()}`;
      const ext = file.name.split('.').pop()?.toLowerCase() as FileType_;
      const tempDoc: DocDisplay = {
        id: tempId,
        filename: file.name,
        originalFilename: file.name,
        mimeType: file.type,
        fileType: ext in FILE_TYPE_CONFIG ? ext : 'txt',
        sizeBytes: file.size,
        status: 'uploading',
        entityCount: 0,
        relationCount: 0,
        detectedLanguage: 'it',
        pipelineVersion: '15.3',
        uploadedAt: new Date().toISOString(),
        uploadProgress: 0,
      };

      setDocuments((prev) => [tempDoc, ...prev]);

      try {
        const formData = new FormData();
        formData.append('file', file);
        const { data } = await apiClient.post('/documents', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          params: { pipeline_version: '15.3' },
          onUploadProgress: (evt) => {
            if (evt.total) {
              const pct = Math.round((evt.loaded * 100) / evt.total);
              setDocuments((prev) =>
                prev.map((d) => d.id === tempId ? { ...d, uploadProgress: pct } : d),
              );
            }
          },
        });
        // Replace temp entry with real one
        const realId = String((data as Record<string, unknown>).document_id);
        setDocuments((prev) =>
          prev.map((d) =>
            d.id === tempId
              ? {
                  ...d,
                  id: realId,
                  status: 'uploaded' as const,
                  uploadProgress: undefined,
                  pipelineVersion:
                    String((data as Record<string, unknown>).pipeline_version ?? '15.3'),
                }
              : d,
          ),
        );
      } catch (err) {
        console.error('Upload failed:', err);
        setDocuments((prev) =>
          prev.map((d) =>
            d.id === tempId
              ? { ...d, status: 'error' as const, errorMessage: 'Caricamento fallito' }
              : d,
          ),
        );
      }
    }
  }, []);

  const [previewDoc, setPreviewDoc] = useState<{ url: string; filename: string; mimeType: string } | null>(null);

  const handlePreview = useCallback(async (id: string) => {
    try {
      const { data } = await apiClient.get(`/documents/${id}/download`);
      setPreviewDoc({
        url: (data as Record<string, string>).url,
        filename: (data as Record<string, string>).filename,
        mimeType: (data as Record<string, string>).mime_type,
      });
    } catch (err) {
      console.error('Preview failed:', err);
    }
  }, []);

  const handleDelete = useCallback(async (id: string) => {
    // Optimistic removal
    setDocuments((prev) => prev.filter((d) => d.id !== id));
    try {
      await apiClient.delete(`/documents/${id}`);
    } catch (err) {
      console.error('Delete failed:', err);
      // Reload list on failure
      const { data } = await apiClient.get('/documents');
      setDocuments((data as Record<string, unknown>[]).map(apiDocToDisplay));
    }
  }, []);

  const clearFilters = useCallback(() => {
    setFilterStatus(null);
    setFilterType(null);
  }, []);

  const hasFilters = filterStatus !== null || filterType !== null;

  const sortedAndFiltered = useMemo(() => {
    let result = [...documents];

    if (filterStatus) result = result.filter((d) => d.status === filterStatus);
    if (filterType) result = result.filter((d) => d.fileType === filterType);

    result.sort((a, b) => {
      switch (sortBy) {
        case 'date':
          return b.uploadedAt.localeCompare(a.uploadedAt);
        case 'name':
          return a.originalFilename.localeCompare(b.originalFilename);
        case 'status': {
          const order: Record<DocStatus, number> = { uploading: 0, uploaded: 1, processing: 2, error: 3, ready: 4 };
          return order[a.status] - order[b.status];
        }
      }
    });

    return result;
  }, [documents, sortBy, filterStatus, filterType]);

  if (loading) {
    return (
      <div className="w-full flex flex-col items-center pt-32">
        <div className="animate-spin h-8 w-8 border-2 border-ink-900 border-t-transparent rounded-full" />
        <p className="text-ink-400 text-[13px] mt-4">Caricamento documenti...</p>
      </div>
    );
  }

  return (
    <div className="w-full flex flex-col items-center" style={{ animation: 'fadeUp 0.5s ease-out' }}>
      {/* Header */}
      <header className="px-16 pt-16 pb-8 max-w-5xl mx-auto w-full">
        <h1 className="font-editorial text-3xl text-ink-900 font-normal tracking-tight mb-1">
          Libreria Documenti
        </h1>
        <p className="text-ink-400 text-[14px]">
          {documents.length} documenti &middot; {documents.filter((d) => d.status === 'ready').length} pronti
        </p>
      </header>

      {/* Drag & Drop Zone */}
      <section className="px-16 max-w-5xl mx-auto w-full mb-10">
        <DragDropZone
          onFiles={handleFiles}
          accept=".pdf,.docx,.doc,.md,.html,.htm,.txt"
          label="Trascina qui i tuoi file"
          sublabel="PDF, DOCX, DOC, MD, HTML, TXT — oppure clicca per sfogliare"
        />
      </section>

      {/* Toolbar: Sort + Filters */}
      <section className="px-16 max-w-5xl mx-auto w-full mb-6 space-y-4">
        {/* Row 1: Sort + Status filters */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5 text-[12px] font-medium text-ink-400">
              <ArrowUpDown size={14} /> Ordina per
            </span>
            <SortButton currentSort={sortBy} sortKey="date" label="Data" onSort={setSortBy} />
            <SortButton currentSort={sortBy} sortKey="name" label="Nome" onSort={setSortBy} />
            <SortButton currentSort={sortBy} sortKey="status" label="Stato" onSort={setSortBy} />
          </div>

          <div className="flex items-center gap-2.5">
            <span className="flex items-center gap-1.5 text-[12px] font-medium text-ink-400 mr-2">
              <Filter size={14} /> Stato
            </span>
            {(['ready', 'processing', 'uploaded', 'error'] as DocStatus[]).map((status) => (
              <FormatChip
                key={status}
                label={STATUS_CONFIG[status].label}
                selected={filterStatus === status}
                onClick={() => setFilterStatus(filterStatus === status ? null : status)}
              />
            ))}
          </div>
        </div>

        {/* Row 2: Type filters */}
        <div className="flex items-center gap-2.5">
          <span className="flex items-center gap-1.5 text-[12px] font-medium text-ink-400 mr-2">
            <Filter size={14} /> Formato
          </span>
          {(['pdf', 'docx', 'md', 'html', 'txt'] as FileType_[]).map((type) => (
            <FormatChip
              key={type}
              label={FILE_TYPE_CONFIG[type].label}
              selected={filterType === type}
              onClick={() => setFilterType(filterType === type ? null : type)}
            />
          ))}
        </div>
      </section>

      {/* Screen reader results announcement */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {hasFilters ? `${sortedAndFiltered.length} documenti trovati` : ''}
      </div>

      {/* Document Grid */}
      <section className="px-16 max-w-5xl mx-auto w-full pb-32">
        {sortedAndFiltered.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-center">
            <div className="w-24 h-24 rounded-full bg-canvas-base/50 flex flex-col items-center justify-center mb-8 relative">
              <FileText size={32} strokeWidth={1} className="text-ink-900 opacity-20" />
            </div>

            {documents.length === 0 ? (
              <>
                <h3 className="font-editorial text-3xl text-ink-900 mb-3 font-light tracking-tight">Il tuo archivio nascerà qui</h3>
                <p className="text-[15px] text-ink-600 max-w-[320px] leading-relaxed font-editorial italic">
                  Trascina un file qui sopra per costruire la tua base di conoscenza.
                </p>
              </>
            ) : (
              <>
                <h3 className="font-editorial text-3xl text-ink-900 mb-3 font-light tracking-tight">Nessun documento trovato</h3>
                <p className="text-[15px] text-ink-600 max-w-[320px] leading-relaxed font-editorial italic">
                  I filtri correnti non hanno prodotto risultati.
                </p>
                <Button variant="ghost" size="sm" onClick={clearFilters} className="mt-6">
                  Rimuovi filtri
                </Button>
              </>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-5">
            {sortedAndFiltered.map((doc) => (
              <DocumentCard
                key={doc.id}
                doc={doc}
                onPreview={handlePreview}
                onDelete={handleDelete}
              />
            ))}
          </div>
        )}
      </section>

      {/* Document Preview Modal */}
      {previewDoc && (
        <DocumentPreview
          url={previewDoc.url}
          filename={previewDoc.filename}
          mimeType={previewDoc.mimeType}
          onClose={() => setPreviewDoc(null)}
        />
      )}
    </div>
  );
}
