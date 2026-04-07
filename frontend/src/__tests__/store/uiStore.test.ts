import { describe, it, expect, beforeEach } from 'vitest';
import { useUIStore } from '../../store/uiStore';

describe('uiStore', () => {
  beforeEach(() => {
    useUIStore.setState({ searchOpen: false });
  });

  it('has searchOpen=false by default', () => {
    expect(useUIStore.getState().searchOpen).toBe(false);
  });

  it('setSearchOpen(true) opens search', () => {
    useUIStore.getState().setSearchOpen(true);
    expect(useUIStore.getState().searchOpen).toBe(true);
  });

  it('setSearchOpen(false) closes search', () => {
    useUIStore.getState().setSearchOpen(true);
    useUIStore.getState().setSearchOpen(false);
    expect(useUIStore.getState().searchOpen).toBe(false);
  });

  it('toggleSearch flips the value', () => {
    expect(useUIStore.getState().searchOpen).toBe(false);
    useUIStore.getState().toggleSearch();
    expect(useUIStore.getState().searchOpen).toBe(true);
    useUIStore.getState().toggleSearch();
    expect(useUIStore.getState().searchOpen).toBe(false);
  });
});
