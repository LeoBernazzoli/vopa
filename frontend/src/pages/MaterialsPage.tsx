import { useState, useCallback, useMemo, useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  LayoutTemplate,
  HelpCircle,
  Presentation,
  Copy,
  GitBranch,
  ClipboardCheck,
  ArrowUpDown,
  Filter,
  ArrowRight,
} from 'lucide-react';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { FormatChip } from '../components/ui/FormatChip';
import { apiClient } from '../api/client.ts';

/* -- Types -- */

type MaterialStatus =
  | 'pending'
  | 'kg_check'
  | 'structuring'
  | 'awaiting_approval'
  | 'generating'
  | 'ready'
  | 'error';
type SortKey = 'date' | 'title' | 'type';

interface MaterialDisplay {
  id: string;
  title: string;
  type: string;
  status: MaterialStatus;
  projectName: string;
  projectId: string;
  moduleCount: number;
  createdAt: string;
}

/* -- Config -- */

const TYPE_CONFIG: Record<string, { icon: typeof LayoutTemplate; label: string }> = {
  corso: { icon: LayoutTemplate, label: 'Corso' },
  course: { icon: LayoutTemplate, label: 'Corso' },
  quiz: { icon: HelpCircle, label: 'Quiz' },
  slide: { icon: Presentation, label: 'Slide' },
  slides: { icon: Presentation, label: 'Slide' },
  flashcard: { icon: Copy, label: 'Flashcard' },
  flashcards: { icon: Copy, label: 'Flashcard' },
  mappa: { icon: GitBranch, label: 'Mappa' },
  concept_map: { icon: GitBranch, label: 'Mappa' },
  checklist: { icon: ClipboardCheck, label: 'Checklist' },
  podcast: { icon: LayoutTemplate, label: 'Podcast' },
};

const STATUS_CONFIG: Record<MaterialStatus, { variant: 'default' | 'success' | 'warning' | 'error'; label: string; pulse?: boolean }> = {
  pending: { variant: 'default', label: 'In attesa' },
  kg_check: { variant: 'warning', label: 'Analisi fonti', pulse: true },
  structuring: { variant: 'warning', label: 'Strutturazione', pulse: true },
  awaiting_approval: { variant: 'warning', label: 'Da approvare' },
  generating: { variant: 'warning', label: 'Generazione', pulse: true },
  ready: { variant: 'success', label: 'Pronto' },
  error: { variant: 'error', label: 'Errore' },
};

/* -- Helpers -- */


function normalizeType(t: string): string {
  const map: Record<string, string> = {
    course: 'corso',
    slides: 'slide',
    flashcards: 'flashcard',
    concept_map: 'mappa',
  };
  return map[t] ?? t;
}

function getErrorMessage(error: unknown): string {
  if (typeof error === 'object' && error !== null && 'response' in error) {
    const response = (error as {
      response?: {
        status?: number;
        data?: unknown;
      };
    }).response;

    if (response?.status === 401) return 'Sessione scaduta o token mancante.';
    if (response?.status === 403) return 'Accesso non autorizzato ai materiali.';
    if (typeof response?.data === 'string' && response.data.trim()) return response.data;
    if (
      typeof response?.data === 'object'
      && response.data !== null
      && 'detail' in response.data
      && typeof (response.data as { detail?: unknown }).detail === 'string'
    ) {
      return (response.data as { detail: string }).detail;
    }
  }

  if (error instanceof Error && error.message.trim()) return error.message;
  return 'Errore sconosciuto';
}

/* -- Material Card -- */

function MaterialCard({ material, onClick }: { material: MaterialDisplay; onClick: () => void }) {
  const displayType = normalizeType(material.type);
  const typeConfig = TYPE_CONFIG[material.type] ?? TYPE_CONFIG[displayType] ?? { icon: LayoutTemplate, label: material.type };
  const statusConfig = STATUS_CONFIG[material.status] ?? STATUS_CONFIG.pending;
  const Icon = typeConfig.icon;
  const isReady = material.status === 'ready';

  return (
    <Card
      interactive
      className="p-5 flex flex-col h-52 group relative"
      onClick={onClick}
    >
      {/* Top: icon + status (hide badge when ready) */}
      <div className="flex items-start justify-between mb-auto">
        <div className="p-2.5 bg-canvas-base border border-canvas-border rounded-lg shadow-sm text-ink-600 group-hover:text-ink-900 spring-transition">
          <Icon size={18} />
        </div>
        {!isReady && (
          <Badge variant={statusConfig.variant} className={statusConfig.pulse ? 'animate-pulse' : ''}>
            {statusConfig.label}
          </Badge>
        )}
      </div>

      {/* Content */}
      <div>
        <span className="text-[11px] font-medium text-ink-400 uppercase tracking-wider">
          {typeConfig.label}
        </span>
        <h3 className="font-sans font-medium text-[14px] text-ink-900 leading-snug mt-1 line-clamp-2 group-hover:text-ink-600 spring-transition">
          {material.title || 'Materiale senza titolo'}
        </h3>
      </div>

      {/* Hover arrow */}
      <ArrowRight
        size={16}
        className="absolute top-5 right-5 text-ink-400 opacity-0 group-hover:opacity-100 spring-transition"
      />
    </Card>
  );
}

