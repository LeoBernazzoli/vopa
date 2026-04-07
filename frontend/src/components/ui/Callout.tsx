import type { ReactNode } from 'react';

interface CalloutProps {
  children: ReactNode;
  className?: string;
}

export function Callout({ children, className = '' }: CalloutProps) {
  return (
    <div className={`border-l border-ink-900 pl-6 py-2 ${className}`}>
      <div className="font-editorial italic text-xl text-ink-900">
        {children}
      </div>
    </div>
  );
}
