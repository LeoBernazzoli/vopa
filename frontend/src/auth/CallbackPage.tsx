import { useEffect } from 'react';
import { useNavigate } from 'react-router-dom';
import { useAuthStore } from '../store/authStore.ts';
import { Spinner } from '../components/ui/Spinner.tsx';

export function CallbackPage() {
  const handleCallback = useAuthStore((s) => s.handleCallback);
  const isAuthenticated = useAuthStore((s) => s.isAuthenticated);
  const navigate = useNavigate();

  useEffect(() => {
    void handleCallback();
  }, [handleCallback]);

  useEffect(() => {
    if (isAuthenticated) {
      const returnTo = sessionStorage.getItem('auth_return_to') || '/';
      sessionStorage.removeItem('auth_return_to');
      navigate(returnTo, { replace: true });
    }
  }, [isAuthenticated, navigate]);

  return (
    <div className="h-screen flex items-center justify-center bg-canvas-base">
      <Spinner size={32} className="text-ink-400" />
    </div>
  );
}
