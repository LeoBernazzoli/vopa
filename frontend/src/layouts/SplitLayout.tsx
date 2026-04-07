import { useState, useRef, useCallback, useEffect, type ReactNode } from 'react';

interface SplitLayoutProps {
  left: ReactNode;
  right: ReactNode;
  defaultLeftWidth?: number;
  minLeftWidth?: number;
  maxLeftWidth?: number;
  className?: string;
}

export function SplitLayout({
  left,
  right,
  defaultLeftWidth = 400,
  minLeftWidth = 320,
  maxLeftWidth = 560,
  className = '',
}: SplitLayoutProps) {
  const [leftWidth, setLeftWidth] = useState(defaultLeftWidth);
  const isDragging = useRef(false);
  const containerRef = useRef<HTMLDivElement>(null);

  const handleMouseDown = useCallback(() => {
    isDragging.current = true;
    document.body.style.cursor = 'col-resize';
    document.body.style.userSelect = 'none';
  }, []);

  const handleMouseMove = useCallback(
    (e: MouseEvent) => {
      if (!isDragging.current || !containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      const newWidth = e.clientX - rect.left;
      setLeftWidth(Math.min(maxLeftWidth, Math.max(minLeftWidth, newWidth)));
    },
    [minLeftWidth, maxLeftWidth],
  );

  const handleMouseUp = useCallback(() => {
    isDragging.current = false;
    document.body.style.cursor = '';
    document.body.style.userSelect = '';
  }, []);

  useEffect(() => {
    document.addEventListener('mousemove', handleMouseMove);
    document.addEventListener('mouseup', handleMouseUp);
    return () => {
      document.removeEventListener('mousemove', handleMouseMove);
      document.removeEventListener('mouseup', handleMouseUp);
    };
  }, [handleMouseMove, handleMouseUp]);

  return (
    <div
      ref={containerRef}
      className={`flex-1 flex h-full px-4 pb-4 gap-0 overflow-hidden relative ${className}`}
    >
      {/* Left Panel */}
      <div
        className="h-full flex flex-col shrink-0 relative z-10 pr-2"
        style={{ width: leftWidth }}
      >
        {left}
      </div>

      {/* Resize Handle */}
      <div
        onMouseDown={handleMouseDown}
        className="w-1 cursor-col-resize shrink-0 group flex items-center justify-center relative z-20"
      >
        <div className="w-px h-16 bg-canvas-border group-hover:bg-ink-400 rounded-full spring-transition" />
      </div>

      {/* Right Panel */}
      <div className="flex-1 min-w-0 h-full flex flex-col relative z-0 pl-2">
        {right}
      </div>
    </div>
  );
}
