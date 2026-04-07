import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, it, expect } from 'vitest';
import { SettingsPage } from '../../pages/SettingsPage';

describe('SettingsPage', () => {
  it('renders the page heading', () => {
    render(<SettingsPage />);
    expect(screen.getByText('Impostazioni')).toBeInTheDocument();
  });

  it('renders the profile section', () => {
    render(<SettingsPage />);
    expect(screen.getByText('Profilo')).toBeInTheDocument();
  });

  it('renders profile form fields', () => {
    render(<SettingsPage />);
    expect(screen.getByLabelText('Nome')).toHaveValue('Leo');
    expect(screen.getByLabelText('Cognome')).toHaveValue('Bernazzoli');
    expect(screen.getByLabelText('Email')).toHaveValue('leo@example.com');
    expect(screen.getByLabelText('Azienda')).toHaveValue('ACME Corp');
  });

  it('renders the save button', () => {
    render(<SettingsPage />);
    expect(screen.getByText('Salva modifiche')).toBeInTheDocument();
  });

  it('renders the password section', () => {
    render(<SettingsPage />);
    expect(screen.getByText('Cambia Password')).toBeInTheDocument();
  });

  it('renders password form fields', () => {
    render(<SettingsPage />);
    expect(screen.getByLabelText('Password attuale')).toBeInTheDocument();
    expect(screen.getByLabelText('Nuova password')).toBeInTheDocument();
    expect(screen.getByLabelText('Conferma nuova password')).toBeInTheDocument();
  });

  it('renders password update button as disabled initially', () => {
    render(<SettingsPage />);
    const btn = screen.getByText('Aggiorna password');
    expect(btn).toBeDisabled();
  });

  it('enables password update when all fields are filled and match', async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await user.type(screen.getByLabelText('Password attuale'), 'oldpass');
    await user.type(screen.getByLabelText('Nuova password'), 'newpass');
    await user.type(screen.getByLabelText('Conferma nuova password'), 'newpass');
    expect(screen.getByText('Aggiorna password')).not.toBeDisabled();
  });

  it('shows mismatch error when passwords do not match', async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    await user.type(screen.getByLabelText('Nuova password'), 'newpass1');
    await user.type(screen.getByLabelText('Conferma nuova password'), 'newpass2');
    expect(screen.getByRole('alert')).toHaveTextContent('Le password non coincidono');
  });

  it('toggles password visibility', async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const toggleBtn = screen.getByLabelText('Mostra password');
    const pwInput = screen.getByLabelText('Nuova password');
    expect(pwInput).toHaveAttribute('type', 'password');
    await user.click(toggleBtn);
    expect(pwInput).toHaveAttribute('type', 'text');
  });

  it('allows editing profile fields', async () => {
    const user = userEvent.setup();
    render(<SettingsPage />);
    const nameInput = screen.getByLabelText('Nome');
    await user.clear(nameInput);
    await user.type(nameInput, 'Marco');
    expect(nameInput).toHaveValue('Marco');
  });
});
