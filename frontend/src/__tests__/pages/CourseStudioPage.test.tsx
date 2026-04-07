import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router-dom';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const {
  mockEnableAutoBeatVisualAsset,
  mockExportMaterial,
  mockGetBeatImageCandidates,
  mockGetMaterial,
  mockGetMaterialCanonicalState,
  mockGetMaterialImageAssetContentUrl,
  mockGetMaterialModules,
  mockRegenerateSection,
  mockReplaceBeatVisualAsset,
  mockSuppressBeatVisualAsset,
  mockUpdateModule,
} = vi.hoisted(() => ({
  mockEnableAutoBeatVisualAsset: vi.fn(),
  mockExportMaterial: vi.fn(),
  mockGetBeatImageCandidates: vi.fn(),
  mockGetMaterial: vi.fn(),
  mockGetMaterialCanonicalState: vi.fn(),
  mockGetMaterialImageAssetContentUrl: vi.fn(),
  mockGetMaterialModules: vi.fn(),
  mockRegenerateSection: vi.fn(),
  mockReplaceBeatVisualAsset: vi.fn(),
  mockSuppressBeatVisualAsset: vi.fn(),
  mockUpdateModule: vi.fn(),
}));

const { mockApiGet, mockApiPost } = vi.hoisted(() => ({
  mockApiGet: vi.fn(),
  mockApiPost: vi.fn(),
}));

vi.mock('react-router-dom', async () => {
  const actual = await vi.importActual<typeof import('react-router-dom')>('react-router-dom');
  return {
    ...actual,
    useParams: () => ({ id: 'material-1' }),
  };
});

vi.mock('../../api/materials.ts', () => ({
  enableAutoBeatVisualAsset: mockEnableAutoBeatVisualAsset,
  exportMaterial: mockExportMaterial,
  getBeatImageCandidates: mockGetBeatImageCandidates,
  getMaterial: mockGetMaterial,
  getMaterialCanonicalState: mockGetMaterialCanonicalState,
  getMaterialImageAssetContentUrl: mockGetMaterialImageAssetContentUrl,
  getMaterialModules: mockGetMaterialModules,
  regenerateSection: mockRegenerateSection,
  replaceBeatVisualAsset: mockReplaceBeatVisualAsset,
  suppressBeatVisualAsset: mockSuppressBeatVisualAsset,
  updateModule: mockUpdateModule,
}));

vi.mock('../../api/client.ts', () => ({
  apiClient: {
    get: mockApiGet,
    post: mockApiPost,
  },
}));

import { CourseStudioPage } from '../../pages/CourseStudioPage';

function renderCourseStudio() {
  return render(
    <MemoryRouter>
      <CourseStudioPage />
    </MemoryRouter>,
  );
}

function buildCanonicalState() {
  return {
    package_json: {
      course_id: 'course-1',
      title: 'Corso sicurezza',
      description: 'Descrizione',
      modules: [
        {
          module_id: 'mod_intro',
          title: 'Fondamenti',
          description: 'Descrizione modulo',
          sequence_number: 0,
          bloom_level: 'understand',
          duration_seconds: 300,
          entity_names: ['DPI'],
          beats: [
            {
              id: 'beat_1',
              beat_type: 'teach',
              title: 'DPI essenziali',
              entity_ids: ['ent_1'],
              entity_names: ['DPI'],
              duration_seconds: 90,
              bloom_level: 'understand',
              content_points: [{ text: 'Casco, guanti e occhiali' }],
              visual_asset_state: 'auto_eligible',
              visual_assets: [],
            },
          ],
        },
      ],
      total_duration_seconds: 300,
      bloom_distribution: { understand: 1 },
      metadata: {},
      visual_asset_warnings: [
        {
          type: 'manual_state_dropped',
          module_id: 'mod_intro',
          old_beat_id: 'beat_old',
          reason: 'beat_identity_changed',
          dropped_asset_document_image_asset_id: 'img_old',
        },
      ],
    },
  };
}

describe('CourseStudioPage', () => {
  beforeEach(() => {
    mockEnableAutoBeatVisualAsset.mockReset();
    mockExportMaterial.mockReset();
    mockGetBeatImageCandidates.mockReset();
    mockGetMaterial.mockReset();
    mockGetMaterialCanonicalState.mockReset();
    mockGetMaterialImageAssetContentUrl.mockReset();
    mockGetMaterialModules.mockReset();
    mockRegenerateSection.mockReset();
    mockReplaceBeatVisualAsset.mockReset();
    mockSuppressBeatVisualAsset.mockReset();
    mockUpdateModule.mockReset();
    mockApiGet.mockReset();
    mockApiPost.mockReset();

    mockGetMaterial.mockResolvedValue({
      id: 'material-1',
      title: 'Corso sicurezza',
      material_type: 'course',
    });
    mockGetMaterialModules.mockResolvedValue([
      {
        id: 'module-row-1',
        canonical_module_id: 'mod_intro',
        title: 'Fondamenti',
        duration_minutes: 5,
        bloom_level: 'understand',
        content_md: '## Fondamenti\n\nCasco, guanti e occhiali.',
        notes_md: '',
        assessment: { questions: [] },
        order_index: 0,
      },
    ]);
    mockGetMaterialCanonicalState.mockResolvedValue(buildCanonicalState());
    mockExportMaterial.mockResolvedValue({});
    mockUpdateModule.mockResolvedValue({});
    mockRegenerateSection.mockResolvedValue({ new_section_markdown: '## Fondamenti\n\nRigenerato.' });
    mockApiGet.mockResolvedValue({ data: new Blob(['image']) });
    mockApiPost.mockResolvedValue({ data: {} });
  });

  it('renders the canonical beat visual asset panel', async () => {
    renderCourseStudio();

    expect(await screen.findByText('Immagini beat')).toBeInTheDocument();
    expect(screen.getByText('DPI essenziali')).toBeInTheDocument();
    expect(screen.getByText('stato: auto_eligible')).toBeInTheDocument();
  });

  it('loads and shows beat image candidates on demand', async () => {
    const user = userEvent.setup();
    mockGetBeatImageCandidates.mockResolvedValue({
      module_idx: 0,
      module_id: 'mod_intro',
      beat: {
        id: 'beat_1',
        type: 'teach',
        topic: 'DPI essenziali',
        visual_asset_state: 'auto_eligible',
        current_document_image_asset_id: null,
      },
      candidates: [
        {
          document_image_asset_id: 'img_001',
          page: 2,
          caption: 'Schema DPI',
          alt_text: 'Schema DPI',
          analysis_confidence: 0.91,
          source_heading: 'DPI',
          selected: false,
          content_url: '/api/v1/materials/material-1/image-assets/img_001/content',
        },
      ],
      visual_asset_warnings: [],
    });

    renderCourseStudio();

    await screen.findByText('Immagini beat');
    await user.click(screen.getByRole('button', { name: 'Candidati' }));

    expect(mockGetBeatImageCandidates).toHaveBeenCalledWith('material-1', 'beat_1');
    expect(await screen.findByText('Schema DPI')).toBeInTheDocument();
  });

  it('calls the canonical auto-enable action from the beat panel', async () => {
    const user = userEvent.setup();
    mockEnableAutoBeatVisualAsset.mockResolvedValue({});

    renderCourseStudio();

    await screen.findByText('Immagini beat');
    await user.click(screen.getByRole('button', { name: 'Riabilita auto' }));

    await waitFor(() => {
      expect(mockEnableAutoBeatVisualAsset).toHaveBeenCalledWith('material-1', 'beat_1');
    });
  });
});
