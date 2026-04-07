import { useState, type ReactNode } from 'react';
import { Sparkles } from 'lucide-react';

interface SectionGroupProps {
  /** Section title (empty for preamble) */
  title: string;
  /** Whether this section is in AI focus mode */
  isFocused: boolean;
  /** Whether another section is focused (this one should dim) */
  isDimmed: boolean;
  /** Called when user clicks "Modifica con AI" */
  onAIEdit: () => void;
  /** Whether AI editing is in progress for this section */
  isAILoading: boolean;
  /** Whether to show the "Modifica con AI" hover button (default: true) */
  showAIEditButton?: boolean;
  children: ReactNode;
}

export function SectionGroup({
  title,
  isFocused,
  isDimmed,
  onAIEdit,
  isAILoading,
  showAIEditButton = true,
  children,
}: SectionGroupProps) {
  const [isHovered, setIsHovered] = useState(false);

  // Preamble sections (no title) don't show section-level controls
  if (!title) {
    return (
      <div className={`${isDimmed ? 'opacity-40 pointer-events-none' : ''} spring-transition`}>
        {children}
      </div>
    );
  }

  return (
    <div
      className={`relative pl-5 spring-transition ${isDimmed ? 'opacity-40 pointer-events-none' : ''}`}
      onMouseEnter={() => setIsHovered(true)}
      onMouseLeave={() => setIsHovered(false)}
    >
      {/* Left accent border */}
      <div
        className={`absolute left-0 top-0 bottom-0 w-[2px] rounded-full spring-transition ${
          isFocused
            ? 'bg-ink-900'
            : isHovered
              ? 'bg-ink-400/60'
              : 'bg-transparent'
        }`}
      />

      {/* Section toolbar — top right */}
      {showAIEditButton && (isHovered || isFocused) && !isAILoading && (
        <div
          className="absolute -top-2 right-0 z-10"
          style={{ animation: 'fadeIn 0.15s ease-out' }}
        >
          <button
            onClick={onAIEdit}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-[11px] font-medium rounded-full bg-canvas-panel border border-canvas-border shadow-craft text-ink-600 hover:text-ink-900 hover:shadow-interaction spring-transition font-sans"
          >
            <Sparkles size={12} /> Modifica con AI
          </button>
        </div>
      )}

      {/* Loading shimmer during AI regeneration */}
      {isAILoading && (
        <div className="absolute inset-0 bg-canvas-base/50 rounded-xl flex items-center justify-center z-10">
          <div className="flex items-center gap-2 text-[12px] font-medium text-ink-600">
            <span
              className="w-1.5 h-1.5 rounded-full bg-ink-900"
              style={{ animation: 'pulse 1.5s ease-in-out infinite' }}
            />
            Rigenerazione in corso...
          </div>
        </div>
      )}

      {children}
    </div>
  );
}
