import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../services/api';
import { makeMe } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import type { AuditEvent, User } from '../types/api';
import { UsersPage } from './UsersPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

function makeUser(overrides: Partial<User> = {}): User {
  return {
    id: 'u2',
    email: 'dev@example.com',
    github_login: 'dev',
    name: 'Dev',
    avatar_url: null,
    role: 'member',
    status: 'active',
    is_root: false,
    invited_by: { id: 'u1', email: 'alice@example.com', github_login: 'alice' },
    created_at: '2026-10-26T00:00:00Z',
    last_login_at: null,
    ...overrides,
  };
}

const ROOT = makeUser({ id: 'root', email: 'root@example.com', github_login: 'root', role: 'admin', is_root: true });
const ME = makeUser({ id: 'u1', email: 'alice@example.com', github_login: 'alice', role: 'admin' });
const PENDING = makeUser({ id: 'u3', email: 'new@example.com', github_login: null, name: null, status: 'pending' });
const DISABLED = makeUser({ id: 'u4', email: 'gone@example.com', github_login: 'gone', status: 'disabled' });

function conflict() {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('409', 'ERR_BAD_REQUEST', config, null, {
    status: 409,
    statusText: 'Conflict',
    headers: {},
    config,
    data: { detail: 'A user with this email already exists', code: 'conflict', field: 'email' },
  });
}

describe('UsersPage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ id: 'u1', github_login: 'alice', permissions: ['users.manage'] }));
    vi.spyOn(api, 'getSettings').mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, 'listUsers').mockResolvedValue([ROOT, ME, makeUser(), PENDING, DISABLED]);
  });
  afterEach(() => vi.restoreAllMocks());

  const row = async (email: string) => within(await screen.findByRole('row', { name: email }));

  it('lists users with status and who registered them', async () => {
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    const dev = await row('dev@example.com');
    expect(dev.getByText('Ativo')).toBeInTheDocument();
    expect(dev.getByText('alice')).toBeInTheDocument();
    expect((await row('new@example.com')).getByText('Pendente')).toBeInTheDocument();
    expect((await row('root@example.com')).getByText('root')).toBeInTheDocument();
  });

  it('registers a user by email and role', async () => {
    const create = vi.spyOn(api, 'createUser').mockResolvedValue(PENDING);
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    await user.type(await screen.findByLabelText('Email do GitHub'), 'new@example.com');
    const role = screen.getByLabelText('Papel');
    expect(role.tagName).toBe('SELECT');
    expect(within(role).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'Membro',
      'Administrador',
    ]);
    await user.selectOptions(role, 'admin');
    await user.click(screen.getByRole('button', { name: /Cadastrar$/ }));
    expect(create).toHaveBeenCalledWith({ email: 'new@example.com', role: 'admin' });
    expect(screen.getByText(/O sistema não envia email/)).toBeInTheDocument();
  });

  it('explains a duplicate email', async () => {
    vi.spyOn(api, 'createUser').mockRejectedValue(conflict());
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    await user.type(await screen.findByLabelText('Email do GitHub'), 'dev@example.com');
    await user.click(screen.getByRole('button', { name: /Cadastrar$/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Já existe um usuário com este email.');
  });

  it('protects the root and the current user', async () => {
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    const root = await row('root@example.com');
    expect(root.queryByRole('combobox')).not.toBeInTheDocument();
    expect(root.queryByRole('button', { name: 'Desativar' })).not.toBeInTheDocument();
    expect((await row('alice@example.com')).queryByRole('button', { name: 'Desativar' })).not.toBeInTheDocument();
    expect((await row('dev@example.com')).getByRole('button', { name: 'Desativar' })).toBeInTheDocument();
  });

  it('lets only pending users have their email fixed', async () => {
    const update = vi.spyOn(api, 'updateUser').mockResolvedValue(PENDING);
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    expect((await row('dev@example.com')).queryByRole('button', { name: /Corrigir email/ })).not.toBeInTheDocument();
    await user.click((await row('new@example.com')).getByRole('button', { name: /Corrigir email/ }));
    const input = screen.getByLabelText('Novo email');
    await user.clear(input);
    await user.type(input, 'fixed@example.com');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));
    expect(update).toHaveBeenCalledWith('u3', { email: 'fixed@example.com' });
  });

  it('changes roles', async () => {
    const update = vi.spyOn(api, 'updateUser').mockResolvedValue(makeUser({ role: 'admin' }));
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    await user.selectOptions((await row('dev@example.com')).getByRole('combobox'), 'admin');
    expect(update).toHaveBeenCalledWith('u2', { role: 'admin' });
  });

  it('confirms before disabling, and reactivates', async () => {
    const deactivate = vi.spyOn(api, 'deactivateUser').mockResolvedValue(makeUser({ status: 'disabled' }));
    const reactivate = vi.spyOn(api, 'reactivateUser').mockResolvedValue(makeUser());
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    await user.click((await row('dev@example.com')).getByRole('button', { name: 'Desativar' }));
    expect(screen.getByText(/tokens de acesso dela são revogados/)).toBeInTheDocument();
    const dialog = screen.getByText('Desativar usuário').closest('div')!.parentElement!;
    await user.click(within(dialog).getAllByRole('button', { name: 'Desativar' }).at(-1)!);
    await waitFor(() => expect(deactivate).toHaveBeenCalled());
    await user.click((await row('gone@example.com')).getByRole('button', { name: 'Reativar' }));
    expect(reactivate).toHaveBeenCalled();
  });

  it('shows the audit trail', async () => {
    const events: AuditEvent[] = [
      {
        id: 'e1',
        created_at: '2026-10-26T10:00:00Z',
        type: 'login_refused',
        actor: null,
        target: null,
        github_login: 'stranger',
        reason: 'email_not_authorized',
        details: {},
      },
      {
        id: 'e2',
        created_at: '2026-10-26T09:00:00Z',
        type: 'role_changed',
        actor: { id: 'u1', email: 'alice@example.com', github_login: 'alice' },
        target: { id: 'u2', email: 'dev@example.com', github_login: 'dev' },
        github_login: null,
        reason: null,
        details: { from: 'member', to: 'admin' },
      },
    ];
    vi.spyOn(api, 'listAuditEvents').mockResolvedValue({ items: events, next_offset: null });
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    await user.click(await screen.findByRole('tab', { name: 'Auditoria' }));
    const table = within(await screen.findByRole('table', { name: 'Auditoria' }));
    expect(table.getByText('Login recusado')).toBeInTheDocument();
    expect(table.getByText(/@stranger — Seu email do GitHub não está autorizado/)).toBeInTheDocument();
    expect(table.getByText('Alterou papel')).toBeInTheDocument();
    expect(table.getByText('Administrador')).toBeInTheDocument();
  });

  it('refuses members', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    renderWithProviders(<UsersPage />, { route: '/settings/users' });
    expect(await screen.findByRole('alert')).toHaveTextContent('Apenas administradores');
    expect(api.listUsers).not.toHaveBeenCalled();
  });
});
