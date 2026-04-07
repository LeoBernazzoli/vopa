import type { ReactNode } from 'react';

interface FormatChipProps {
  icon?: ReactNode;
  label: string;
  selected?: boolean;
  onClick?: () => void;
  className?: string;
}

export function FormatChip({ icon, label, selected = false, onClick, className = '' }: FormatChipProps) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={selected}
      className={`px-4 py-1.5 rounded-full border text-[13px] font-medium font-sans flex items-center gap-2 whitespace-nowrap spring-transition ${
        selected
          ? 'bg-ink-900 text-white border-ink-900'
          : 'border-canvas-border text-ink-600 hover:bg-canvas-border hover:text-ink-900'
      } ${className}`}
    >
      {icon && <span className="shrink-0">{icon}</span>}
      {label}
    </button>
  );
}
