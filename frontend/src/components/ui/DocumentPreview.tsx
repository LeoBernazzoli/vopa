import { X, Download, ExternalLink } from 'lucide-react';

interface DocumentPreviewProps {
  url: string;
  filename: string;
  mimeType: string;
  onClose: () => void;
}

export function DocumentPreview({ url, filename, mimeType, onClose }: DocumentPreviewProps) {
  const isPdf = mimeType === 'application/pdf';
  const isText = mimeType.startsWith('text/');

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center">
      {/* Backdrop */}
      <div
        className="absolute inset-0 bg-black/40 backdrop-blur-sm"
        onClick={onClose}
        style={{ animation: 'fadeIn 0.2s ease-out' }}
      />

      {/* Panel */}
      <div
        role="dialog"
        aria-modal="true"
        aria-label={filename}
        className="relative bg-canvas-panel rounded-2xl border border-canvas-border shadow-elevated flex flex-col mx-4"
        style={{
          animation: 'scaleIn 0.3s cubic-bezier(0.16, 1, 0.3, 1)',
          width: 'min(90vw, 1000px)',
          height: 'min(85vh, 800px)',
        }}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-3 border-b border-canvas-border shrink-0">
          <h2 className="text-[14px] font-medium text-ink-900 truncate mr-4">
            {filename}
          </h2>
          <div className="flex items-center gap-1.5">
            <a
              href={url}
              target="_blank"
              rel="noopener noreferrer"
              className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
              aria-label="Apri in nuova scheda"
            >
              <ExternalLink size={16} />
            </a>
            <a
              href={url}
              download={filename}
              className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
              aria-label="Scarica"
            >
              <Download size={16} />
            </a>
            <button
              onClick={onClose}
              className="p-1.5 rounded-lg text-ink-400 hover:text-ink-900 hover:bg-black/5 spring-transition"
              aria-label="Chiudi"
            >
              <X size={16} />
            </button>
          </div>
        </div>

        {/* Content */}
        <div className="flex-1 min-h-0">
          {isPdf ? (
            <iframe
              src={`${url}#toolbar=0&navpanes=0`}
              className="w-full h-full rounded-b-2xl"
              title={filename}
            />
          ) : isText ? (
            <iframe
              src={url}
              className="w-full h-full rounded-b-2xl bg-white"
              title={filename}
            />
          ) : (
            <div className="flex flex-col items-center justify-center h-full gap-4 text-ink-400">
              <p className="text-[14px]">
                Anteprima non disponibile per questo formato.
              </p>
              <a
                href={url}
                download={filename}
                className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-ink-900 text-white text-[13px] font-medium hover:bg-ink-600 spring-transition"
              >
                <Download size={14} /> Scarica file
              </a>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
