import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { BasePage } from '../pages/BasePage';

// Nav items as defined in AppLayout.tsx
const NAV_ITEMS = [
  { label: 'Dashboard', path: '/' },
  { label: 'Documenti', path: '/documents' },
  { label: 'Materiali', path: '/materials' },
  { label: 'Impostazioni', path: '/settings' },
] as const;

test.describe('Sidebar Navigation', () => {
  test('sidebar shows all nav items', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Sidebar nav container should be visible
    await expect(basePage.sidebar).toBeVisible();

    // All 4 nav items should be present
    for (const item of NAV_ITEMS) {
      await expect(
        basePage.sidebar.getByRole('button', { name: item.label }),
      ).toBeVisible();
    }
  });

  test('clicking each sidebar item navigates to correct route', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    for (const item of NAV_ITEMS) {
      await basePage.clickSidebarItem(item.label);
      await authenticatedPage.waitForLoadState('networkidle');
      // Verify URL matches expected path
      if (item.path === '/') {
        // Dashboard matches both / and /projects
        expect(authenticatedPage.url()).toMatch(/\/$/);
      } else {
        expect(authenticatedPage.url()).toContain(item.path);
      }
    }
  });

  test('active state shown on current route sidebar item', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);

    // Navigate to /documents and verify Documenti has aria-current="page"
    await basePage.navigateTo('/documents');
    const documentiBtn = basePage.sidebar.getByRole('button', { name: 'Documenti' });
    await expect(documentiBtn).toHaveAttribute('aria-current', 'page');

    // Dashboard should NOT have aria-current on /documents
    const dashboardBtn = basePage.sidebar.getByRole('button', { name: 'Dashboard' });
    await expect(dashboardBtn).not.toHaveAttribute('aria-current', 'page');
  });

  test('Dashboard active state matches / and /projects', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    const dashboardBtn = basePage.sidebar.getByRole('button', { name: 'Dashboard' });

    // On / — Dashboard should be active
    await basePage.navigateTo('/');
    await expect(dashboardBtn).toHaveAttribute('aria-current', 'page');

    // On /projects — Dashboard should also be active (matchPaths includes /projects)
    await basePage.navigateTo('/projects');
    await expect(dashboardBtn).toHaveAttribute('aria-current', 'page');
  });

  test('direct URL navigation works', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);

    // Navigate directly to /documents via URL
    await basePage.navigateTo('/documents');
    // Documenti nav item should be active
    await expect(
      basePage.sidebar.getByRole('button', { name: 'Documenti' }),
    ).toHaveAttribute('aria-current', 'page');
    // Main content should be rendered
    await expect(basePage.mainContent).toBeVisible();
  });

  test('browser back/forward works after navigation', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);

    // Start at dashboard
    await basePage.navigateTo('/');
    // Navigate to documents via sidebar
    await basePage.clickSidebarItem('Documenti');
    await authenticatedPage.waitForLoadState('networkidle');
    expect(authenticatedPage.url()).toContain('/documents');

    // Navigate to materials
    await basePage.clickSidebarItem('Materiali');
    await authenticatedPage.waitForLoadState('networkidle');
    expect(authenticatedPage.url()).toContain('/materials');

    // Go back — should be on /documents
    await authenticatedPage.goBack();
    await authenticatedPage.waitForLoadState('networkidle');
    expect(authenticatedPage.url()).toContain('/documents');

    // Go forward — should be on /materials
    await authenticatedPage.goForward();
    await authenticatedPage.waitForLoadState('networkidle');
    expect(authenticatedPage.url()).toContain('/materials');
  });

  test('keyboard navigation with Arrow keys in sidebar', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);
    await basePage.navigateTo('/');

    // Focus the first nav button (Dashboard)
    const dashboardBtn = basePage.sidebar.getByRole('button', { name: 'Dashboard' });
    await dashboardBtn.focus();

    // Press ArrowDown — focus should move to Documenti
    await authenticatedPage.keyboard.press('ArrowDown');
    const documentiBtn = basePage.sidebar.getByRole('button', { name: 'Documenti' });
    await expect(documentiBtn).toBeFocused();

    // Press ArrowDown again — focus should move to Materiali
    await authenticatedPage.keyboard.press('ArrowDown');
    const materialiBtn = basePage.sidebar.getByRole('button', { name: 'Materiali' });
    await expect(materialiBtn).toBeFocused();

    // Press ArrowUp — back to Documenti
    await authenticatedPage.keyboard.press('ArrowUp');
    await expect(documentiBtn).toBeFocused();
  });

  test('VOPA Home logo navigates to dashboard', async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    const basePage = new BasePage(authenticatedPage);

    // Start on a non-home page
    await basePage.navigateTo('/settings');
    // Click the logo button
    await basePage.sidebarLogo.click();
    await authenticatedPage.waitForLoadState('networkidle');
    // Should navigate to /
    expect(authenticatedPage.url()).toMatch(/\/$/);
  });
});
