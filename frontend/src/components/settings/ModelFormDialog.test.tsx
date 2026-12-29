import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeModel, makeModelUsage, makeProviderProfile } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CatalogModel, CatalogModelUsage } from '../../types/api';
import { DEFAULT_HARNESSES } from './modelRules';
import { ModelFormDialog } from './ModelFormDialog';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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

function renderForm(model: CatalogModel | null = null) {
  const onClose = vi.fn();
  return { onClose, ...renderWithProviders(<ModelFormDialog model={model} onClose={onClose} />) };
}

async function retype(label: string, value: string) {
  const input = screen.getByLabelText(label);
  await user.clear(input);
  await user.type(input, value);
}

const save = () => user.click(screen.getByRole('button', { name: 'Salvar' }));

describe('ModelFormDialog', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listHarnesses').mockResolvedValue(DEFAULT_HARNESSES);
    vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([
      makeProviderProfile({ name: 'OpenRouter', provider: 'anthropic' }),
      makeProviderProfile({ id: 'pp2', name: 'GLM', provider: 'anthropic' }),
      makeProviderProfile({ id: 'pp3', name: 'Gemini Cloud', provider: 'gemini', base_url: null }),
    ]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('enables harness selection when registering and disables it when editing', async () => {
    const { unmount } = renderForm();
    const createHarness = screen.getByLabelText('Tipo de execução') as HTMLSelectElement;
    expect(createHarness).toBeEnabled();
    expect(createHarness).toHaveValue('claude');
    await waitFor(() =>
      expect(Array.from(createHarness.options).map((o) => o.text)).toEqual([
        'CLI Claude + Plataforma',
        'CLI Antigravity (agy)',
        'CLI Codex (codex)',
        'Exclusivo da Plataforma (API)',
      ]),
    );
    expect(screen.getByText(DEFAULT_HARNESSES[0]!.description)).toBeInTheDocument();
    unmount();

    const { unmount: unmountClaude } = renderForm(makeModel());
    expect(screen.getByLabelText('Tipo de execução')).toBeDisabled();
    expect(screen.getByLabelText('Tipo de execução')).toHaveValue('claude');
    expect(screen.getByText('O tipo de execução é fixado na criação e não pode ser alterado.')).toBeInTheDocument();
    unmountClaude();

    renderForm(makeModel({ harness: 'litellm', provider_profile_id: 'pp3', provider_profile_name: 'Gemini Cloud' }));
    expect(screen.getByLabelText('Tipo de execução')).toBeDisabled();
    expect(screen.getByLabelText('Tipo de execução')).toHaveValue('litellm');
  });

  it('registers a model with the claude harness, trimming its values', async () => {
    const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
    const { client, onClose } = renderForm();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await user.type(screen.getByLabelText('Título'), ' Sonnet ');
    await user.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5 ');
    await save();

    expect(create).toHaveBeenCalledWith({
      title: 'Sonnet',
      identifier: 'claude-sonnet-5',
      harness: 'claude',
      instructor_mode: 'auto',
    });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    for (const queryKey of [['models'], ['agents'], ['pipeline'], ['boardPipeline'], ['cardChain']]) {
      expect(invalidate).toHaveBeenCalledWith({ queryKey });
    }
  });

  it('points out the invalid fields instead of sending them', async () => {
    const create = vi.spyOn(api, 'createModel');
    renderForm();
    await user.type(screen.getByLabelText('Identificador do modelo'), '-x');
    await save();

    expect(create).not.toHaveBeenCalled();
    expect(screen.getByText('Informe o título.')).toBeInTheDocument();
    expect(screen.getByText('Não comece com "-".')).toBeInTheDocument();
    expect(screen.getByLabelText('Identificador do modelo')).toHaveAttribute('aria-invalid', 'true');
  });

  it('saves a new title with no confirmation and without the identifier or the harness', async () => {
    const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel({ title: 'Rápido' }));
    const { onClose } = renderForm(makeModel({ usage_count: 4 }));

    await retype('Título', 'Rápido');
    await save();

    expect(update).toHaveBeenCalledWith('m1', { title: 'Rápido' });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(screen.getAllByRole('dialog')).toHaveLength(1);
  });

  it('has nothing to save until a value changes', async () => {
    renderForm(makeModel());
    expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled();
    await retype('Título', 'Rápido');
    expect(screen.getByRole('button', { name: 'Salvar' })).toBeEnabled();
  });

  it('keeps the title of a model imported out of format editable', async () => {
    const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
    renderForm(makeModel({ title: 'sonnet legado', identifier: 'sonnet legado' }));

    await retype('Título', 'Legado');
    await save();

    expect(update).toHaveBeenCalledWith('m1', { title: 'Legado' });
  });

  it('shows a repeated title on its field and clears it once the title changes', async () => {
    vi.spyOn(api, 'updateModel').mockRejectedValue(apiError(409, { detail: 'Model title already in use', code: 'conflict' }));
    const { onClose } = renderForm(makeModel());

    await retype('Título', 'Opus');
    await save();

    expect(await screen.findByText('Já existe um modelo com este título.')).toBeInTheDocument();
    expect(screen.getByLabelText('Título')).toHaveAttribute('aria-invalid', 'true');
    expect(onClose).not.toHaveBeenCalled();

    await user.type(screen.getByLabelText('Título'), '2');
    expect(screen.queryByText('Já existe um modelo com este título.')).not.toBeInTheDocument();
  });

  it('shows a repeated identifier on its field', async () => {
    vi.spyOn(api, 'createModel').mockRejectedValue(
      apiError(409, { detail: 'Model identifier already in use', code: 'conflict' }),
    );
    renderForm();
    await user.type(screen.getByLabelText('Título'), 'Sonnet');
    await user.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5');
    await save();
    expect(await screen.findByText('Já existe um modelo deste tipo de execução com este identificador.')).toBeInTheDocument();
  });

  it('shows any other failure as an alert', async () => {
    vi.spyOn(api, 'updateModel').mockRejectedValue(new Error('offline'));
    renderForm(makeModel());
    await retype('Título', 'Rápido');
    await save();
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
  });

  describe('effort levels', () => {
    const effortCheckboxes = () =>
      within(screen.getByRole('group', { name: 'Níveis de esforço' })).getAllByRole('checkbox');

    it('shows the registry levels in order and sends the ticked ones', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      renderForm();

      expect(effortCheckboxes().map((checkbox) => checkbox.closest('label')?.textContent)).toEqual([
        'low',
        'medium',
        'high',
        'xhigh',
        'max',
      ]);

      await user.click(screen.getByRole('checkbox', { name: 'high' }));
      await user.click(screen.getByRole('checkbox', { name: 'low' }));
      await user.type(screen.getByLabelText('Título'), 'Sonnet');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'Sonnet',
        identifier: 'claude-sonnet-5',
        harness: 'claude',
        instructor_mode: 'auto',
        available_efforts: ['low', 'high'],
      });
    });

    it('starts from the saved levels and removes one on PATCH without asking for usage', async () => {
      const usage = vi.spyOn(api, 'getModelUsage');
      const update = vi
        .spyOn(api, 'updateModel')
        .mockResolvedValue(makeModel({ available_efforts: ['low'] }));
      const { onClose } = renderForm(makeModel({ available_efforts: ['low', 'high'] }));

      expect(screen.getByRole('checkbox', { name: 'low' })).toBeChecked();
      expect(screen.getByRole('checkbox', { name: 'high' })).toBeChecked();
      expect(screen.getByRole('checkbox', { name: 'medium' })).not.toBeChecked();

      await user.click(screen.getByRole('checkbox', { name: 'high' }));
      await save();

      expect(update).toHaveBeenCalledWith('m1', { available_efforts: ['low'] });
      expect(usage).not.toHaveBeenCalled();
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('hides the field for litellm and for a CLI without declared levels', async () => {
      const { unmount } = renderForm(
        makeModel({ harness: 'litellm', provider_profile_id: 'pp3', provider_profile_name: 'Gemini Cloud' }),
      );
      expect(screen.queryByRole('group', { name: 'Níveis de esforço' })).not.toBeInTheDocument();
      unmount();

      vi.spyOn(api, 'listHarnesses').mockResolvedValue([
        DEFAULT_HARNESSES[0]!,
        { ...DEFAULT_HARNESSES[1]!, effort_levels: [] },
        DEFAULT_HARNESSES[3]!,
      ]);
      renderForm();
      await user.selectOptions(await screen.findByLabelText('Tipo de execução'), 'agy');
      expect(screen.queryByRole('group', { name: 'Níveis de esforço' })).not.toBeInTheDocument();
    });

    it('discards the levels the new harness does not declare when the harness changes on creation', async () => {
      vi.spyOn(api, 'listHarnesses').mockResolvedValue([
        DEFAULT_HARNESSES[0]!,
        { ...DEFAULT_HARNESSES[1]!, effort_levels: ['high'] },
        DEFAULT_HARNESSES[3]!,
      ]);
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel({ harness: 'agy' }));
      renderForm();

      await user.click(await screen.findByRole('checkbox', { name: 'low' }));
      await user.click(screen.getByRole('checkbox', { name: 'high' }));
      await user.selectOptions(screen.getByLabelText('Tipo de execução'), 'agy');

      expect(screen.queryByRole('checkbox', { name: 'low' })).not.toBeInTheDocument();
      expect(screen.getByRole('checkbox', { name: 'high' })).toBeChecked();

      await user.type(screen.getByLabelText('Título'), 'Gemini 4 Neon');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'gemini-4-neon');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'Gemini 4 Neon',
        identifier: 'gemini-4-neon',
        harness: 'agy',
        instructor_mode: 'auto',
        available_efforts: ['high'],
      });
    });

    it('keeps the dialog open and reports how many agents were adjusted', async () => {
      vi.spyOn(api, 'updateModel').mockResolvedValue(
        makeModel({ available_efforts: ['low'], adjusted_agents: 2 }),
      );
      const { onClose } = renderForm(makeModel({ available_efforts: ['low', 'high'] }));

      await user.click(screen.getByRole('checkbox', { name: 'high' }));
      await save();

      expect(
        await screen.findByText(
          '2 agentes usavam níveis de esforço removidos (no modelo principal ou de fallback) e tiveram o esforço limpo.',
        ),
      ).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Salvar' })).not.toBeInTheDocument();
      expect(onClose).not.toHaveBeenCalled();

      const closeButtons = screen.getAllByRole('button', { name: 'Fechar' });
      await user.click(closeButtons[closeButtons.length - 1]!);
      expect(onClose).toHaveBeenCalled();
    });

    it('shows an invalid level reported by the API on the efforts field', async () => {
      vi.spyOn(api, 'createModel').mockRejectedValue(
        apiError(422, {
          detail: 'Unsupported effort level',
          errors: [{ loc: ['body', 'available_efforts'], msg: 'unsupported effort level: ultra' }],
        }),
      );
      renderForm();

      await user.click(screen.getByRole('checkbox', { name: 'low' }));
      await user.type(screen.getByLabelText('Título'), 'Sonnet');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5');
      await save();

      expect(await screen.findByText('Nível de esforço inválido: ultra.')).toBeInTheDocument();
      expect(screen.getByRole('group', { name: 'Níveis de esforço' })).toHaveAttribute('aria-invalid', 'true');
    });
  });

  describe('changing the identifier', () => {
    const USAGES = [
      makeModelUsage({ agent_id: 'a1', agent_name: 'Dev' }),
      makeModelUsage({ agent_id: 'a2', agent_name: 'QA' }),
      makeModelUsage({ project_id: 'p2', project_name: 'Beta', agent_id: 'a3', agent_name: 'Docs' }),
    ];
    const impactDialog = () => screen.findByRole('dialog', { name: 'Alterar o identificador de "Sonnet"' });

    it('does not ask for the usage when only the title changes', async () => {
      const usage = vi.spyOn(api, 'getModelUsage');
      vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
      const { onClose } = renderForm(makeModel({ usage_count: 2 }));

      await retype('Título', 'Rápido');
      await save();

      await waitFor(() => expect(onClose).toHaveBeenCalled());
      expect(usage).not.toHaveBeenCalled();
    });

    it('shows the agents and projects affected and saves only after the confirmation', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
      const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
      const { onClose } = renderForm(makeModel());

      await retype('Título', 'Rápido');
      await retype('Identificador do modelo', 'claude-opus-5');
      await save();

      const dialog = within(await impactDialog());
      expect(dialog.getByText('Esta alteração afeta 3 agentes em 2 projetos.')).toBeInTheDocument();
      expect(dialog.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['Alpha: Dev, QA', 'Beta: Docs']);
      expect(dialog.queryByRole('textbox')).not.toBeInTheDocument();
      expect(update).not.toHaveBeenCalled();

      await user.click(dialog.getByRole('button', { name: 'Confirmar alteração' }));
      expect(update).toHaveBeenCalledTimes(1);
      expect(update).toHaveBeenCalledWith('m1', { title: 'Rápido', identifier: 'claude-opus-5' });
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('saves with no modal when the API reports no usage, even with a stale usage_count', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
      const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
      const { onClose } = renderForm(makeModel({ usage_count: 5 }));

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();

      await waitFor(() => expect(onClose).toHaveBeenCalled());
      expect(update).toHaveBeenCalledWith('m1', { identifier: 'claude-opus-5' });
      expect(screen.getAllByRole('dialog')).toHaveLength(1);
    });

    it('asks the API even when the list says the model is unused', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
      const update = vi.spyOn(api, 'updateModel');
      renderForm(makeModel({ usage_count: 0 }));

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();

      await impactDialog();
      expect(update).not.toHaveBeenCalled();
    });

    it('goes back to the form with what was typed, keeping the focus in it, when cancelled', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
      const update = vi.spyOn(api, 'updateModel');
      renderForm(makeModel());

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();
      await user.click(within(await impactDialog()).getByRole('button', { name: 'Cancelar' }));

      expect(screen.getAllByRole('dialog')).toHaveLength(1);
      expect(screen.getByLabelText('Identificador do modelo')).toHaveValue('claude-opus-5');
      expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement);
      expect(update).not.toHaveBeenCalled();
    });

    it('closes the modal and shows a conflict of the save on the form', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
      vi.spyOn(api, 'updateModel').mockRejectedValue(
        apiError(409, { detail: 'Model identifier already in use', code: 'conflict' }),
      );
      const { onClose } = renderForm(makeModel());

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();
      await user.click(within(await impactDialog()).getByRole('button', { name: 'Confirmar alteração' }));

      expect(await screen.findByText('Já existe um modelo deste tipo de execução com este identificador.')).toBeInTheDocument();
      expect(screen.getAllByRole('dialog')).toHaveLength(1);
      expect(screen.getByRole('dialog')).toContainElement(document.activeElement as HTMLElement);
      expect(onClose).not.toHaveBeenCalled();
    });

    it('saves nothing when the usage cannot be read', async () => {
      vi.spyOn(api, 'getModelUsage').mockRejectedValue(new Error('offline'));
      const update = vi.spyOn(api, 'updateModel');
      renderForm(makeModel());

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();

      expect(await screen.findByRole('alert')).toHaveTextContent('offline');
      expect(update).not.toHaveBeenCalled();
    });

    it('does not submit twice while the usage is being read', async () => {
      let answer: (usages: CatalogModelUsage[]) => void = () => {};
      const usage = vi.spyOn(api, 'getModelUsage').mockReturnValue(new Promise((resolve) => (answer = resolve)));
      renderForm(makeModel());

      await retype('Identificador do modelo', 'claude-opus-5');
      await save();
      expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled();
      await user.type(screen.getByLabelText('Identificador do modelo'), '{Enter}');
      expect(usage).toHaveBeenCalledTimes(1);

      answer(USAGES);
      await impactDialog();
    });
  });

  describe('provider profile, prices and the tool use warning', () => {
    const priced = makeModel({
      provider_profile_id: 'pp1',
      provider_profile_name: 'OpenRouter',
      input_price_per_mtok: '3.500000',
      output_price_per_mtok: '15.000000',
    });

    it('shows the tool use / MCP warning, and it does not stop the save', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      const { onClose } = renderForm();
      expect(screen.getByRole('status')).toHaveTextContent('tool use e MCP');

      await user.type(screen.getByLabelText('Título'), 'GPT-5');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await save();

      expect(create).toHaveBeenCalled();
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('registers openai/gpt-5 with a profile and both prices', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      renderForm();
      await user.type(screen.getByLabelText('Título'), 'GPT-5');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await user.selectOptions(screen.getByLabelText('Perfil de provedor'), await screen.findByRole('option', { name: 'OpenRouter' }));
      await user.type(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'), '1.25');
      await user.type(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'), '10');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'GPT-5',
        identifier: 'openai/gpt-5',
        harness: 'claude',
        instructor_mode: 'auto',
        provider_profile_id: 'pp1',
        input_price_per_mtok: '1.25',
        output_price_per_mtok: '10',
      });
    });

    it('refuses a single price or a negative one without calling the API', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      renderForm();
      await user.type(screen.getByLabelText('Título'), 'GPT-5');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await user.type(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'), '1');
      await save();
      expect(await screen.findByText('Informe os dois preços ou nenhum.')).toBeInTheDocument();

      await user.type(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'), '-2');
      expect(await screen.findByText('Os preços não podem ser negativos.')).toBeInTheDocument();
      await save();
      expect(create).not.toHaveBeenCalled();
    });

    it('starts from the saved profile and prices and has nothing to save', async () => {
      renderForm(priced);
      expect(screen.getByLabelText('Perfil de provedor')).toHaveValue('pp1');
      expect(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)')).toHaveValue('3.5');
      expect(screen.getByLabelText('Preço de saída (USD por 1M de tokens)')).toHaveValue('15');
      expect(screen.getByRole('button', { name: 'Salvar' })).toBeDisabled();
    });

    it('clears the profile and the prices with null, asking the impact only for the profile', async () => {
      vi.spyOn(api, 'getModelUsage').mockResolvedValue([makeModelUsage()]);
      const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
      renderForm(priced);
      await user.selectOptions(screen.getByLabelText('Perfil de provedor'), '');
      await user.clear(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'));
      await user.clear(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'));
      await save();

      await user.click(await screen.findByRole('button', { name: 'Confirmar alteração' }));
      expect(update).toHaveBeenCalledWith('m1', {
        provider_profile_id: null,
        input_price_per_mtok: null,
        output_price_per_mtok: null,
      });
    });

    it('saves a price change with no confirmation', async () => {
      const usage = vi.spyOn(api, 'getModelUsage');
      const update = vi.spyOn(api, 'updateModel').mockResolvedValue(makeModel());
      const { onClose } = renderForm(priced);
      await retype('Preço de saída (USD por 1M de tokens)', '20');
      await save();

      await waitFor(() => expect(onClose).toHaveBeenCalled());
      expect(usage).not.toHaveBeenCalled();
      expect(update).toHaveBeenCalledWith('m1', { input_price_per_mtok: '3.5', output_price_per_mtok: '20' });
    });

    it('shows a profile that no longer exists on its field', async () => {
      vi.spyOn(api, 'createModel').mockRejectedValue(
        apiError(422, { detail: 'Provider profile not found', errors: [{ loc: ['body', 'provider_profile_id'], msg: 'provider profile not found' }] }),
      );
      renderForm();
      await user.type(screen.getByLabelText('Título'), 'GPT-5');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await user.selectOptions(screen.getByLabelText('Perfil de provedor'), await screen.findByRole('option', { name: 'GLM' }));
      await save();
      expect(await screen.findByText('O perfil de provedor não existe mais. Escolha outro.')).toBeInTheDocument();
    });

    it('filters non-Anthropic profiles on claude, requires a profile on litellm and saves instructor_mode', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel({ harness: 'litellm' }));
      renderForm();

      await screen.findByRole('option', { name: 'OpenRouter' });
      expect(screen.getByRole('option', { name: 'Nenhum (login do próprio CLI)' })).toBeInTheDocument();
      expect(screen.queryByRole('option', { name: 'Gemini Cloud' })).not.toBeInTheDocument();

      await user.selectOptions(screen.getByLabelText('Tipo de execução'), 'litellm');
      expect(screen.queryByRole('option', { name: 'Nenhum (login do próprio CLI)' })).not.toBeInTheDocument();
      expect(screen.getByRole('option', { name: 'Gemini Cloud' })).toBeInTheDocument();

      await user.type(screen.getByLabelText('Título'), 'Gemini Flash');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'gemini-2.5-flash');
      await save();
      expect(create).not.toHaveBeenCalled();
      expect(screen.getByText('Selecione um perfil de provedor.')).toBeInTheDocument();

      await user.selectOptions(screen.getByLabelText('Perfil de provedor'), 'pp3');
      await user.selectOptions(screen.getByLabelText('Modo de extração estruturada'), 'json');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'Gemini Flash',
        identifier: 'gemini-2.5-flash',
        harness: 'litellm',
        instructor_mode: 'json',
        provider_profile_id: 'pp3',
      });
    });

    it('updates instructor_mode without asking for usage impact and shows 409 model_used_in_settings on profile', async () => {
      const usage = vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
      const update = vi
        .spyOn(api, 'updateModel')
        .mockResolvedValueOnce(makeModel({ instructor_mode: 'md_json' }))
        .mockRejectedValueOnce(
          apiError(409, { detail: 'Model used in settings', code: 'model_used_in_settings' }),
        );
      const { unmount } = renderForm(priced);

      await user.selectOptions(screen.getByLabelText('Modo de extração estruturada'), 'md_json');
      await save();
      expect(usage).not.toHaveBeenCalled();
      expect(update).toHaveBeenCalledWith('m1', { instructor_mode: 'md_json' });
      unmount();

      renderForm(priced);
      await user.selectOptions(screen.getByLabelText('Perfil de provedor'), '');
      await save();
      expect(
        await screen.findByText(
          'Este modelo está selecionado como padrão nas Configurações da instância e não pode ficar sem perfil de provedor.',
        ),
      ).toBeInTheDocument();
    });

    it('hides profile select and structured mode for agy, clears previous selections and sends auto default', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel({ harness: 'agy' }));
      const { onClose } = renderForm();

      await user.selectOptions(
        screen.getByLabelText('Perfil de provedor'),
        await screen.findByRole('option', { name: 'OpenRouter' }),
      );
      await user.selectOptions(screen.getByLabelText('Modo de extração estruturada'), 'json');

      await user.selectOptions(screen.getByLabelText('Tipo de execução'), 'agy');
      expect(screen.getByText(DEFAULT_HARNESSES[1]!.description)).toBeInTheDocument();
      expect(screen.queryByLabelText('Perfil de provedor')).not.toBeInTheDocument();
      expect(screen.getByText('Este harness usa exclusivamente o login local da CLI.')).toBeInTheDocument();
      expect(screen.queryByLabelText('Modo de extração estruturada')).not.toBeInTheDocument();

      await user.type(screen.getByLabelText('Título'), 'Gemini 4 Neon');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'gemini-4-neon');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'Gemini 4 Neon',
        identifier: 'gemini-4-neon',
        harness: 'agy',
        instructor_mode: 'auto',
      });
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('populates harness select and description dynamically from GET /harnesses', async () => {
      vi.spyOn(api, 'listHarnesses').mockResolvedValue([
        {
          ...DEFAULT_HARNESSES[1]!,
          label: 'Antigravity Dinâmico',
          description: 'Descrição dinâmica vinda da API.',
        },
        ...DEFAULT_HARNESSES.filter((h) => h.id !== 'agy'),
      ]);
      renderForm();

      const select = screen.getByLabelText('Tipo de execução') as HTMLSelectElement;
      await screen.findByRole('option', { name: 'Antigravity Dinâmico' });
      expect(select.options[0]!.text).toBe('Antigravity Dinâmico');

      await user.selectOptions(select, 'agy');
      expect(screen.getByText('Descrição dinâmica vinda da API.')).toBeInTheDocument();
    });

    it('registers a Codex model: no profile, no structured extraction, levels in the Codex order', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel({ harness: 'codex' }));
      const { onClose } = renderForm();

      await user.selectOptions(screen.getByLabelText('Tipo de execução'), 'codex');
      expect(screen.getByText(DEFAULT_HARNESSES[2]!.description)).toBeInTheDocument();
      expect(screen.queryByLabelText('Perfil de provedor')).not.toBeInTheDocument();
      expect(screen.queryByLabelText('Modo de extração estruturada')).not.toBeInTheDocument();

      const levels = within(screen.getByRole('group', { name: 'Níveis de esforço' })).getAllByRole('checkbox');
      expect(levels.map((box) => (box as HTMLInputElement).labels?.[0]?.textContent)).toEqual([
        'none (sem raciocínio)',
        'minimal',
        'low',
        'medium',
        'high',
        'xhigh',
      ]);
      expect(screen.queryByRole('checkbox', { name: 'max' })).not.toBeInTheDocument();

      await user.click(screen.getByRole('checkbox', { name: 'high' }));
      await user.click(screen.getByRole('checkbox', { name: 'none (sem raciocínio)' }));
      await user.type(screen.getByLabelText('Título'), 'GPT-5 Codex');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'gpt-5-codex');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'GPT-5 Codex',
        identifier: 'gpt-5-codex',
        harness: 'codex',
        instructor_mode: 'auto',
        available_efforts: ['none', 'high'],
      });
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('drops a Claude-only level (max) when switching the type to Codex and keeps the type read-only on edit', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel({ harness: 'codex' }));
      const { unmount } = renderForm();
      await user.click(await screen.findByRole('checkbox', { name: 'max' }));
      await user.click(screen.getByRole('checkbox', { name: 'low' }));
      await user.selectOptions(screen.getByLabelText('Tipo de execução'), 'codex');
      expect(screen.getByRole('checkbox', { name: 'low' })).toBeChecked();
      expect(screen.queryByRole('checkbox', { name: 'max' })).not.toBeInTheDocument();
      await user.type(screen.getByLabelText('Título'), 'GPT-5 Codex');
      await user.type(screen.getByLabelText('Identificador do modelo'), 'gpt-5-codex');
      await save();
      expect(create).toHaveBeenCalledWith(expect.objectContaining({ harness: 'codex', available_efforts: ['low'] }));
      unmount();

      renderForm(makeModel({ harness: 'codex', available_efforts: ['none'] }));
      expect(screen.getByLabelText('Tipo de execução')).toBeDisabled();
      expect(screen.getByLabelText('Tipo de execução')).toHaveValue('codex');
      expect(screen.queryByLabelText('Perfil de provedor')).not.toBeInTheDocument();
      expect(screen.getByRole('checkbox', { name: 'none (sem raciocínio)' })).toBeChecked();
    });
  });
});
