import { useState, useEffect, useCallback, useRef } from 'react';
import { apiClient } from '../api/client.ts';

/* -- Types -- */

export type SearchResultType = 'document' | 'material' | 'project';

export interface SearchResultItem {
  id: string;
  type: SearchResultType;
  title: string;
  subtitle: string;
  url: string;
}

interface UseSearchReturn {
  query: string;
  setQuery: (q: string) => void;
  results: SearchResultItem[];
  isLoading: boolean;
  recentSearches: string[];
  addRecentSearch: (q: string) => void;
  clearRecentSearches: () => void;
}

/* -- LocalStorage helpers -- */

const RECENT_KEY = 'vopa-recent-searches';
const MAX_RECENT = 5;

function loadRecent(): string[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveRecent(items: string[]) {
  localStorage.setItem(RECENT_KEY, JSON.stringify(items.slice(0, MAX_RECENT)));
}

/* -- API search -- */

async function apiSearch(q: string): Promise<SearchResultItem[]> {
  try {
    const { data } = await apiClient.get('/search', { params: { q } });
    // Backend returns grouped results; flatten into SearchResultItem[]
    const items: SearchResultItem[] = [];
    const results = data as Record<string, unknown>;

    if (Array.isArray(results)) {
      // Flat array response
      for (const r of results as Record<string, unknown>[]) {
        items.push({
          id: String(r.id ?? ''),
          type: (r.type ?? 'document') as SearchResultType,
          title: (r.title ?? r.name ?? '') as string,
          subtitle: (r.snippet ?? r.description ?? '') as string,
          url: r.type === 'material' ? '/materials' : r.type === 'project' ? '/' : '/documents',
        });
      }
    } else if (typeof results === 'object' && results !== null) {
      // Grouped response: { documents: [...], materials: [...], modules: [...] }
      for (const [type, list] of Object.entries(results)) {
        if (!Array.isArray(list)) continue;
        const resultType: SearchResultType = type === 'materials' || type === 'modules' ? 'material' : type === 'documents' ? 'document' : 'project';
        for (const r of list as Record<string, unknown>[]) {
          items.push({
            id: String(r.id ?? ''),
            type: resultType,
            title: (r.title ?? r.original_filename ?? r.name ?? '') as string,
            subtitle: (r.snippet ?? r.description ?? '') as string,
            url: resultType === 'material' ? '/materials' : resultType === 'project' ? '/' : '/documents',
          });
        }
      }
    }

    return items;
  } catch {
    return [];
  }
}

/* -- Hook -- */

export function useSearch(): UseSearchReturn {
  const [query, setQuery] = useState('');
  const [results, setResults] = useState<SearchResultItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [recentSearches, setRecentSearches] = useState<string[]>(loadRecent);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  // Debounced search
  useEffect(() => {
    if (!query.trim()) {
      // Clearing the query cancels the pending search and its results.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setResults([]);
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    clearTimeout(debounceRef.current);

    debounceRef.current = setTimeout(async () => {
      const data = await apiSearch(query);
      setResults(data);
      setIsLoading(false);
    }, 300);

    return () => clearTimeout(debounceRef.current);
  }, [query]);

  const addRecentSearch = useCallback((q: string) => {
    setRecentSearches((prev) => {
      const next = [q, ...prev.filter((s) => s !== q)].slice(0, MAX_RECENT);
      saveRecent(next);
      return next;
    });
  }, []);

  const clearRecentSearches = useCallback(() => {
    setRecentSearches([]);
    localStorage.removeItem(RECENT_KEY);
  }, []);

  return { query, setQuery, results, isLoading, recentSearches, addRecentSearch, clearRecentSearches };
}
