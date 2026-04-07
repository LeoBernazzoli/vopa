import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { ProjectPage } from '../pages/ProjectPage';

test.describe('Project Page', () => {
  let projectPage: ProjectPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    projectPage = new ProjectPage(authenticatedPage);
    await projectPage.navigateTo('/project/proj-1');
  });

  test('split layout shows chat panel on left and canvas on right', async ({ authenticatedPage }) => {
    // Chat panel header should be visible (left side)
    await expect(projectPage.chatHeader).toBeVisible();
    // Canvas title should be visible (right side)
    await expect(authenticatedPage.locator('h1').filter({ hasText: 'Evacuazione Strutturale' })).toBeVisible();
  });

  test('chat panel shows existing messages from mock data', async () => {
    // The mock data contains assistant and user messages
    const { userMessages, assistantMessages } = await projectPage.getChatMessages();
    // User sent one message in mock data
    expect(userMessages.length).toBeGreaterThanOrEqual(1);
    expect(userMessages).toContain(
      'Creiamo un corso digitale completo sulla sicurezza antincendio e le procedure di evacuazione. Tono altamente professionale.',
    );
    // Assistant sent multiple text messages
    expect(assistantMessages.length).toBeGreaterThanOrEqual(1);
  });

  test('chat panel shows VOPA Engine header and status badge', async ({ authenticatedPage }) => {
    await expect(projectPage.chatHeader).toHaveText('VOPA Engine');
    // Config status badge should be visible (initial state is "ready" → "Config pronta")
    await expect(authenticatedPage.getByText('Config pronta')).toBeVisible();
  });

  test('document selector shows source documents', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Documenti sorgente')).toBeVisible();
    // Mock data has 4 documents, 3 ready
    await expect(authenticatedPage.getByText('Manuale_Procedure_HR_2025.pdf')).toBeVisible();
    await expect(authenticatedPage.getByText('Policy_Antincendio_Rev3.pdf')).toBeVisible();
    await expect(authenticatedPage.getByText('Planimetria_Ufficio_London.pdf')).toBeVisible();
    // Processing document should show status
    await expect(authenticatedPage.getByText('In elaborazione')).toBeVisible();
  });

  test('chat input accepts text', async () => {
    await projectPage.chatInput.fill('Test message');
    await expect(projectPage.chatInput).toHaveValue('Test message');
  });

  test('sending message shows user message in chat', async ({ authenticatedPage }) => {
    await projectPage.sendChatMessage('Voglio un corso sulla sicurezza');
    // The user message should appear in the chat
    await expect(
      authenticatedPage.locator('.pl-4.border-l').filter({ hasText: 'Voglio un corso sulla sicurezza' }),
    ).toBeVisible();
  });

  test('canvas panel shows project title and description', async ({ authenticatedPage }) => {
    await expect(
      authenticatedPage.locator('h1').filter({ hasText: 'Evacuazione Strutturale — Corso Sicurezza' }),
    ).toBeVisible();
    await expect(
      authenticatedPage.getByText('Corso completo sulle procedure di evacuazione per uffici London Office'),
    ).toBeVisible();
  });

  test('canvas panel shows project stats grid', async () => {
    const stats = await projectPage.getCanvasStats();
    const labels = stats.map((s) => s.label);
    expect(labels).toContain('Documenti');
    expect(labels).toContain('Entità KG');
    expect(labels).toContain('Relazioni');
  });

  test('canvas shows Knowledge Graph visualization placeholder', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Knowledge Graph')).toBeVisible();
    await expect(
      authenticatedPage.getByText('Visualizzazione interattiva del grafo della conoscenza estratto dai documenti'),
    ).toBeVisible();
  });

  test('config proposal card is visible with objectives', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Configurazione Proposta')).toBeVisible();
    await expect(authenticatedPage.getByText('Obiettivi')).toBeVisible();
    await expect(
      authenticatedPage.getByText('Comprendere le procedure di evacuazione strutturale'),
    ).toBeVisible();
    // Approve and Modify buttons should be visible
    await expect(projectPage.approveConfigButton).toBeVisible();
    await expect(projectPage.rejectConfigButton).toBeVisible();
  });

  test('approving config proposal shows structure proposal', async ({ authenticatedPage }) => {
    await projectPage.approveConfig();
    // Structure proposal should appear
    await expect(authenticatedPage.getByText('Struttura Proposta')).toBeVisible();
    // Module titles from MOCK_STRUCTURE
    await expect(authenticatedPage.getByText('Introduzione alla Sicurezza Strutturale')).toBeVisible();
    await expect(authenticatedPage.getByText('Procedure di Evacuazione')).toBeVisible();
    // Approve structure button should be available
    await expect(projectPage.approveStructureButton).toBeVisible();
  });
});
