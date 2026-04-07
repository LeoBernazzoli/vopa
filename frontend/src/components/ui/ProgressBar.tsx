interface ProgressBarProps {
  value: number;
  max?: number;
  label?: string;
  className?: string;
}

export function ProgressBar({ value, max = 100, label, className = '' }: ProgressBarProps) {
  const percent = Math.min(100, Math.max(0, (value / max) * 100));

  return (
    <div className={`flex flex-col gap-1.5 ${className}`}>
      {label && (
        <div className="flex items-center justify-between">
          <span className="text-[12px] font-medium text-ink-600">{label}</span>
          <span className="text-[12px] text-ink-400">{Math.round(percent)}%</span>
        </div>
      )}
      <div className="h-1.5 bg-canvas-border rounded-full overflow-hidden">
        <div
          className="h-full bg-ink-900 rounded-full spring-transition"
          style={{ width: `${percent}%` }}
        />
      </div>
    </div>
  );
}
