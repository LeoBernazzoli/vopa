import { test, expect } from '../fixtures/auth';
import { mockApiRoutes } from '../helpers/api-mocks';
import { SettingsPage } from '../pages/SettingsPage';

test.describe('Settings Page', () => {
  let settingsPage: SettingsPage;

  test.beforeEach(async ({ authenticatedPage }) => {
    await mockApiRoutes(authenticatedPage);
    settingsPage = new SettingsPage(authenticatedPage);
    await settingsPage.navigateTo('/settings');
  });

  test('page shows Impostazioni heading', async () => {
    await expect(settingsPage.heading).toBeVisible();
    await expect(settingsPage.heading).toHaveText('Impostazioni');
  });

  test('profile form shows pre-filled data', async () => {
    // SettingsPage has hardcoded initial values: Leo, Bernazzoli, leo@example.com, ACME Corp
    await expect(settingsPage.nameInput).toHaveValue('Leo');
    await expect(settingsPage.surnameInput).toHaveValue('Bernazzoli');
    await expect(settingsPage.emailInput).toHaveValue('leo@example.com');
    await expect(settingsPage.companyInput).toHaveValue('ACME Corp');
  });

  test('profile form fields are editable', async () => {
    await settingsPage.fillProfileForm({
      name: 'Marco',
      surname: 'Rossi',
    });
    await expect(settingsPage.nameInput).toHaveValue('Marco');
    await expect(settingsPage.surnameInput).toHaveValue('Rossi');
  });

  test('profile section shows Profilo heading', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Profilo')).toBeVisible();
  });

  test('password section shows 3 password fields', async () => {
    await expect(settingsPage.currentPasswordInput).toBeVisible();
    await expect(settingsPage.newPasswordInput).toBeVisible();
    await expect(settingsPage.confirmPasswordInput).toBeVisible();
  });

  test('password section shows Cambia Password heading', async ({ authenticatedPage }) => {
    await expect(authenticatedPage.getByText('Cambia Password')).toBeVisible();
  });

  test('password validation — passwords do not match shows error', async ({ authenticatedPage }) => {
    await settingsPage.fillPasswordForm({
      currentPassword: 'oldpassword123',
      newPassword: 'newpassword123',
      confirmPassword: 'differentpassword',
    });
    // Error message should appear: "Le password non coincidono"
    await expect(settingsPage.passwordMismatchError).toBeVisible();
    await expect(authenticatedPage.getByText('Le password non coincidono')).toBeVisible();
  });

  test('password update button is disabled when fields are invalid', async () => {
    // With empty fields, the button should be disabled
    await expect(settingsPage.updatePasswordButton).toBeDisabled();

    // Fill current and new but mismatched confirm
    await settingsPage.fillPasswordForm({
      currentPassword: 'current123',
      newPassword: 'newpassword123',
      confirmPassword: 'differentpassword',
    });
    await expect(settingsPage.updatePasswordButton).toBeDisabled();
  });

  test('password update button is enabled when passwords match', async () => {
    await settingsPage.fillPasswordForm({
      currentPassword: 'current123',
      newPassword: 'newpassword123',
      confirmPassword: 'newpassword123',
    });
    await expect(settingsPage.updatePasswordButton).toBeEnabled();
  });

  test('toggle password visibility works', async ({ authenticatedPage }) => {
    // Initially password field is type="password"
    await expect(settingsPage.newPasswordInput).toHaveAttribute('type', 'password');

    // Click toggle button (Mostra password)
    await settingsPage.togglePasswordVisibility.click();

    // Now it should be type="text"
    await expect(settingsPage.newPasswordInput).toHaveAttribute('type', 'text');
  });

  test('submit profile form shows success feedback', async ({ authenticatedPage }) => {
    await settingsPage.submitProfile();
    // Should show "Salvato" text
    await expect(settingsPage.profileSavedMessage).toBeVisible();
  });

  test('submit password form shows success feedback', async () => {
    await settingsPage.fillPasswordForm({
      currentPassword: 'current123',
      newPassword: 'newpassword123',
      confirmPassword: 'newpassword123',
    });
    await settingsPage.submitPassword();
    // Should show "Password aggiornata" text
    await expect(settingsPage.passwordSavedMessage).toBeVisible();
  });

  test('form labels are associated with inputs', async ({ authenticatedPage }) => {
    // Check that labels use htmlFor pointing to correct inputs
    const nameLabel = authenticatedPage.locator('label[for="settings-name"]');
    await expect(nameLabel).toHaveText('Nome');

    const surnameLabel = authenticatedPage.locator('label[for="settings-surname"]');
    await expect(surnameLabel).toHaveText('Cognome');

    const emailLabel = authenticatedPage.locator('label[for="settings-email"]');
    await expect(emailLabel).toHaveText('Email');

    const companyLabel = authenticatedPage.locator('label[for="settings-company"]');
    await expect(companyLabel).toHaveText('Azienda');
  });
});
