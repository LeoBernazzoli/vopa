import { useState, useEffect, useRef, useCallback, useMemo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Search, Clock, X, Loader2 } from 'lucide-react';
import { useSearch, type SearchResultItem, type SearchResultType } from '../../hooks/useSearch';
import { SearchResult } from './SearchResult';
import { SearchGroup } from './SearchGroup';

interface SearchDialogProps {
  open: boolean;
  onClose: () => void;
}

const TYPE_ORDER: SearchResultType[] = ['document', 'material', 'project'];
const TYPE_LABELS: Record<SearchResultType, string> = {
  document: 'Documenti',
  material: 'Materiali',
  project: 'Progetti',
};

export function SearchDialog({ open, onClose }: SearchDialogProps) {
  const navigate = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const [activeIndex, setActiveIndex] = useState(-1);

  const {
    query,
    setQuery,
    results,
    isLoading,
    recentSearches,
    addRecentSearch,
    clearRecentSearches,
  } = useSearch();

  // Group results by type
  const grouped = useMemo(() => {
    const map = new Map<SearchResultType, SearchResultItem[]>();
    for (const r of results) {
      const arr = map.get(r.type) ?? [];
      arr.push(r);
      map.set(r.type, arr);
    }
    return map;
  }, [results]);

  // Flat list of all visible results (for keyboard navigation)
  const flatResults = useMemo(() => {
    const flat: SearchResultItem[] = [];
    for (const type of TYPE_ORDER) {
      const items = grouped.get(type);
      if (items) flat.push(...items);
    }
    return flat;
  }, [grouped]);

  // Reset state when opening; save & restore focus
  useEffect(() => {
    if (open) {
      previousFocusRef.current = document.activeElement as HTMLElement;
      setQuery('');
      // Reset together with the focus handling above, which needs this effect.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setActiveIndex(-1);
      requestAnimationFrame(() => inputRef.current?.focus());
    } else if (previousFocusRef.current) {
      previousFocusRef.current.focus();
      previousFocusRef.current = null;
    }
  }, [open, setQuery]);

  // Reset active index when results change
  useEffect(() => {
    // An effect keeps this safe when `flatResults` is not referentially stable.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setActiveIndex(flatResults.length > 0 ? 0 : -1);
  }, [flatResults]);

  // Scroll active item into view
  useEffect(() => {
    if (activeIndex < 0) return;
    const el = document.getElementById(`search-result-${activeIndex}`);
    el?.scrollIntoView({ block: 'nearest' });
  }, [activeIndex]);

  // Navigate to result
  const selectResult = useCallback(
    (item: SearchResultItem) => {
      addRecentSearch(item.title);
      onClose();
      navigate(item.url);
    },
    [addRecentSearch, navigate, onClose],
  );

  // Select recent search
  const selectRecent = useCallback(
    (q: string) => {
      setQuery(q);
    },
    [setQuery],
  );

  // Keyboard navigation
  const handleKeyDown = useCallback(
    (e: React.KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        onClose();
        return;
      }

      if (e.key === 'ArrowDown') {
        e.preventDefault();
        setActiveIndex((prev) => Math.min(prev + 1, flatResults.length - 1));
        return;
      }

      if (e.key === 'ArrowUp') {
        e.preventDefault();
        setActiveIndex((prev) => Math.max(prev - 1, -1));
        return;
      }

      if (e.key === 'Enter') {
        e.preventDefault();
        setActiveIndex((prev) => {
          const item = flatResults[prev];
          if (item) selectResult(item);
          return prev;
        });
      }
    },
    [flatResults, onClose, selectResult],
  );

  if (!open) return null;

  const showRecent = !query.trim() && recentSearches.length > 0;
  const showNoResults = query.trim() && !isLoading && results.length === 0;
  const showResults = query.trim().length > 0 && results.length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center pt-[15vh]">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-ink-900/10 backdrop-blur-md"
        onClick={onClose}
        style={{ animation: 'fadeIn 0.2s ease-out' }}
      />

      {/* Panel */}
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Cerca"
        onKeyDown={handleKeyDown}
        className="relative bg-canvas-panel/95 backdrop-blur-xl rounded-2xl border border-canvas-border shadow-elevated w-full max-w-xl mx-4 overflow-hidden"
        style={{ animation: 'scaleIn 0.2s cubic-bezier(0.16, 1, 0.3, 1)' }}
      >
        {/* Search input */}
        <div className="flex items-center gap-3 px-5 border-b border-canvas-border">
          <Search size={18} className="text-ink-400 shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Cerca documenti, materiali, progetti..."
            className="flex-1 bg-transparent py-4 text-[15px] text-ink-900 placeholder-ink-400 outline-none font-sans"
            role="combobox"
            aria-expanded={showResults}
            aria-controls="search-listbox"
            aria-activedescendant={
              activeIndex >= 0 ? `search-result-${activeIndex}` : undefined
            }
            aria-autocomplete="list"
          />
          {isLoading && (
            <Loader2 size={16} className="text-ink-400 shrink-0 animate-spin" />
          )}
          {query && !isLoading && (
            <button
              onClick={() => setQuery('')}
              className="p-1 rounded-md text-ink-400 hover:text-ink-900 spring-transition"
              aria-label="Cancella ricerca"
            >
              <X size={16} />
            </button>
          )}
          <kbd className="text-[11px] font-medium text-ink-400 bg-canvas-base border border-canvas-border rounded px-1.5 py-0.5 font-sans shrink-0">
            Esc
          </kbd>
        </div>

        {/* Results area */}
        <div
          ref={listRef}
          id="search-listbox"
          role="listbox"
          aria-label="Risultati ricerca"
          className="max-h-[50vh] overflow-y-auto hide-scroll py-2"
        >
          {/* Recent searches */}
          {showRecent && (
            <div>
              <div className="flex items-center justify-between px-5 py-2">
                <span className="text-[11px] font-semibold uppercase tracking-wider text-ink-400">
                  Ricerche recenti
                </span>
                <button
                  onClick={clearRecentSearches}
                  className="text-[11px] text-ink-400 hover:text-ink-600 spring-transition"
                >
                  Cancella
                </button>
              </div>
              {recentSearches.map((q) => (
                <button
                  key={q}
                  onClick={() => selectRecent(q)}
                  className="flex items-center gap-3 w-full px-5 py-2.5 text-left hover:bg-canvas-base spring-transition rounded-lg mx-0"
                >
                  <Clock size={14} className="text-ink-300 shrink-0" />
                  <span className="text-[14px] text-ink-600 truncate">{q}</span>
                </button>
              ))}
            </div>
          )}

          {/* Empty state (no query, no recent) */}
          {!query.trim() && recentSearches.length === 0 && (
            <div className="py-12 text-center">
              <Search size={32} className="mx-auto text-ink-200 mb-3" />
              <p className="text-[14px] text-ink-400">
                Cerca documenti, materiali e progetti
              </p>
            </div>
          )}

          {/* No results */}
          {showNoResults && (
            <div className="py-12 text-center">
              <p className="text-[14px] text-ink-400">
                Nessun risultato per &ldquo;<span className="text-ink-600 font-medium">{query}</span>&rdquo;
              </p>
            </div>
          )}

          {/* Grouped results */}
          {showResults && (
            <>
              {TYPE_ORDER.map((type) => {
                const items = grouped.get(type);
                if (!items?.length) return null;
                return (
                  <SearchGroup key={type} label={TYPE_LABELS[type]} count={items.length}>
                    {items.map((item) => {
                      const flatIdx = flatResults.indexOf(item);
                      return (
                        <SearchResult
                          key={item.id}
                          item={item}
                          query={query}
                          isActive={flatIdx === activeIndex}
                          id={`search-result-${flatIdx}`}
                          onClick={() => selectResult(item)}
                        />
                      );
                    })}
                  </SearchGroup>
                );
              })}
            </>
          )}
        </div>

        {/* Footer */}
        {showResults && (
          <div className="flex items-center gap-4 px-5 py-2.5 border-t border-canvas-border text-[11px] text-ink-400">
            <span className="flex items-center gap-1">
              <kbd className="bg-canvas-base border border-canvas-border rounded px-1 py-0.5 font-mono">↑↓</kbd>
              naviga
            </span>
            <span className="flex items-center gap-1">
              <kbd className="bg-canvas-base border border-canvas-border rounded px-1 py-0.5 font-mono">↵</kbd>
              seleziona
            </span>
            <span className="flex items-center gap-1">
              <kbd className="bg-canvas-base border border-canvas-border rounded px-1 py-0.5 font-mono">esc</kbd>
              chiudi
            </span>
          </div>
        )}
      </div>
    </div>
  );
}
