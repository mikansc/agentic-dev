import { screen } from '@testing-library/react';
import { afterEach, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { INSTALL_COMMAND, RunnerSetup, SETUP_COMMAND, START_COMMAND } from './RunnerSetup';

describe('RunnerSetup', () => {
  const originalClipboard = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

  afterEach(() => {
    if (originalClipboard) Object.defineProperty(navigator, 'clipboard', originalClipboard);
    else delete (navigator as { clipboard?: unknown }).clipboard;
  });

  it('lists the three commands with their copy actions and the token link', () => {
    renderWithProviders(<RunnerSetup />, { route: '/runner' });

    expect(screen.getByRole('region', { name: 'Instalar o runner' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Conectar um runner' })).toBeInTheDocument();
    expect(screen.getByText(INSTALL_COMMAND)).toBeInTheDocument();
    expect(screen.getByText(SETUP_COMMAND)).toBeInTheDocument();
    expect(screen.getByText(START_COMMAND)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: `Copiar ${INSTALL_COMMAND}` })).toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'Criar um token de runner' })).toHaveAttribute(
      'href',
      '/settings/tokens',
    );
  });

  it('copies a command and announces the feedback', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const writeText = vi.fn().mockResolvedValue(undefined);
    // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    renderWithProviders(<RunnerSetup />, { route: '/runner' });

    await user.click(screen.getByRole('button', { name: `Copiar ${INSTALL_COMMAND}` }));

    expect(writeText).toHaveBeenCalledWith(INSTALL_COMMAND);
    expect(screen.getByRole('button', { name: `Copiar ${INSTALL_COMMAND}` })).toHaveTextContent('Copiado!');
  });
});
