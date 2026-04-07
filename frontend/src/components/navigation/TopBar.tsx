import { useEffect, useCallback, type ReactNode } from 'react';
import { Search } from 'lucide-react';

interface TopBarProps {
  onSearchOpen?: () => void;
  trailing?: ReactNode;
  className?: string;
}

export function TopBar({ onSearchOpen, trailing, className = '' }: TopBarProps) {
  const handleKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        onSearchOpen?.();
      }
    },
    [onSearchOpen],
  );

  useEffect(() => {
    document.addEventListener('keydown', handleKeyDown);
    return () => document.removeEventListener('keydown', handleKeyDown);
  }, [handleKeyDown]);

  return (
    <header
      className={`h-14 flex items-center justify-end px-6 shrink-0 ${className}`}
    >
      {/* Trailing content */}
      {trailing && <div className="flex items-center gap-3 mr-4">{trailing}</div>}

      {/* Search trigger — right aligned */}
      <button
        onClick={onSearchOpen}
        className="flex items-center gap-2 text-ink-400 hover:text-ink-900 spring-transition group"
        aria-label="Cerca (Cmd+K)"
      >
        <Search size={16} />
        <span className="text-[13px] font-medium">Cerca...</span>
        <kbd className="ml-2 text-[11px] font-medium text-ink-400 bg-canvas-base border border-canvas-border rounded px-1.5 py-0.5 font-sans hidden sm:inline-block">
          {navigator.platform?.includes('Mac') ? '⌘' : 'Ctrl'}K
        </kbd>
      </button>
    </header>
  );
}
