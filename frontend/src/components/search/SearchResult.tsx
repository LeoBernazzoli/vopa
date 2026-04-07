import { FileText, BookOpen, FolderKanban } from 'lucide-react';
import { Badge } from '../ui/Badge';
import type { SearchResultItem, SearchResultType } from '../../hooks/useSearch';

interface SearchResultProps {
  item: SearchResultItem;
  isActive: boolean;
  query: string;
  id: string;
  onClick: () => void;
}

const TYPE_CONFIG: Record<SearchResultType, { icon: typeof FileText; label: string }> = {
  document: { icon: FileText, label: 'Documento' },
  material: { icon: BookOpen, label: 'Materiale' },
  project: { icon: FolderKanban, label: 'Progetto' },
};

function highlightMatch(text: string, query: string) {
  if (!query.trim()) return text;
  const idx = text.toLowerCase().indexOf(query.toLowerCase());
  if (idx === -1) return text;
  return (
    <>
      {text.slice(0, idx)}
      <mark className="bg-fn-amber/20 text-ink-900 rounded-sm px-0.5">{text.slice(idx, idx + query.length)}</mark>
      {text.slice(idx + query.length)}
    </>
  );
}

export function SearchResult({ item, isActive, query, id, onClick }: SearchResultProps) {
  const config = TYPE_CONFIG[item.type];
  const Icon = config.icon;

  return (
    <div
      id={id}
      role="option"
      aria-selected={isActive}
      onClick={onClick}
      className={`flex items-center gap-3 px-4 py-3 cursor-pointer spring-transition rounded-xl ${isActive ? 'bg-ink-900/5 shadow-sm border border-canvas-border' : 'hover:bg-canvas-base border border-transparent'
        }`}
    >
      <div className={`shrink-0 p-2 rounded-lg ${isActive ? 'bg-white shadow-craft' : 'bg-canvas-base'}`}>
        <Icon size={16} className={isActive ? 'text-ink-900' : 'text-ink-400'} />
      </div>
      <div className="flex-1 min-w-0">
        <p className={`text-[14px] font-medium truncate ${isActive ? 'text-ink-900' : 'text-ink-900'}`}>
          {highlightMatch(item.title, query)}
        </p>
        <p className={`text-[12px] truncate mt-0.5 ${isActive ? 'text-ink-600' : 'text-ink-400'}`}>
          {item.subtitle}
        </p>
      </div>
      <Badge className={isActive ? 'bg-white shadow-sm border-canvas-border text-ink-600' : ''}>
        {config.label}
      </Badge>
    </div>
  );
}
