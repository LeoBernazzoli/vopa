import { useEffect } from 'react';
import { Outlet, useLocation } from 'react-router-dom';
import { useAuthStore } from '../store/authStore.ts';
import { Spinner } from '../components/ui/Spinner.tsx';

export function ProtectedRoute() {
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const isLoading = useAuthStore((s) => s.isLoading);
  const login = useAuthStore((s) => s.login);
  const location = useLocation();

  useEffect(() => {
    if (!isLoading && !isAuthenticated) {
      // Save current URL so we can return after login
      sessionStorage.setItem('auth_return_to', location.pathname + location.search);
      void login();
    }
  }, [isLoading, isAuthenticated, login, location]);

  if (isLoading) {
    return (
      <div className="h-screen flex items-center justify-center bg-canvas-base">
        <Spinner size={32} className="text-ink-400" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return (
      <div className="h-screen flex items-center justify-center bg-canvas-base">
        <p className="text-ink-400 text-[14px] font-sans">Reindirizzamento al login...</p>
      </div>
    );
  }

  return <Outlet />;
}
