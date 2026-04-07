import type { HTMLAttributes, ReactNode } from 'react';

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  children: ReactNode;
  interactive?: boolean;
}

export function Card({ children, interactive = false, className = '', ...props }: CardProps) {
  return (
    <div
      className={`bg-canvas-panel border border-canvas-border rounded-2xl shadow-craft ${interactive ? 'cursor-pointer hover:border-ink-200 hover:shadow-elevated spring-transition' : ''} ${className}`}
      {...props}
    >
      {children}
    </div>
  );
}
