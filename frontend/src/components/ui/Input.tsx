import { forwardRef, type InputHTMLAttributes, type TextareaHTMLAttributes, type ReactNode } from 'react';

const baseInputClass =
  'w-full bg-canvas-base border border-ink-200 rounded-lg px-4 py-2.5 text-[14px] text-ink-900 placeholder-ink-400 outline-none focus:border-ink-900 transition-colors font-sans';

/* ── Input ── */

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label?: string;
  error?: string;
  icon?: ReactNode;
}

export const Input = forwardRef<HTMLInputElement, InputProps>(
  ({ label, error, icon, className = '', ...props }, ref) => {
    return (
      <div className="flex flex-col gap-1.5">
        {label && (
          <label className="text-[12px] font-medium text-ink-600">
            {label}
          </label>
        )}
        <div className="relative">
          {icon && (
            <span className="absolute left-3 top-1/2 -translate-y-1/2 text-ink-400">
              {icon}
            </span>
          )}
          <input
            ref={ref}
            className={`${baseInputClass} ${icon ? 'pl-10' : ''} ${error ? 'border-fn-red' : ''} ${className}`}
            {...props}
          />
        </div>
        {error && <p className="text-[12px] text-ink-900 italic mt-1">{error}</p>}
      </div>
    );
  },
);

Input.displayName = 'Input';

/* ── Textarea ── */

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  label?: string;
  error?: string;
}

export const Textarea = forwardRef<HTMLTextAreaElement, TextareaProps>(
  ({ label, error, className = '', ...props }, ref) => {
    return (
      <div className="flex flex-col gap-1.5">
        {label && (
          <label className="text-[12px] font-medium text-ink-600">
            {label}
          </label>
        )}
        <textarea
          ref={ref}
          className={`${baseInputClass} resize-none ${error ? 'border-fn-red' : ''} ${className}`}
          {...props}
        />
        {error && <p className="text-[12px] text-ink-900 italic mt-1">{error}</p>}
      </div>
    );
  },
);

Textarea.displayName = 'Textarea';
