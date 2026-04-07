import { useEffect } from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { BrowserRouter, Routes, Route } from 'react-router-dom';
import { useAuthStore } from './store/authStore.ts';
import { ProtectedRoute } from './auth/ProtectedRoute.tsx';
import { CallbackPage } from './auth/CallbackPage.tsx';
import { AppLayout } from './layouts/AppLayout.tsx';
import { DashboardPage } from './pages/DashboardPage.tsx';
import { DocumentsPage } from './pages/DocumentsPage.tsx';
import { MaterialsPage } from './pages/MaterialsPage.tsx';
import { ProjectPage } from './pages/ProjectPage.tsx';
import { CourseStudioPage } from './pages/CourseStudioPage.tsx';
import { ConfigChatPage } from './pages/ConfigChatPage.tsx';
import { SettingsPage } from './pages/SettingsPage.tsx';

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

function App() {
  const initialize = useAuthStore((s) => s.initialize);

  useEffect(() => {
    void initialize();
  }, [initialize]);

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          {/* OIDC callback — outside protected routes */}
          <Route path="/callback" element={<CallbackPage />} />

          {/* All app routes — protected by auth */}
          <Route element={<ProtectedRoute />}>
            <Route element={<AppLayout />}>
              <Route path="/" element={<DashboardPage />} />
              <Route path="/projects" element={<DashboardPage initialView="projects" />} />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="/materials" element={<MaterialsPage />} />
              <Route path="/settings" element={<SettingsPage />} />
              <Route path="/project/:id" element={<ProjectPage />} />
              <Route path="/project/:id/chat/:sessionId" element={<ConfigChatPage />} />
              <Route path="/project/:id/material/:mid" element={<CourseStudioPage />} />
              <Route path="/course/:id" element={<CourseStudioPage />} />
            </Route>
          </Route>
        </Routes>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
