import { useState, useRef, useEffect } from 'react';
import { GripVertical, ArrowUp, ArrowDown, Copy, Trash2 } from 'lucide-react';

export type BlockAction = 'delete' | 'duplicate' | 'move-up' | 'move-down';

interface BlockHoverHandleProps {
  blockId: string;
  onAction: (blockId: string, action: BlockAction) => void;
}

export function BlockHoverHandle({ blockId, onAction }: BlockHoverHandleProps) {
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  // Close menu on outside click
  useEffect(() => {
    if (!menuOpen) return;
    const handleClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener('mousedown', handleClick);
    return () => document.removeEventListener('mousedown', handleClick);
  }, [menuOpen]);

  const handleAction = (action: BlockAction) => {
    onAction(blockId, action);
    setMenuOpen(false);
  };

  return (
    <div
      ref={menuRef}
      className="absolute -left-10 top-0.5 opacity-0 group-hover:opacity-100 spring-transition z-10"
    >
      <button
        onClick={() => setMenuOpen(!menuOpen)}
        className="w-6 h-6 flex items-center justify-center text-ink-300 hover:text-ink-600 hover:bg-canvas-base rounded cursor-grab spring-transition"
      >
        <GripVertical size={14} />
      </button>

      {menuOpen && (
        <div
          className="absolute left-0 top-8 bg-canvas-panel border border-canvas-border rounded-xl shadow-elevated py-1 w-40 z-50"
          style={{ animation: 'fadeUp 0.1s ease-out' }}
        >
          <MenuItem icon={<ArrowUp size={13} />} onClick={() => handleAction('move-up')}>
            Sposta su
          </MenuItem>
          <MenuItem icon={<ArrowDown size={13} />} onClick={() => handleAction('move-down')}>
            Sposta giù
          </MenuItem>
          <MenuItem icon={<Copy size={13} />} onClick={() => handleAction('duplicate')}>
            Duplica
          </MenuItem>
          <div className="h-px bg-canvas-border my-1" />
          <MenuItem icon={<Trash2 size={13} />} onClick={() => handleAction('delete')} danger>
            Elimina
          </MenuItem>
        </div>
      )}
    </div>
  );
}

function MenuItem({
  icon,
  onClick,
  danger = false,
  children,
}: {
  icon: React.ReactNode;
  onClick: () => void;
  danger?: boolean;
  children: React.ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className={`w-full flex items-center gap-2.5 px-3 py-1.5 text-[12px] font-sans font-medium spring-transition ${
        danger
          ? 'text-red-500 hover:bg-red-50'
          : 'text-ink-600 hover:text-ink-900 hover:bg-canvas-base'
      }`}
    >
      {icon}
      {children}
    </button>
  );
}