/* -- Sort Button -- */

function SortButton({ currentSort, sortKey, label, onSort }: { currentSort: SortKey; sortKey: SortKey; label: string; onSort: (key: SortKey) => void }) {
  return (
    <button
      onClick={() => onSort(sortKey)}
      className={`text-[12px] font-medium spring-transition ${
        currentSort === sortKey ? 'text-ink-900' : 'text-ink-400 hover:text-ink-600'
      }`}
    >
      {label}
    </button>
  );
}

/* -- Main Page -- */

export function MaterialsPage() {
  const navigate = useNavigate();
  const [materials, setMaterials] = useState<MaterialDisplay[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [partialWarning, setPartialWarning] = useState<string | null>(null);
  const [sortBy, setSortBy] = useState<SortKey>('date');
  const [filterType, setFilterType] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<MaterialStatus | null>(null);

  // Load all projects, then all materials for each
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        setLoadError(null);
        setPartialWarning(null);
        const { data: projects } = await apiClient.get('/projects');
        const projectList = projects as Record<string, unknown>[];
        const settled = await Promise.allSettled(
          projectList.map(async (proj) => {
            const projectId = String(proj.id);
            const projectName = (proj.title ?? 'Progetto') as string;
            const { data: mats } = await apiClient.get(`/projects/${projectId}/materials`);
            return {
              projectName,
              materials: (mats as Record<string, unknown>[]).map((mat) => ({
                id: String(mat.id),
                title: (mat.title ?? '') as string,
                type: (mat.material_type ?? 'course') as string,
                status: (mat.status ?? 'pending') as MaterialStatus,
                projectName,
                projectId,
                moduleCount: (mat.module_count ?? 0) as number,
                createdAt: (mat.created_at ?? new Date().toISOString()) as string,
              })),
            };
          }),
        );

        const allMaterials: MaterialDisplay[] = [];
        const failedProjects: string[] = [];

        for (let index = 0; index < settled.length; index += 1) {
          const result = settled[index];
          const projectName = String(projectList[index]?.title ?? 'Progetto');
          if (result.status === 'fulfilled') {
            allMaterials.push(...result.value.materials);
          } else {
            console.error(`Failed to load materials for project "${projectName}":`, result.reason);
            failedProjects.push(projectName);
          }
        }

        if (!cancelled) {
          setMaterials(allMaterials);
          if (failedProjects.length === projectList.length && projectList.length > 0) {
            setLoadError('Il caricamento dei materiali e fallito per tutti i progetti disponibili.');
          } else if (failedProjects.length > 0) {
            setPartialWarning(`Alcuni progetti non sono stati caricati: ${failedProjects.join(', ')}.`);
          }
        }
      } catch (err) {
        console.error('Failed to load materials:', err);
        if (!cancelled) {
          setLoadError(getErrorMessage(err));
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => { cancelled = true; };
  }, []);


  // Unique material types for filter chips
  const uniqueTypes = useMemo(() => {
    const types = [...new Set(materials.map((m) => m.type))];
    return types.sort();
  }, [materials]);

  const handleClick = useCallback(
    (material: MaterialDisplay) => {
      navigate(`/project/${material.projectId}`);
    },
    [navigate],
  );

  const clearFilters = useCallback(() => {
    setFilterType(null);
    setFilterStatus(null);
  }, []);

  const hasFilters = filterType !== null || filterStatus !== null;

  const sortedAndFiltered = useMemo(() => {
    let result = [...materials];

    if (filterType) result = result.filter((m) => m.type === filterType || normalizeType(m.type) === filterType);
    if (filterStatus) result = result.filter((m) => m.status === filterStatus);

    result.sort((a, b) => {
      switch (sortBy) {
        case 'date':
          return b.createdAt.localeCompare(a.createdAt);
        case 'title':
          return a.title.localeCompare(b.title);
        case 'type':
          return a.type.localeCompare(b.type);
      }
    });

    return result;
  }, [materials, sortBy, filterType, filterStatus]);

  if (loading) {
    return (
      <div className="w-full flex flex-col items-center pt-32">
        <div className="animate-spin h-8 w-8 border-2 border-ink-900 border-t-transparent rounded-full" />
        <p className="text-ink-400 text-[13px] mt-4">Caricamento materiali...</p>
      </div>
    );
  }

  return (
    <div className="w-full flex flex-col items-center" style={{ animation: 'fadeUp 0.5s ease-out' }}>
      {/* Header */}
      <header className="px-16 pt-16 pb-8 max-w-5xl mx-auto w-full">
        <h1 className="font-editorial text-3xl text-ink-900 font-normal tracking-tight mb-1">
          Materiali
        </h1>
        <p className="text-ink-400 text-[14px]">
          {materials.length} materiali &middot; {materials.filter((m) => m.status === 'ready').length} pronti
        </p>
        {partialWarning && (
          <p className="text-fn-amber text-[13px] mt-3">
            {partialWarning}
          </p>
        )}
      </header>

      {/* Toolbar */}
      <section className="px-16 max-w-5xl mx-auto w-full mb-6">
        {/* Type Chips */}
        {uniqueTypes.length > 0 && (
          <div className="flex items-center gap-2 mb-4">
            <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400 mr-1">
              <Filter size={12} /> Tipo
            </span>
            {uniqueTypes.map((type) => {
              const config = TYPE_CONFIG[type] ?? { icon: LayoutTemplate, label: type };
              const Icon = config.icon;
              return (
                <FormatChip
                  key={type}
                  icon={<Icon size={13} />}
                  label={config.label}
                  selected={filterType === type}
                  onClick={() => setFilterType(filterType === type ? null : type)}
                />
              );
            })}
          </div>
        )}

        {/* Sort + Status + Project filters */}
        <div className="flex items-center justify-between">
          {/* Sort */}
          <div className="flex items-center gap-4">
            <span className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-[0.15em] text-ink-400">
              <ArrowUpDown size={12} /> Ordina
            </span>
            <SortButton currentSort={sortBy} sortKey="date" label="Data" onSort={setSortBy} />
            <SortButton currentSort={sortBy} sortKey="title" label="Titolo" onSort={setSortBy} />
            <SortButton currentSort={sortBy} sortKey="type" label="Tipo" onSort={setSortBy} />
          </div>

          {/* Status + Project */}
          <div className="flex items-center gap-2.5">
            {/* Status filters */}
            {(Object.keys(STATUS_CONFIG) as MaterialStatus[]).map((status) => (
              <FormatChip
                key={status}
                label={STATUS_CONFIG[status].label}
                selected={filterStatus === status}
                onClick={() => setFilterStatus(filterStatus === status ? null : status)}
              />
            ))}

          </div>
        </div>
      </section>

      {/* Screen reader results announcement */}
      <div className="sr-only" aria-live="polite" aria-atomic="true">
        {hasFilters ? `${sortedAndFiltered.length} materiali trovati` : ''}
      </div>

      {/* Materials Grid */}
      <section className="px-16 max-w-5xl mx-auto w-full pb-32">
        {loadError && materials.length === 0 ? (
          <div className="text-center py-20">
            <p className="text-fn-red text-[14px] font-medium">
              Impossibile caricare i materiali.
            </p>
            <p className="text-ink-400 text-[14px] mt-2">
              {loadError}
            </p>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => window.location.reload()}
              className="mt-3"
            >
              Riprova
            </Button>
          </div>
        ) : sortedAndFiltered.length === 0 ? (
          <div className="text-center py-20">
            <p className="text-ink-400 text-[14px]">
              {materials.length === 0
                ? 'Nessun materiale generato. Crea un progetto e avvia una generazione dalla Dashboard.'
                : 'Nessun materiale trovato con i filtri selezionati.'}
            </p>
            {hasFilters && (
              <Button variant="ghost" size="sm" onClick={clearFilters} className="mt-3">
                Rimuovi filtri
              </Button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-3 gap-5">
            {sortedAndFiltered.map((material) => (
              <MaterialCard
                key={material.id}
                material={material}
                onClick={() => handleClick(material)}
              />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
