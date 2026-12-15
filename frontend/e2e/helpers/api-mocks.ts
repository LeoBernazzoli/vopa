import type { Page, Route } from '@playwright/test';
import {
  chatMessages,
  chatSession,
  documents,
  exportResult,
  materials,
  modules,
  projects,
  searchResults,
} from '../fixtures/data';

type Handler = (route: Route) => unknown;

const json = (body: unknown, status = 200) => (route: Route) =>
  route.fulfill({ status, contentType: 'application/json', body: JSON.stringify(body) });

/** Responses keyed by "METHOD /path" (path relative to /api/v1). */
function buildRoutes(): Record<string, Handler> {
  const routes: Record<string, Handler> = {
    'GET /projects': json(projects),
    'GET /documents': json(documents),
    'GET /search': json(searchResults),
    [`GET /chat/sessions/${chatSession.id}`]: json(chatSession),
    [`GET /chat/sessions/${chatSession.id}/messages`]: json(chatMessages),
    'GET /materials/mat-haccp/modules': json(modules),
    'POST /projects': json({ ...projects[0], id: 'proj-new', title: 'Corso sulla catena del freddo' }, 201),
    'POST /projects/proj-new/documents': (route) => route.fulfill({ status: 204 }),
    'POST /materials/mat-haccp/export': json(exportResult, 202),
    [`GET /materials/exports/${exportResult.export_id}`]: json(exportResult),
  };

  for (const project of projects) {
    routes[`GET /projects/${project.id}`] = json(project);
    routes[`GET /projects/${project.id}/materials`] = json(
      materials.filter((material) => material.project_id === project.id),
    );
    routes[`GET /projects/${project.id}/documents`] = json(
      project.id === 'proj-haccp' ? documents.slice(0, 2) : documents.slice(2),
    );
    routes[`GET /projects/${project.id}/chat/sessions`] = json(
      project.id === chatSession.project_id ? [chatSession] : [],
    );
  }
  for (const material of materials) {
    routes[`GET /materials/${material.id}`] = json(material);
  }
  for (const document of documents) {
    routes[`DELETE /documents/${document.id}`] = (route) => route.fulfill({ status: 204 });
  }
  return routes;
}

/**
 * Serve the backend API from fixtures/data.ts. Requests without a fixture get
 * a 404, so a page that starts calling a new endpoint fails loudly here.
 *
 * Only /api/v1/ is intercepted: the Vite dev server serves the app's own
 * modules from /src/api/, which must reach the network.
 */
export async function mockApiRoutes(page: Page) {
  // Keep the suite hermetic: page loads must not wait on Google Fonts.
  await page.route(/^https:\/\/fonts\.(googleapis|gstatic)\.com\//, (route) => route.abort());

  const routes = buildRoutes();
  await page.route('**/api/v1/**', (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.replace(/^\/api\/v1/, '');
    const handler = routes[`${request.method()} ${path}`];
    if (handler) return handler(route);
    return json({ detail: `No e2e fixture for ${request.method()} ${path}` }, 404)(route);
  });
}
