import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { COPY_FEEDBACK_MS } from '../../components/ui';
import { renderWithProviders } from '../../test/utils';
import type { PersonalTokenIssued } from '../../types/api';
import { TokenRevealDialog } from './TokenRevealDialog';

const TOKEN: PersonalTokenIssued = {
  id: 't9',
  name: 'laptop',
  scope: 'read',
  token_prefix: 'agd_pat_SECRET',
  token: 'agd_pat_SECRETvalue123',
  created_at: '2026-10-25T12:00:00Z',
  expires_at: null,
  last_used_at: null,
  revoked_at: null,
  state: 'active',
};

function mockClipboard(value: unknown) {
  Object.defineProperty(navigator, 'clipboard', { value, configurable: true });
}

describe('TokenRevealDialog', () => {
  let writeText: ReturnType<typeof vi.fn>;
  let clipboard: unknown;
  const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

  // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
  function setupUser(options?: Parameters<typeof userEvent.setup>[0]) {
    const user = userEvent.setup(options);
    mockClipboard(clipboard);
    return user;
  }

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
    clipboard = { writeText };
    mockClipboard(clipboard);
  });

  afterEach(() => {
    vi.useRealTimers();
    if (original) Object.defineProperty(navigator, 'clipboard', original);
    else delete (navigator as { clipboard?: unknown }).clipboard;
  });

  it('shows the token once in monospace and copies the exact value', async () => {
    const user = setupUser();
    renderWithProviders(<TokenRevealDialog token={TOKEN} onClose={vi.fn()} />);

    expect(screen.getByRole('dialog', { name: 'Token gerado' })).toHaveTextContent('laptop');
    expect(screen.getByText(TOKEN.token).tagName).toBe('PRE');

    await user.click(screen.getByRole('button', { name: 'Copiar valor do token' }));

    expect(writeText).toHaveBeenCalledWith(TOKEN.token);
    expect(await screen.findByRole('status')).toHaveTextContent('Copiado!');
  });

  it('resets the copy feedback after 2000ms', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const user = setupUser({ advanceTimers: vi.advanceTimersByTime });
    renderWithProviders(<TokenRevealDialog token={TOKEN} onClose={vi.fn()} />);
    const copy = screen.getByRole('button', { name: 'Copiar valor do token' });

    await user.click(copy);
    expect(copy).toHaveTextContent('Copiado!');

    act(() => {
      vi.advanceTimersByTime(COPY_FEEDBACK_MS);
    });

    expect(copy).toHaveTextContent('Copiar');
    expect(screen.queryByRole('status')).not.toBeInTheDocument();
  });
});
