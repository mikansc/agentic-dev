import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../services/api';
import { makeAppSettings } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import type { GitHubPatStatus, PersonalToken, PersonalTokenIssued } from '../types/api';
import { TokensPage } from './TokensPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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

const PAT_UNCONFIGURED: GitHubPatStatus = {
  configured: false,
  token_type: null,
  github_login: null,
  scopes: [],
  updated_at: null,
};

const PAT_CONFIGURED: GitHubPatStatus = {
  configured: true,
  token_type: 'classic',
  github_login: 'octocat',
  scopes: ['repo', 'read:user'],
  updated_at: '2026-12-15T12:00:00Z',
};

describe('TokensPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Acme' }));
    vi.spyOn(api, 'getGitHubPat').mockResolvedValue(PAT_UNCONFIGURED);
  });
  afterEach(() => vi.restoreAllMocks());

  it('announces the loading state while the tokens load', () => {
    vi.spyOn(api, 'listTokens').mockReturnValue(new Promise(() => {}));
    renderWithProviders(<TokensPage />);

    // The PAT section also loads at mount; the tokens list is the one still pending here.
    expect(screen.getAllByRole('status').map((node) => node.textContent)).toContain('Carregando…');
  });

  it('announces the PAT loading state', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.mocked(api.getGitHubPat).mockReturnValue(new Promise(() => {}));
    renderWithProviders(<TokensPage />);

    await waitFor(() => expect(screen.getAllByRole('status')).toHaveLength(1));
    expect(screen.getByRole('status')).toHaveTextContent('Carregando token pessoal…');
  });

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

  it('labels runner tokens', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([
      makeToken({ id: 'r', name: 'runner one', scope: 'runner' }),
      makeToken({ id: 'w', name: 'write one' }),
    ]);
    renderWithProviders(<TokensPage />);

    const runner = (await screen.findByText('runner one')).closest('tr')!;
    expect(within(runner).getByText('Runner')).toBeInTheDocument();
    expect(screen.getByText('write one')).toBeInTheDocument();
  });

  it('creates a runner token and warns that it only connects a runner', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await user.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await user.type(within(dialog).getByLabelText('Nome'), 'runner laptop');
    await user.click(within(dialog).getByLabelText('Runner'));
    expect(within(dialog).getByText(/só conecta um runner local/i)).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Gerar' }));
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
    await user.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await user.type(within(dialog).getByLabelText('Nome'), 'laptop');
    expect(within(dialog).getByLabelText('Validade')).toHaveValue('30');
    const submit = within(dialog).getByRole('button', { name: 'Gerar' });
    expect(submit).toBeDisabled();
    expect(within(dialog).getByLabelText('Somente leitura')).not.toBeChecked();
    expect(within(dialog).getByLabelText('Leitura e escrita')).not.toBeChecked();

    await user.click(within(dialog).getByLabelText('Somente leitura'));
    await user.click(submit);
    expect(create).toHaveBeenCalledWith({ name: 'laptop', scope: 'read', expires_in_days: 30 });
  });

  it('sends null for no expiry', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const create = vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await user.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await user.type(within(dialog).getByLabelText('Nome'), 'ci');
    await user.click(within(dialog).getByLabelText('Leitura e escrita'));
    await user.selectOptions(within(dialog).getByLabelText('Validade'), 'Sem expiração');
    await user.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(create).toHaveBeenCalledWith({ name: 'ci', scope: 'write', expires_in_days: null });
  });

  it('shows a name conflict on the field', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockRejectedValue(
      apiError(409, { detail: 'An active token with this name already exists', code: 'conflict' }),
    );
    renderWithProviders(<TokensPage />);
    await user.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await user.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await user.click(within(dialog).getByLabelText('Somente leitura'));
    await user.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent(/já existe um token ativo com este nome/i);
    expect(screen.getByRole('dialog', { name: 'Gerar token' })).toBeInTheDocument();
  });

  it('returns the focus to the page button after the reveal dialog replaces the form', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    const open = await screen.findByRole('button', { name: /gerar token/i });
    await user.click(open);
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    expect(within(dialog).getByLabelText('Nome')).toHaveFocus();
    await user.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await user.click(within(dialog).getByLabelText('Somente leitura'));
    await user.click(within(dialog).getByRole('button', { name: 'Gerar' }));
    expect(await screen.findByRole('dialog', { name: 'Token gerado' })).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(open).toHaveFocus();
  });

  it('shows the value once and forgets it on close', async () => {
    const list = vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'createToken').mockResolvedValue(ISSUED);
    renderWithProviders(<TokensPage />);
    await user.click(await screen.findByRole('button', { name: /gerar token/i }));
    const dialog = screen.getByRole('dialog', { name: 'Gerar token' });
    await user.type(within(dialog).getByLabelText('Nome'), 'laptop');
    await user.click(within(dialog).getByLabelText('Somente leitura'));
    await user.click(within(dialog).getByRole('button', { name: 'Gerar' }));

    const reveal = await screen.findByRole('dialog', { name: 'Token gerado' });
    expect(within(reveal).getByText('agd_pat_SECRETvalue123')).toBeInTheDocument();
    expect(within(reveal).getByText('Copie agora: este valor não será exibido de novo.')).toBeInTheDocument();
    expect(within(reveal).getByRole('button', { name: /copiar/i })).toBeInTheDocument();
    const callsBefore = list.mock.calls.length;

    await user.click(within(reveal).getByRole('button', { name: 'Fechar' }));
    expect(screen.queryByRole('dialog', { name: 'Token gerado' })).not.toBeInTheDocument();
    expect(screen.queryByText('agd_pat_SECRETvalue123')).not.toBeInTheDocument();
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
    await user.click(within(row).getByRole('button', { name: /revogar/i }));

    const confirm = screen.getByRole('dialog', { name: 'Revogar token' });
    expect(
      within(confirm).getByText(
        'Revogar o token Claude Code - notebook? Clientes que usam este token perdem o acesso imediatamente.',
      ),
    ).toBeInTheDocument();
    await user.click(within(confirm).getByRole('button', { name: 'Revogar' }));
    expect(revoke).toHaveBeenCalledWith('t1');
    expect(await screen.findByText('Revogado')).toBeInTheDocument();
    expect(list.mock.calls.length).toBeGreaterThan(1);
  });

  it('cancels a revocation without calling the API', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([makeToken()]);
    const revoke = vi.spyOn(api, 'revokeToken');
    renderWithProviders(<TokensPage />);
    const row = (await screen.findByText('Claude Code - notebook')).closest('tr')!;
    await user.click(within(row).getByRole('button', { name: /revogar/i }));
    await user.click(within(screen.getByRole('dialog', { name: 'Revogar token' })).getByRole('button', { name: 'Cancelar' }));
    expect(revoke).not.toHaveBeenCalled();
    expect(screen.queryByRole('dialog', { name: 'Revogar token' })).not.toBeInTheDocument();
  });

  it('keeps the PAT section at #github-pat and saves a new token without rendering it', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    const save = vi.spyOn(api, 'saveGitHubPat').mockResolvedValue(PAT_CONFIGURED);
    renderWithProviders(<TokensPage />);

    expect(await screen.findByText('Não configurado')).toBeInTheDocument();
    expect(document.getElementById('github-pat')).toBeInTheDocument();
    const input = screen.getByLabelText('Token pessoal do GitHub');
    // Password managers ignore autocomplete="off"; a neutral name and new-password keep them away.
    expect(input).toHaveAttribute('autocomplete', 'new-password');
    expect(input).toHaveAttribute('name', 'github-pat');
    await user.type(input, 'ghp_secretValue');
    await user.click(screen.getByRole('button', { name: 'Salvar token' }));

    expect(save).toHaveBeenCalledWith({ token: 'ghp_secretValue' });
    await waitFor(() => expect(input).toHaveValue(''));
    expect(screen.queryByDisplayValue('ghp_secretValue')).not.toBeInTheDocument();
  });

  it('shows the stored PAT metadata and replaces the token', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.mocked(api.getGitHubPat).mockResolvedValue(PAT_CONFIGURED);
    const save = vi.spyOn(api, 'saveGitHubPat').mockResolvedValue(PAT_CONFIGURED);
    renderWithProviders(<TokensPage />);

    expect(await screen.findByText('Configurado')).toBeInTheDocument();
    expect(screen.getAllByText('Classic').length).toBeGreaterThan(0);
    expect(screen.getByText('octocat')).toBeInTheDocument();
    expect(screen.getByText('repo, read:user')).toBeInTheDocument();
    await user.type(screen.getByLabelText('Novo token pessoal do GitHub'), 'ghp_newSecret');
    await user.click(screen.getByRole('button', { name: 'Substituir token' }));

    expect(save).toHaveBeenCalledWith({ token: 'ghp_newSecret' });
  });

  it('removes the PAT after confirmation', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.mocked(api.getGitHubPat).mockResolvedValue(PAT_CONFIGURED);
    const remove = vi.spyOn(api, 'deleteGitHubPat').mockResolvedValue(undefined);
    renderWithProviders(<TokensPage />);

    await user.click(await screen.findByRole('button', { name: 'Remover token' }));
    const dialog = screen.getByRole('dialog', { name: 'Remover token pessoal do GitHub' });
    expect(
      within(dialog).getByText(
        'A criação de repositórios na sua conta pessoal deixa de funcionar até você cadastrar outro token.',
      ),
    ).toBeInTheDocument();
    await user.click(within(dialog).getByRole('button', { name: 'Remover' }));

    expect(remove).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByRole('dialog', { name: 'Remover token pessoal do GitHub' })).not.toBeInTheDocument(),
    );
  });

  it('shows an actionable error when the PAT is refused', async () => {
    vi.spyOn(api, 'listTokens').mockResolvedValue([]);
    vi.spyOn(api, 'saveGitHubPat').mockRejectedValue(
      apiError(422, {
        detail: "A Classic token needs the 'repo' and 'delete_repo' scopes.",
        code: 'github_pat_invalid',
      }),
    );
    renderWithProviders(<TokensPage />);

    await user.type(await screen.findByLabelText('Token pessoal do GitHub'), 'ghp_withoutRepo');
    await user.click(screen.getByRole('button', { name: 'Salvar token' }));

    expect(await screen.findByRole('alert')).toHaveTextContent(/needs the 'repo' and 'delete_repo' scopes/i);
  });
});
