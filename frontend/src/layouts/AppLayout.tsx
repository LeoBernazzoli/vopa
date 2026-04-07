import { Outlet, useLocation } from 'react-router-dom';
import { Sidebar } from '../components/navigation/Sidebar';
import { TopBar } from '../components/navigation/TopBar';
import { SearchDialog } from '../components/search/SearchDialog';
import { useUIStore } from '../store/uiStore.ts';

/* ── Sidebar nav icons (inline SVG to match Peak Premium prototypes exactly) ── */

function DashboardIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
      <path d="M21 16V8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16z" />
    </svg>
  );
}

function DocumentsIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
      <path d="M4 22h14a2 2 0 0 0 2-2V7.5L14.5 2H6a2 2 0 0 0-2 2v4" />
      <polyline points="14 2 14 8 20 8" />
      <path d="M2 15h10" />
      <path d="M9 18l3-3-3-3" />
    </svg>
  );
}

function MaterialsIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
      <rect x="3" y="3" width="7" height="7" rx="1" />
      <rect x="14" y="3" width="7" height="7" rx="1" />
      <rect x="3" y="14" width="7" height="7" rx="1" />
      <rect x="14" y="14" width="7" height="7" rx="1" />
    </svg>
  );
}

function SettingsIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.25">
      <circle cx="12" cy="12" r="3" />
      <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z" />
    </svg>
  );
}

const NAV_ITEMS = [
  {
    path: '/',
    label: 'Dashboard',
    icon: <DashboardIcon />,
    matchPaths: ['/', '/projects'],
  },
  {
    path: '/documents',
    label: 'Documenti',
    icon: <DocumentsIcon />,
  },
  {
    path: '/materials',
    label: 'Materiali',
    icon: <MaterialsIcon />,
  },
  {
    path: '/settings',
    label: 'Impostazioni',
    icon: <SettingsIcon />,
  },
];

export function AppLayout() {
  const location = useLocation();
  const isCourseStudio = location.pathname.startsWith('/course');
  const isProjectPage = location.pathname.startsWith('/project/');
  const isDashboardHome = location.pathname === '/' || location.pathname === '';
  const searchOpen = useUIStore((s) => s.searchOpen);
  const setSearchOpen = useUIStore((s) => s.setSearchOpen);

  /* Hide Sidebar on Course Studio and Project Page (full immersion editor). */
  const hideSidebar = isCourseStudio || isProjectPage;
  const showTopBar = !isCourseStudio && !isProjectPage && !isDashboardHome;

  return (
    <div className="h-screen flex font-sans overflow-hidden select-none bg-canvas-base text-ink-900 antialiased tracking-[-0.01em]">
      {/* Skip to main content */}
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:absolute focus:top-4 focus:left-4 focus:z-[100] focus:bg-ink-900 focus:text-white focus:px-4 focus:py-2 focus:rounded-lg focus:text-[13px] focus:font-medium focus:shadow-elevated"
      >
        Vai al contenuto principale
      </a>

      {/* Sidebar Navigation (hidden only on Course Studio) */}
      {!hideSidebar && <Sidebar items={NAV_ITEMS} />}

      {/* Main Area */}
      <div className="flex-1 flex flex-col h-full bg-canvas-base relative overflow-hidden">
        {/* Dot grid background — global */}
        <div className="absolute inset-0 dot-grid pointer-events-none" aria-hidden="true" />

        {/* TopBar (hidden on Dashboard home and Course Studio) */}
        {showTopBar && (
          <TopBar onSearchOpen={() => setSearchOpen(true)} />
        )}

        {/* Page Content */}
        <main id="main-content" className="flex-1 overflow-y-auto hide-scroll relative">
          <Outlet />
        </main>
      </div>

      {/* Global Search (Cmd+K) */}
      <SearchDialog open={searchOpen} onClose={() => setSearchOpen(false)} />
    </div>
  );
}
