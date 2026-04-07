import { useNavigate, useLocation } from 'react-router-dom';
import { useRef, useCallback, type ReactNode, type KeyboardEvent } from 'react';

interface NavItem {
  path: string;
  label: string;
  icon: ReactNode;
  matchPaths?: string[];
}

interface SidebarProps {
  items: NavItem[];
  footer?: ReactNode;
}

export function Sidebar({ items, footer }: SidebarProps) {
  const navigate = useNavigate();
  const location = useLocation();
  const navRef = useRef<HTMLDivElement>(null);

  const isActive = (item: NavItem) => {
    if (item.matchPaths) {
      return item.matchPaths.some((p) => location.pathname.startsWith(p));
    }
    return location.pathname === item.path;
  };

  const handleNavKeyDown = useCallback(
    (e: KeyboardEvent) => {
      if (e.key !== 'ArrowDown' && e.key !== 'ArrowUp') return;
      e.preventDefault();

      const buttons = navRef.current?.querySelectorAll<HTMLButtonElement>('button[data-nav-item]');
      if (!buttons?.length) return;

      const currentIdx = Array.from(buttons).findIndex((btn) => btn === document.activeElement);
      let nextIdx: number;

      if (e.key === 'ArrowDown') {
        nextIdx = currentIdx < buttons.length - 1 ? currentIdx + 1 : 0;
      } else {
        nextIdx = currentIdx > 0 ? currentIdx - 1 : buttons.length - 1;
      }

      buttons[nextIdx].focus();
    },
    [],
  );

  return (
    <nav
      className="w-16 flex flex-col items-center py-6 shrink-0 z-20"
      aria-label="Navigazione principale"
    >
      {/* Logo */}
      <button
        onClick={() => navigate('/')}
        className="w-8 h-8 rounded-lg bg-ink-900 text-white flex items-center justify-center font-editorial italic text-lg mb-8 hover:bg-ink-600 hover:shadow-interaction spring-transition"
        aria-label="VOPA Home"
      >
        v
      </button>

      {/* Nav Items */}
      <div
        ref={navRef}
        role="list"
        className="flex flex-col gap-6 w-full px-4 items-center text-ink-400"
        onKeyDown={handleNavKeyDown}
      >
        {items.map((item) => {
          const active = isActive(item);
          return (
            <button
              key={item.path}
              data-nav-item
              role="listitem"
              onClick={() => navigate(item.path)}
              title={item.label}
              aria-label={item.label}
              aria-current={active ? 'page' : undefined}
              className={`relative flex items-center justify-center w-10 h-10 rounded-xl spring-transition 
                ${active ? 'text-ink-900 shadow-sm bg-white border border-canvas-border' : 'text-ink-400 hover:text-ink-900 hover:bg-black/5'}
              `}
            >
              <div className="relative z-10 flex items-center justify-center">
                {item.icon}
              </div>
            </button>
          );
        })}
      </div>

      {/* Footer (avatar, etc.) */}
      {footer && (
        <div className="mt-auto flex flex-col gap-4 w-full px-4 items-center">
          {footer}
        </div>
      )}
    </nav>
  );
}
