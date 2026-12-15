# VOPA frontend

The React application for VOPA: dashboard, document library, course setup chat, block editor and export. It uses React 19, TypeScript, Vite, Tailwind CSS 4, Zustand and TipTap, and signs users in through Zitadel over OpenID Connect.

## Commands

| Command | What it does |
|---|---|
| `npm run dev` | Starts the dev server on http://localhost:5173 and proxies `/api` to `VITE_API_PROXY_TARGET` (default http://localhost:8000) |
| `npm run build` | Type-checks and builds into `dist/` |
| `npm run lint` | Runs ESLint |
| `npx vitest run` | Runs the unit tests (Vitest and Testing Library) |
| `npm run e2e` | Runs the Playwright tests in Chromium against a mocked API (`e2e/helpers/api-mocks.ts`) |

Set `VITE_LOCAL_PUBLIC_RUNTIME=true` to skip sign-in and use a local user. Otherwise `VITE_ZITADEL_AUTHORITY` and `VITE_ZITADEL_CLIENT_ID` point the app at a Zitadel instance.

The visual language is described in [docs/DESIGN_SYSTEM.md](../docs/DESIGN_SYSTEM.md).
