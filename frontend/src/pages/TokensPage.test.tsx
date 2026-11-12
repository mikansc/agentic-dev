import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../services/api';
import { makeAppSettings, renderWithProviders } from '../test/utils';
import type { PersonalToken, PersonalTokenIssued } from '../types/api';
import { TokensPage } from './TokensPage';

function makeToken(overrides: Partial<PersonalToken> = {}): PersonalToken {
  return {
    id: 't1',
    name: 'Claude Code - notebook',
    scope: 'write',
    token_prefix: 'agd_pat_Xk3f9Q',
    created_at: '2026-10-25T12:00:00Z',
    expires_at: '2026-11-24T12:00:00Z',
    last_used_at: '2026-10-25T12:05:10Z',
    revoked_at: null,
    state: 'active',
    ...overrides,
  };
}

function apiError(status: number, body: object): AxiosError {
  const headers = new AxiosHeaders();
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', undefined, undefined, {
    status,
    statusText: '',
    data: body,
    headers,
    config: { headers },
  });
}

const ISSUED: PersonalTokenIssued = {
  ...makeToken({ id: 't9', name: 'laptop', scope: 'read', last_used_at: null }),
  token: 'agd_pat_SECRETvalue123',
};

describe('TokensPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Acme' }));
  });
  afterEach(() => vi.restoreAllMocks());

  it('lists tokens with their state, expiry and last use', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([
      makeToken({ id: 'a', name: 'active one', expires_at: null }),
      makeToken({ id: 'e', name: 'expired one', scope: 'read', state: 'expired', last_used_at: null }),
      makeToken({ id: 'r', name: 'revoked one', state: 'revoked', revoked_at: '2026-10-26T00:00:00Z' }),
    ]);
    renderWithProviders(<TokensPage />);
    const active = (await screen.findByText('active one')).closest('tr')!;
    expect(within(active).getByText('Ativo')).toBeInTheDocument();
    expect(within(active).getByText('Nunca')).toBeInTheDocument();
    expect(within(active).getByText('Leitura e escrita')).toBeInTheDocument();
    expect(within(active).getByText('agd_pat_Xk3f9Q…')).toBeInTheDocument();
    expect(within(active).getByRole('button', { name: /revogar/i })).toBeInTheDocument();

    const expired = screen.getByText('expired one').closest('tr')!;
    expect(within(expired).getByText('Expirado')).toBeInTheDocument();
    expect(within(expired).getByText('Nunca usado')).toBeInTheDocument();
    expect(within(expired).getByText('Somente leitura')).toBeInTheDocument();
    expect(within(expired).getByRole('button', { name: /revogar/i })).toBeInTheDocument();

    const revoked = screen.getByText('revoked one').closest('tr')!;
    expect(within(revoked).getByText('Revogado')).toBeInTheDocument();
    expect(within(revoked).queryByRole('button', { name: /revogar/i })).not.toBeInTheDocument();
  });

  it('labels runner tokens and filters the list by scope', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([
      makeToken({ id: 'r', name: 'runner one', scope: 'runner' }),
      makeToken({ id: 'w', name: 'write one' }),
    ]);
    renderWithProviders(<TokensPage />);

    const runner = (await screen.findByText('runner one')).closest('tr')!;
    expect(within(runner).getByText('Runner')).toBeInTheDocument();
    await userEvent.selectOptions(screen.getByLabelText('Filtrar por escopo'), 'runner');
    expect(screen.getByText('runner one')).toBeInTheDocument();
    expect(screen.queryByText('write one')).not.toBeInTheDocument();
  });

  it('creates a runner token and warns that it only connects a runner', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await userEvent.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'runner laptop');
    await userEvent.click(within(dialog).getByLabelText('Runner'));
    expect(within(dialog).getByText(/só conecta um runner local/i)).toBeInTheDocument();
    await userEvent.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(create).toHaveBeenCalledWith({ name: 'runner laptop', scope: 'runner', expires_in_days: 30 });
  });

  it('shows the empty state', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    renderWithProviders(<TokensPage />);
    expect(await screen.findByText('Nenhum token gerado.')).toBeInTheDocument();
  });

  it('sets the tab title', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    renderWithProviders(<TokensPage />);
    await waitFor(() => expect(document.title).toBe('Tokens de acesso · Acme'));
  });

  it('requires choosing the scope and defaults to 30 days', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await userEvent.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'laptop');
    expect(within(dialog).getByLabelText('Validade')).toHaveValue('30');
    const submit = within(dialog).getByRole('button', { name: 'Gerar' });
    expect(submit).toBeDisabled();
    expect(within(dialog).getByLabelText('Somente leitura')).not.toBeChecked();
    expect(within(dialog).getByLabelText('Leitura e escrita')).not.toBeChecked();

    await userEvent.click(within(dialog).getByLabelText('Somente leitura'));
    await userEvent.click(submit);
    expect(create).toHaveBeenCalledWith({ name: 'laptop', scope: 'read', expires_in_days: 30 });
  });

  it('sends null for no expiry', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await userEvent.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'ci');
    await userEvent.click(within(dialog).getByLabelText('Leitura e escrita'));
    await userEvent.selectOptions(within(dialog).getByLabelText('Validade'), 'Sem expiração');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(create).toHaveBeenCalledWith({ name: 'ci', scope: 'write', expires_in_days: null });
  });

  it('shows a name conflict on the field', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockRejectedValue(
      apiError(409, { detail: 'An active token with this name already exists', code: 'conflict' }),
    );
    renderWithProviders(<TokensPage />);
    await userEvent.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await userEvent.click(within(dialog).getByLabelText('Somente leitura'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/já existe um token ativo com este nome/i);
    expect(screen.getByRole('dialog', { name: 'Gerar token' })).toBeInTheDocument();
  });

  it('returns the focus to the page button after the reveal dialog replaces the form', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    const open = await screen.findByRole('button', { name: /gerar token/i });
    await userEvent.click(open);
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    expect(within(dialog).getByLabelText('Nome')).toHaveFocus();
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await userEvent.click(within(dialog).getByLabelText('Somente leitura'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(await screen.findByRole('dialog', { name: 'Token gerado' })).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(open).toHaveFocus();
  });

  it('shows the value once and forgets it on close', async () => {
    const list = vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await userEvent.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await userEvent.click(within(dialog).getByLabelText('Somente leitura'));
    await userEvent.click(within(dialog).getByRole('button', { name: 'Gerar' }));

    const reveal = await screen.findByRole('dialog', { name: 'Token gerado' });
    expect(within(reveal).getByDisplayValue('agd_pat_SECRETvalue123')).toHaveAttribute('readonly');
    expect(within(reveal).getByText('Copie agora: este valor não será exibido de novo.')).toBeInTheDocument();
    expect(within(reveal).getByRole('button', { name: /copiar/i })).toBeInTheDocument();
    const callsBefore = list.mock.calls.length;

    await userEvent.click(within(reveal).getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog', { name: 'Token gerado' })).not.toBeInTheDocument();
    expect(screen.queryByDisplayValue('agd_pat_SECRETvalue123')).not.toBeInTheDocument();
    await waitFor(() => expect(list.mock.calls.length).toBeGreaterThan(callsBefore));
  });

  it('revokes after confirmation and refreshes the list', async () => {
    const list = vi
      .spyOn(api, 'listTokens')
      .mockResolvedValueOnce([makeToken()])
      .mockResolvedValue([makeToken({ state: 'revoked', revoked_at: '2026-10-26T00:00:00Z' })]);
    const revoke = vi.spyOn(api, 'revokeToken').mockResolvedValue(undefined);
    renderWithProviders(<TokensPage />);
    const row = (await screen.findByText('Claude Code - notebook')).closest('tr')!;
    await userEvent.click(within(row).getByRole('button', { name: /revogar/i }));

    const confirm = screen.getByRole('dialog', { name: 'Revogar token' });
    expect(
      within(confirm).getByText(
        'Revogar o token Claude Code - notebook? Clientes que usam este token perdem o acesso imediatamente.',
      ),
    ).toBeInTheDocument();
    await userEvent.click(within(confirm).getByRole('button', { name: 'Revogar' }));
    expect(revoke).toHaveBeenCalledWith('t1');
    expect(await screen.findByText('Revogado')).toBeInTheDocument();
    expect(list.mock.calls.length).toBeGreaterThan(1);
  });

  it('cancels a revocation without calling the API', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([makeToken()]);
    const revoke = vi.spyOn(api, 'revokeToken');
    renderWithProviders(<TokensPage />);
    const row = (await screen.findByText('Claude Code - notebook')).closest('tr')!;
    await userEvent.click(within(row).getByRole('button', { name: /revogar/i }));
    await userEvent.click(within(screen.getByRole('dialog', { name: 'Revogar token' })).getByRole('button', { name: 'Cancelar' }));
    expect(revoke).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog', { name: 'Revogar token' })).not.toBeInTheDocument();
  });
});
