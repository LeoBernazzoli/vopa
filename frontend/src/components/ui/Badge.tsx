import type { ReactNode } from 'react';

type BadgeVariant = 'default' | 'success' | 'warning' | 'error';

interface BadgeProps {
  children: ReactNode;
  variant?: BadgeVariant;
  className?: string;
}

const variantStyles: Record<BadgeVariant, string> = {
  default: 'bg-canvas-base border border-canvas-border text-ink-600',
  success: 'bg-white shadow-sm border border-canvas-border text-ink-900',
  warning: 'bg-canvas-base border border-fn-amber/30 text-fn-amber',
  error: 'bg-canvas-base border border-fn-red/30 text-fn-red',
};

export function Badge({ children, variant = 'default', className = '' }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-3 py-1 text-[12px] font-medium font-sans ${variantStyles[variant]} ${className}`}
    >
      {children}
    </span>
  );
}
