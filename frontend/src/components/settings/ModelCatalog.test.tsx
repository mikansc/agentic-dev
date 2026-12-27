import { act, screen, waitFor, within } from '@testing-library/react';
import { queryKeys } from '../../hooks/useWebSocket';
import { ModelsPage } from '../../pages/ModelsPage';
import { api } from '../../services/api';
import { makeAppSettings, makeMe, makeModel, makeProviderProfile } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CatalogModel } from '../../types/api';
import { DEFAULT_HARNESSES } from './modelRules';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
});

function renderPage(models: CatalogModel[], permissions: 'admin' | 'member' = 'admin') {
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: permissions === 'admin' ? ['settings.manage'] : [] }));
  vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
  vi.spyOn(api, 'listModels').mockResolvedValue(models);
  vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([makeProviderProfile()]);
  return renderWithProviders(<ModelsPage />);
}

describe('ModelsPage', () => {
  afterEach(() => vi.restoreAllMocks());

  it('lists title, identifier, harness, extraction mode and how many agents use each model', async () => {
    renderPage([makeModel({ usage_count: 3, instructor_mode: undefined })], 'member');
    const row = (await screen.findByText('Sonnet')).closest('tr')!;
    expect(screen.getByRole('heading', { name: 'Modelos' })).toBeInTheDocument();
    expect(within(row).getAllByRole('cell').map((c) => c.textContent)).toEqual([
      'Sonnet',
      'claude-sonnet-5',
      'CLI Claude + Plataforma',
      'auto',
      '—',
      '—',
      '—',
      '3',
    ]);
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

  it('lets an admin register the first model of an empty catalog', async () => {
    renderPage([]);
    await user.click(await screen.findByRole('button', { name: 'Novo modelo' }));
    expect(screen.getByRole('dialog', { name: 'Novo modelo' })).toBeInTheDocument();
  });

  it('opens the edit form of a model and refreshes the list after saving', async () => {
    vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel({ title: 'Rápido' }));
    renderPage([makeModel()]);
    await user.click(await screen.findByRole('button', { name: 'Editar Sonnet' }));

    const title = within(screen.getByRole('dialog', { name: 'Editar "Sonnet"' })).getByLabelText('Título');
    await user.clear(title);
    await user.type(title, 'Rápido');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.listModels).toHaveBeenCalledTimes(2);
  });

  it('deletes a model from its row and refreshes the list', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
    renderPage([makeModel()]);
    await user.click(await screen.findByRole('button', { name: 'Excluir Sonnet' }));

    const dialog = screen.getByRole('dialog', { name: 'Excluir "Sonnet"' });
    await user.click(await within(dialog).findByRole('button', { name: 'Excluir' }));

    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
    expect(api.listModels).toHaveBeenCalledTimes(2);
  });

  it('never reads the usage for a member, who has no access to it', async () => {
    const usage = vi.spyOn(api, 'getModelUsage');
    renderPage([makeModel({ usage_count: 2 })], 'member');
    await screen.findByText('Sonnet');
    expect(usage).not.toHaveBeenCalled();
  });

  it('shows the profile name and the prices of a linked model', async () => {
    renderPage([
      makeModel({
        id: 'm2',
        title: 'GPT-5',
        identifier: 'openai/gpt-5',
        instructor_mode: 'tools',
        provider_profile_id: 'pp1',
        provider_profile_name: 'GLM',
        input_price_per_mtok: '1.250000',
        output_price_per_mtok: '10.000000',
      }),
    ]);
    const row = (await screen.findByText('GPT-5')).closest('tr')!;
    expect(within(row).getAllByRole('cell').slice(0, 8).map((c) => c.textContent)).toEqual([
      'GPT-5',
      'openai/gpt-5',
      'CLI Claude + Plataforma',
      'tools',
      '—',
      'GLM',
      '1.25 / 10',
      '0',
    ]);
    expect(row).not.toHaveTextContent('openrouter.ai');
  });

  it('shows the raw effort levels in registry order, or a dash without levels', async () => {
    renderPage([
      makeModel({ id: 'm1', title: 'Sonnet', available_efforts: ['max', 'low'] }),
      makeModel({ id: 'm2', title: 'Flash', identifier: 'gemini-2.5-flash', harness: 'litellm' }),
    ]);

    const sonnet = (await screen.findByText('Sonnet')).closest('tr')!;
    const flash = screen.getByText('Flash').closest('tr')!;
    expect(within(sonnet).getAllByRole('cell')[4]).toHaveTextContent('low, max');
    expect(within(flash).getAllByRole('cell')[4]).toHaveTextContent('—');
    expect(screen.getByRole('columnheader', { name: 'Esforços' })).toBeInTheDocument();
  });

  it('shows the profile and prices to a member, without asking for the profiles list', async () => {
    const profiles = vi.spyOn(api, 'listProviderProfiles');
    renderPage([makeModel({ provider_profile_id: 'pp1', provider_profile_name: 'GLM', input_price_per_mtok: '3', output_price_per_mtok: '15' })], 'member');
    const row = (await screen.findByText('Sonnet')).closest('tr')!;
    expect(row).toHaveTextContent('GLM');
    expect(row).toHaveTextContent('3 / 15');
    expect(profiles).not.toHaveBeenCalled();
  });

  it('registers a model with a profile from the catalog and refreshes the list', async () => {
    const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
    renderPage([]);
    await user.click(await screen.findByRole('button', { name: /Novo modelo/ }));
    const dialog = screen.getByRole('dialog', { name: 'Novo modelo' });
    expect(within(dialog).getByRole('status')).toBeInTheDocument();
    await user.type(within(dialog).getByLabelText('Título'), 'GPT-5');
    await user.type(within(dialog).getByLabelText('Identificador do modelo'), 'openai/gpt-5');
    await user.selectOptions(within(dialog).getByLabelText('Perfil de provedor'), await within(dialog).findByRole('option', { name: 'GLM' }));
    await user.click(within(dialog).getByRole('button', { name: 'Salvar' }));
    await waitFor(() => expect(create).toHaveBeenCalledWith(expect.objectContaining({ identifier: 'openai/gpt-5', provider_profile_id: 'pp1' })));
    await waitFor(() => expect(api.listModels).toHaveBeenCalledTimes(2));
  });

  it('shows Testar only on models with a provider profile and displays probe metrics or error alert', async () => {
    const probe = vi
      .spyOn(api, 'testStructuredOutput')
      .mockResolvedValueOnce({
        ok: true,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'json',
        latency_ms: 420,
        input_tokens: 88,
        output_tokens: 16,
        error: null,
      })
      .mockResolvedValueOnce({
        ok: false,
        provider: 'gemini',
        model_identifier: 'gemini-2.5-flash',
        effective_mode: 'json',
        latency_ms: 210,
        input_tokens: 0,
        output_tokens: 0,
        error: 'Credencial inválida',
      });

    renderPage([
      makeModel({ id: 'm1', title: 'Sem Perfil', provider_profile_id: null }),
      makeModel({
        id: 'm-agy',
        title: 'Gemini Agy',
        identifier: 'gemini-4-neon',
        harness: 'agy',
        provider_profile_id: 'pp1',
      }),
      makeModel({
        id: 'm2',
        title: 'Gemini Flash',
        identifier: 'gemini-2.5-flash',
        harness: 'litellm',
        instructor_mode: 'auto',
        provider_profile_id: 'pp1',
        provider_profile_name: 'Gemini Cloud',
      }),
    ]);

    const testBtn = await screen.findByRole('button', { name: 'Testar Gemini Flash' });
    expect(screen.queryByRole('button', { name: 'Testar Sem Perfil' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Testar Gemini Agy' })).not.toBeInTheDocument();
    expect(screen.getByText('CLI Antigravity (agy)')).toBeInTheDocument();

    await user.click(testBtn);
    expect(probe).toHaveBeenCalledWith('m2');
    const status = await screen.findByRole('status');
    expect(status).toHaveTextContent('✔ Extração validada');
    expect(status).toHaveTextContent('json');
    expect(status).toHaveTextContent('88 / 16');
    expect(status).toHaveTextContent('420 ms');

    await user.click(testBtn);
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('✖ Credencial inválida');
    expect(alert).toHaveTextContent('210 ms');
  });

  describe('busca', () => {
    const catalog = () => [
      makeModel({ id: 'm1', title: 'Sonnet', identifier: 'claude-sonnet-5' }),
      makeModel({ id: 'm2', title: 'Opus Principal', identifier: 'claude-opus-5-5' }),
      makeModel({ id: 'm3', title: 'Rápido', identifier: 'gemini-2.5-flash' }),
    ];
    const allTitles = ['Sonnet', 'Opus Principal', 'Rápido'];

    function visibleTitles(): (string | null)[] {
      const table = screen.queryByRole('table');
      if (!table) return [];
      return within(table)
        .getAllByRole('row')
        .slice(1)
        .map((row) => within(row).getAllByRole('cell')[0]?.textContent ?? null);
    }

    async function renderCatalog(models = catalog(), permissions: 'admin' | 'member' = 'admin') {
      const result = renderPage(models, permissions);
      const search = await screen.findByRole('searchbox', { name: 'Buscar modelos' });
      return { ...result, search };
    }

    it('shows the search placeholder', async () => {
      const { search } = await renderCatalog();
      expect(search).toHaveAttribute('placeholder', 'Buscar por título…');
    });

    it('filters by title as the user types', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'sonn');
      expect(visibleTitles()).toEqual(['Sonnet']);
      await user.clear(search);
      await user.type(search, 'opus');
      expect(visibleTitles()).toEqual(['Opus Principal']);
    });

    it('ignores case', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'SONNET');
      expect(visibleTitles()).toEqual(['Sonnet']);
    });

    it('ignores accents', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'rapido');
      expect(visibleTitles()).toEqual(['Rápido']);
    });

    it('restores the list when the term is cleared or Esc is pressed', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'sonn');
      await user.clear(search);
      expect(visibleTitles()).toEqual(allTitles);

      await user.type(search, 'sonn{Escape}');
      expect(search).toHaveValue('');
      expect(visibleTitles()).toEqual(allTitles);
    });

    it('filters in memory without new requests', async () => {
      const { search } = await renderCatalog();
      await user.type(search, 'sonn');
      expect(api.listModels).toHaveBeenCalledTimes(1);
    });

    it('shows every model when the term is only spaces', async () => {
      const { search } = await renderCatalog();
      await user.type(search, '   ');
      expect(visibleTitles()).toEqual(allTitles);
    });

    it('explains when nothing matches and keeps the field visible', async () => {
      const { search } = await renderCatalog();
      await user.type(search, '  xyz123  ');
      expect(screen.getByRole('status')).toHaveTextContent(/^Nenhum modelo encontrado para "xyz123"$/);
      expect(visibleTitles()).toEqual([]);
      expect(screen.queryByRole('table')).not.toBeInTheDocument();
      expect(screen.getByRole('searchbox', { name: 'Buscar modelos' })).toHaveValue('  xyz123  ');

      await user.clear(search);
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
      expect(visibleTitles()).toEqual(allTitles);
    });

    it('clears the filter when the catalog empties, so a later model is not hidden', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['settings.manage'] }));
      vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
      vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([makeProviderProfile()]);
      const models = vi
        .spyOn(api, 'listModels')
        .mockResolvedValueOnce([makeModel({ id: 'm1', title: 'Sonnet', identifier: 'claude-sonnet-5' })])
        .mockResolvedValue([]);
      vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
      vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
      const { client } = renderWithProviders(<ModelsPage />);

      await user.type(await screen.findByRole('searchbox', { name: 'Buscar modelos' }), 'sonn');
      await user.click(screen.getByRole('button', { name: 'Excluir Sonnet' }));
      const dialog = screen.getByRole('dialog', { name: 'Excluir "Sonnet"' });
      await user.click(await within(dialog).findByRole('button', { name: 'Excluir' }));
      expect(await screen.findByText(/Nenhum modelo cadastrado/)).toBeInTheDocument();

      models.mockResolvedValue([makeModel({ id: 'm2', title: 'GPT-5', identifier: 'openai/gpt-5' })]);
      await act(async () => {
        await client.invalidateQueries({ queryKey: queryKeys.models });
      });

      const restored = await screen.findByRole('searchbox', { name: 'Buscar modelos' });
      await waitFor(() => expect(restored).toHaveValue(''));
      expect(visibleTitles()).toEqual(['GPT-5']);
    });

    it('clears an active filter after creating a model, showing the new model', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ permissions: ['settings.manage'] }));
      vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
      vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([makeProviderProfile()]);
      vi.spyOn(api, 'listModels')
        .mockResolvedValueOnce(catalog())
        .mockResolvedValueOnce([...catalog(), makeModel({ id: 'm4', title: 'GPT-5', identifier: 'openai/gpt-5' })]);
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(
        makeModel({ id: 'm4', title: 'GPT-5', identifier: 'openai/gpt-5' }),
      );
      renderWithProviders(<ModelsPage />);

      const search = await screen.findByRole('searchbox', { name: 'Buscar modelos' });
      await user.type(search, 'sonn');
      expect(visibleTitles()).toEqual(['Sonnet']);

      await user.click(screen.getByRole('button', { name: 'Novo modelo' }));
      const dialog = screen.getByRole('dialog', { name: 'Novo modelo' });
      await user.type(within(dialog).getByLabelText('Título'), 'GPT-5');
      await user.type(within(dialog).getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await user.selectOptions(
        within(dialog).getByLabelText('Perfil de provedor'),
        await within(dialog).findByRole('option', { name: 'GLM' }),
      );
      await user.click(within(dialog).getByRole('button', { name: 'Salvar' }));

      await waitFor(() => expect(create).toHaveBeenCalled());
      await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument());
      const restored = screen.getByRole('searchbox', { name: 'Buscar modelos' });
      await waitFor(() => expect(restored).toHaveValue(''));
      expect(visibleTitles()).toEqual([...allTitles, 'GPT-5']);
      expect(screen.queryByRole('status')).not.toBeInTheDocument();
    });

    it('hides the search when the catalog is empty', async () => {
      renderPage([]);
      expect(await screen.findByText(/Nenhum modelo cadastrado/)).toBeInTheDocument();
      expect(screen.queryByRole('searchbox')).not.toBeInTheDocument();
    });

    it('offers the search to a member, who can only read the catalog', async () => {
      const { search } = await renderCatalog(catalog(), 'member');
      expect(search).toBeInTheDocument();
      expect(screen.queryByRole('button')).not.toBeInTheDocument();
      await user.type(search, 'sonn');
      expect(visibleTitles()).toEqual(['Sonnet']);
    });
  });
});
