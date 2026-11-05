import { screen, within } from '@testing-library/react';
import { ModelsPage } from '../../pages/ModelsPage';
import { api } from '../../services/api';
import { makeMe, makeModel, renderWithProviders } from '../../test/utils';
import type { CatalogModel } from '../../types/api';

function renderPage(models: CatalogModel[], permissions: 'admin' | 'member' = 'admin') {
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: permissions === 'admin' ? ['settings.manage'] : [] }));
  vi.spyOn(api, 'listModels').mockResolvedValue(models);
  return renderWithProviders(<ModelsPage />);
}

describe('ModelsPage', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists title, identifier, harness and how many agents use each model', async () => {
    renderPage([makeModel({ usage_count: 3 })]);
    const row = (await screen.findByText('Sonnet')).closest('tr')!;
    expect(screen.getByRole('heading', { name: 'Modelos' })).toBeInTheDocument();
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual(['Sonnet', 'claude-sonnet-5', 'claude', '3']);
  });

  it('shows why the catalog failed to load', async () => {
    vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
    vi.spyOn(api, 'listModels').mockRejectedValue(new Error('offline'));
    renderWithProviders(<ModelsPage />);
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
  });

  it('guides an admin to the first model of an empty catalog', async () => {
    renderPage([]);
    expect(
      await screen.findByText(
        'Nenhum modelo cadastrado. Cadastre o primeiro modelo para disponibilizá-lo aos agentes de todos os projetos.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
  });

  it('tells a member that an admin registers the first model', async () => {
    renderPage([], 'member');
    expect(
      await screen.findByText('Nenhum modelo cadastrado. Um administrador precisa cadastrar o primeiro modelo.'),
    ).toBeInTheDocument();
  });

  it('tells a member the catalog is read-only and offers no action', async () => {
    renderPage([makeModel()], 'member');
    await screen.findByText('Sonnet');
    expect(screen.getByText('Somente administradores podem alterar o catálogo de modelos.')).toBeInTheDocument();
    expect(screen.queryByRole('button')).not.toBeInTheDocument();
  });
});
