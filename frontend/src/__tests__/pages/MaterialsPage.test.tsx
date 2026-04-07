import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const { mockGet } = vi.hoisted(() => ({
  mockGet: vi.fn(),
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: mockGet,
  },
}));

import { MaterialsPage } from '../../pages/MaterialsPage';

function renderMaterialsPage() {
  return render(
    <MemoryRouter>
      <MaterialsPage />
    </MemoryRouter>,
  );
}

describe('MaterialsPage', () => {
  beforeEach(() => {
    mockGet.mockReset();
  });

  it('shows loaded materials without forcing the ready filter', async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url === '/projects') {
        return {
          data: [
            { id: 'proj-1', title: 'Alpha' },
          ],
        };
      }
      if (url === '/projects/proj-1/materials') {
        return {
          data: [
            {
              id: 'mat-ready',
              title: 'Corso pronto',
              material_type: 'course',
              status: 'ready',
              module_count: 4,
              created_at: '2026-03-10T09:00:00Z',
            },
            {
              id: 'mat-awaiting',
              title: 'Corso da approvare',
              material_type: 'course',
              status: 'awaiting_approval',
              module_count: 2,
              created_at: '2026-03-09T09:00:00Z',
            },
          ],
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    renderMaterialsPage();

    expect(await screen.findByText('Corso pronto')).toBeInTheDocument();
    expect(screen.getByText('Corso da approvare')).toBeInTheDocument();
    expect(screen.getByText(/2 materiali/)).toBeInTheDocument();
  });

  it('shows a partial warning when one project materials request fails', async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url === '/projects') {
        return {
          data: [
            { id: 'proj-1', title: 'Alpha' },
            { id: 'proj-2', title: 'Beta' },
          ],
        };
      }
      if (url === '/projects/proj-1/materials') {
        return {
          data: [
            {
              id: 'mat-ready',
              title: 'Corso pronto',
              material_type: 'course',
              status: 'ready',
              module_count: 4,
              created_at: '2026-03-10T09:00:00Z',
            },
          ],
        };
      }
      if (url === '/projects/proj-2/materials') {
        throw new Error('backend exploded');
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    renderMaterialsPage();

    expect(await screen.findByText('Corso pronto')).toBeInTheDocument();
    expect(
      screen.getByText('Alcuni progetti non sono stati caricati: Beta.'),
    ).toBeInTheDocument();
  });

  it('shows a blocking error when all project material requests fail', async () => {
    mockGet.mockImplementation(async (url: string) => {
      if (url === '/projects') {
        return {
          data: [
            { id: 'proj-1', title: 'Alpha' },
          ],
        };
      }
      if (url === '/projects/proj-1/materials') {
        throw new Error('boom');
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    renderMaterialsPage();

    expect(
      await screen.findByText('Impossibile caricare i materiali.'),
    ).toBeInTheDocument();
    expect(
      screen.getByText('Il caricamento dei materiali e fallito per tutti i progetti disponibili.'),
    ).toBeInTheDocument();
  });

  it('filters materials by type after loading data', async () => {
    const user = userEvent.setup();
    mockGet.mockImplementation(async (url: string) => {
      if (url === '/projects') {
        return {
          data: [
            { id: 'proj-1', title: 'Alpha' },
          ],
        };
      }
      if (url === '/projects/proj-1/materials') {
        return {
          data: [
            {
              id: 'mat-course',
              title: 'Corso pronto',
              material_type: 'course',
              status: 'ready',
              module_count: 4,
              created_at: '2026-03-10T09:00:00Z',
            },
            {
              id: 'mat-quiz',
              title: 'Quiz GDPR',
              material_type: 'quiz',
              status: 'ready',
              module_count: 1,
              created_at: '2026-03-09T09:00:00Z',
            },
          ],
        };
      }
      throw new Error(`Unexpected URL: ${url}`);
    });

    renderMaterialsPage();

    expect(await screen.findByText('Corso pronto')).toBeInTheDocument();
    const quizFilter = screen.getAllByRole('button', { name: 'Quiz' })[0];
    await user.click(quizFilter);

    await waitFor(() => {
      expect(screen.getByText('Quiz GDPR')).toBeInTheDocument();
      expect(screen.queryByText('Corso pronto')).not.toBeInTheDocument();
    });
  });
});
