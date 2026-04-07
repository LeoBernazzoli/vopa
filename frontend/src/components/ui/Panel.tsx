import type { HTMLAttributes, ReactNode } from 'react';

interface PanelProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  padded?: boolean;
}

export function Panel({ children, padded = true, className = '', ...props }: PanelProps) {
  return (
    <div
      className={`bg-canvas-panel rounded-3xl border border-canvas-border shadow-craft ${padded ? 'px-20 py-24' : ''} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
