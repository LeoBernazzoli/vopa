import { renderHook, act, waitFor } from '@testing-library/react';
import { describe, it, expect, beforeEach, vi } from 'vitest';

// We need to un-mock react-router-dom here since useSearch doesn't use it
// But we need the hook module to NOT be mocked
vi.unmock('../../hooks/useSearch');

// Dynamic import to get the real module
const { useSearch } = await import('../../hooks/useSearch');

describe('useSearch', () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it('returns empty query and results initially', () => {
    const { result } = renderHook(() => useSearch());
    expect(result.current.query).toBe('');
    expect(result.current.results).toEqual([]);
    expect(result.current.isLoading).toBe(false);
  });

  it('sets query via setQuery', () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.setQuery('test');
    });
    expect(result.current.query).toBe('test');
  });

  it('returns results after debounce when query is set', async () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.setQuery('sicurezza');
    });
    // Wait for debounce + mock search
    await waitFor(() => {
      expect(result.current.results.length).toBeGreaterThan(0);
    }, { timeout: 1000 });
  });

  it('returns empty results for empty query', async () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.setQuery('sicurezza');
    });
    await waitFor(() => {
      expect(result.current.results.length).toBeGreaterThan(0);
    }, { timeout: 1000 });
    act(() => {
      result.current.setQuery('');
    });
    await waitFor(() => {
      expect(result.current.results).toEqual([]);
    });
  });

  it('adds recent searches', () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.addRecentSearch('test query');
    });
    expect(result.current.recentSearches).toContain('test query');
  });

  it('clears recent searches', () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.addRecentSearch('query1');
      result.current.addRecentSearch('query2');
    });
    act(() => {
      result.current.clearRecentSearches();
    });
    expect(result.current.recentSearches).toEqual([]);
  });

  it('limits recent searches to 5', () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      for (let i = 0; i < 7; i++) {
        result.current.addRecentSearch(`query-${i}`);
      }
    });
    expect(result.current.recentSearches.length).toBeLessThanOrEqual(5);
  });

  it('deduplicates recent searches', () => {
    const { result } = renderHook(() => useSearch());
    act(() => {
      result.current.addRecentSearch('same');
      result.current.addRecentSearch('same');
    });
    const count = result.current.recentSearches.filter((s) => s === 'same').length;
    expect(count).toBe(1);
  });
});
