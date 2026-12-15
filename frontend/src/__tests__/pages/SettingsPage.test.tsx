import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, describe, it, expect, vi } from 'vitest';
import { SettingsPage } from '../../pages/SettingsPage';

interface TestUser {
  id: string;
  email: string;
  name: string;
  surname: string;
  company?: string;
  orgId?: string;
  role: string;
}

const { authState } = vi.hoisted(() => ({
  authState: {
    user: null as TestUser | null,
    logout: vi.fn(),
  },
}));

vi.mock('../../store/authStore.ts', () => ({
  useAuthStore: (selector: (s: typeof authState) => unknown) => selector(authState),
}));

const sampleUser: TestUser = {
  id: 'user-1',
  email: 'ada@example.com',
  name: 'Ada',
  surname: 'Lovelace',
  company: 'Analytical Engines',
  orgId: 'org-123',
  role: 'admin',
};

describe('SettingsPage', () => {
  beforeEach(() => {
    authState.user = { ...sampleUser };
    authState.logout = vi.fn().mockResolvedValue(undefined);
  });

  it('renders the page heading and sections', () => {
    render(<SettingsPage />);
    expect(screen.getByRole('heading', { name: 'Impostazioni' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Profilo' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Account' })).toBeInTheDocument();
  });

  it('shows the profile from the identity provider as read-only fields', () => {
    render(<SettingsPage />);
    const fields = [
      ['Nome', 'Ada'],
      ['Cognome', 'Lovelace'],
      ['Email', 'ada@example.com'],
      ['Azienda', 'Analytical Engines'],
    ];
    for (const [label, value] of fields) {
      const input = screen.getByLabelText(label);
      expect(input).toHaveValue(value);
      expect(input).toHaveAttribute('readonly');
    }
    expect(screen.getByText(/gestite dal tuo provider di identit/)).toBeInTheDocument();
  });

  it('shows the role and the organization', () => {
    render(<SettingsPage />);
    expect(screen.getByText('admin')).toBeInTheDocument();
    expect(screen.getByText('Organizzazione')).toBeInTheDocument();
    expect(screen.getByText('org-123')).toBeInTheDocument();
  });

  it('hides the organization when the user has none', () => {
    authState.user = { ...sampleUser, orgId: undefined };
    render(<SettingsPage />);
    expect(screen.queryByText('Organizzazione')).not.toBeInTheDocument();
  });

  it('falls back to empty fields and the default role without a user', () => {
    authState.user = null;
    render(<SettingsPage />);
    expect(screen.getByLabelText('Nome')).toHaveValue('');
    expect(screen.getByLabelText('Email')).toHaveValue('');
    expect(screen.getByText('user')).toBeInTheDocument();
  });

  it('logs out when the logout button is clicked', async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await user.click(screen.getByRole('button', { name: "Esci dall'account" }));
    expect(authState.logout).toHaveBeenCalledOnce();
  });
});
