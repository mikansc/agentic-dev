import { screen, waitFor } from '@testing-library/react';
import { api } from '../services/api';
import {
  makeAppSettings,
  makeGitHubOwnerList,
  makeRepoOptions,
  makeRepoTemplate,
  renderWithProviders,
  setupUser,
} from '../test/utils';
import { TemplatesPage } from './TemplatesPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings({ instance_name: 'Acme' }));
  vi.spyOn(api, 'listRepoTemplates').mockResolvedValue([
    makeRepoTemplate(),
    makeRepoTemplate({
      id: 't-service',
      name: 'serviço HTTP',
      description: 'Serviço com Docker e CI.',
      is_builtin: false,
    }),
  ]);
  vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(makeGitHubOwnerList());
  vi.spyOn(api, 'getGitHubRepoOptions').mockResolvedValue(makeRepoOptions());
});

afterEach(() => vi.restoreAllMocks());

function renderPage() {
  return renderWithProviders(<TemplatesPage />, { route: '/templates', path: '/templates' });
}

describe('TemplatesPage', () => {
  it('opens on the create tab and lists the catalog with the blank template selected by default', async () => {
    renderPage();

    expect(await screen.findByRole('tab', { name: 'Criar projeto' })).toHaveAttribute('aria-selected', 'true');
    const blank = await screen.findByRole('option', { name: /em branco/i });
    expect(blank).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('option', { name: /serviço HTTP/i })).toHaveAttribute('aria-selected', 'false');
    expect(screen.getByText('Padrão')).toBeInTheDocument();
  });

  it('shows the personal account with the PAT status and a link to configure it', async () => {
    renderPage();

    const personal = await screen.findByRole('radio', { name: /@alice/i });
    expect(personal).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText('PAT configurado')).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /configurar token pessoal/i })).toHaveAttribute(
      'href',
      '/settings/tokens#github-pat',
    );
  });

  it('lists the installed organizations and blocks the ones without creation permission', async () => {
    vi.spyOn(api, 'listGitHubOwners').mockResolvedValue(
      makeGitHubOwnerList({
        organizations: [
          { login: 'acme', avatar_url: null, repository_selection: 'all', can_create_repositories: true },
          { login: 'blocked', avatar_url: null, repository_selection: 'selected', can_create_repositories: false },
          { login: 'unknown', avatar_url: null, repository_selection: null, can_create_repositories: null },
        ],
      }),
    );
    renderPage();

    const blocked = await screen.findByRole('radio', { name: /@blocked/i });
    expect(blocked).toBeDisabled();
    expect(screen.getByText('Sem permissão de criação')).toBeInTheDocument();

    const unknown = screen.getByRole('radio', { name: /@unknown/i });
    expect(unknown).toBeEnabled();
    expect(screen.getByText('Permissão de criação desconhecida')).toBeInTheDocument();

    expect(screen.getByRole('radio', { name: /@acme/i })).toBeEnabled();
  });

  it('lets the owner be switched to an organization', async () => {
    renderPage();

    await user.click(await screen.findByRole('radio', { name: /@acme/i }));
    expect(screen.getByRole('radio', { name: /@acme/i })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByRole('radio', { name: /@alice/i })).toHaveAttribute('aria-checked', 'false');
  });

  it('keeps the management tab as a placeholder for the next card', async () => {
    renderPage();

    await user.click(await screen.findByRole('tab', { name: 'Gerenciar templates' }));
    expect(screen.getByText(/será disponibilizada em seguida/i)).toBeInTheDocument();
  });

  it('sets the tab title', async () => {
    renderPage();
    await waitFor(() => expect(document.title).toBe('Templates · Acme'));
  });
});
