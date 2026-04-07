import { Check, X } from 'lucide-react';

interface BlockApprovalOverlayProps {
  onApprove: () => void;
  onReject: () => void;
}

export function BlockApprovalOverlay({ onApprove, onReject }: BlockApprovalOverlayProps) {
  return (
    <div
      className="absolute -top-3 right-2 z-20 flex items-center gap-1"
      style={{ animation: 'fadeUp 0.2s ease-out' }}
    >
      <button
        onClick={onApprove}
        className="w-7 h-7 rounded-full flex items-center justify-center bg-green-600 text-white hover:bg-green-700 spring-transition shadow-sm"
        title="Approva"
      >
        <Check size={14} strokeWidth={2.5} />
      </button>
      <button
        onClick={onReject}
        className="w-7 h-7 rounded-full flex items-center justify-center bg-red-500 text-white hover:bg-red-600 spring-transition shadow-sm"
        title="Rifiuta"
      >
        <X size={14} strokeWidth={2.5} />
      </button>
    </div>
  );
}
