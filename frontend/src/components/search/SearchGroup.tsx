import { useState, type ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';

interface SearchGroupProps {
  label: string;
  count: number;
  children: ReactNode;
}

export function SearchGroup({ label, count, children }: SearchGroupProps) {
  const [collapsed, setCollapsed] = useState(false);

  return (
    <div>
      <button
        type="button"
        onClick={() => setCollapsed((c) => !c)}
        className="flex items-center gap-2 w-full px-4 py-2 text-[11px] font-semibold uppercase tracking-wider text-ink-400 hover:text-ink-600 spring-transition"
        aria-expanded={!collapsed}
      >
        <span>{label}</span>
        <span className="text-ink-300">{count}</span>
        <ChevronDown
          size={14}
          className={`ml-auto spring-transition ${collapsed ? '-rotate-90' : ''}`}
        />
      </button>
      {!collapsed && children}
    </div>
  );
}
