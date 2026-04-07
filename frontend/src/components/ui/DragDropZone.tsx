import { useState, useRef, useCallback, type DragEvent, type ChangeEvent, type KeyboardEvent } from 'react';
import { Upload } from 'lucide-react';

interface DragDropZoneProps {
  onFiles: (files: File[]) => void;
  accept?: string;
  multiple?: boolean;
  label?: string;
  sublabel?: string;
  className?: string;
}

export function DragDropZone({
  onFiles,
  accept = '.pdf,.docx,.doc,.md,.html,.htm,.txt',
  multiple = true,
  label = 'Trascina qui i tuoi file',
  sublabel = 'oppure clicca per sfogliare',
  className = '',
}: DragDropZoneProps) {
  const [isDragOver, setIsDragOver] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const handleDragOver = useCallback((e: DragEvent) => {
    e.preventDefault();
    setIsDragOver(true);
  }, []);

  const handleDragLeave = useCallback((e: DragEvent) => {
    e.preventDefault();
    setIsDragOver(false);
  }, []);

  const handleDrop = useCallback(
    (e: DragEvent) => {
      e.preventDefault();
      setIsDragOver(false);
      const files = Array.from(e.dataTransfer.files);
      if (files.length > 0) onFiles(files);
    },
    [onFiles],
  );

  const handleChange = useCallback(
    (e: ChangeEvent<HTMLInputElement>) => {
      const files = Array.from(e.target.files ?? []);
      if (files.length > 0) onFiles(files);
      e.target.value = '';
    },
    [onFiles],
  );

  const handleKeyDown = useCallback((e: KeyboardEvent) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      inputRef.current?.click();
    }
  }, []);

  return (
    <div
      role="button"
      tabIndex={0}
      aria-label={label}
      onClick={() => inputRef.current?.click()}
      onKeyDown={handleKeyDown}
      onDragOver={handleDragOver}
      onDragLeave={handleDragLeave}
      onDrop={handleDrop}
      className={`group border-[1.5px] border-dashed rounded-2xl p-10 cursor-pointer flex flex-col items-center justify-center text-center spring-transition ${isDragOver
          ? 'border-ink-600 bg-black/[0.02]'
          : 'border-canvas-border hover:border-ink-300 hover:bg-black/[0.01]'
        } ${className}`}
    >
      <div
        className={`w-12 h-12 rounded-full bg-canvas-panel border border-canvas-border shadow-craft flex items-center justify-center text-ink-600 mb-4 spring-transition ${isDragOver ? 'scale-110 shadow-elevated' : 'group-hover:scale-105 group-hover:shadow-elevated'
          }`}
      >
        <Upload size={20} />
      </div>
      <span className="font-medium text-[14px] text-ink-900 mb-1">{label}</span>
      <span className="text-[12px] text-ink-400">{sublabel}</span>

      <input
        ref={inputRef}
        type="file"
        accept={accept}
        multiple={multiple}
        onChange={handleChange}
        className="hidden"
      />
    </div>
  );
}
