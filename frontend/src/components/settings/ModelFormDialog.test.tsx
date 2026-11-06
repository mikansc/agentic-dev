import { screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeModel, makeModelUsage, makeProviderProfile, renderWithProviders } from '../../test/utils';
import type { CatalogModel, CatalogModelUsage } from '../../types/api';
import { ModelFormDialog } from './ModelFormDialog';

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
  await userEvent.clear(input);
  await userEvent.type(input, value);
}

const save = () => userEvent.click(screen.getByRole('button', { name: 'Salvar' }));

describe('ModelFormDialog', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProviderProfiles').mockResolvedValue([
      makeProviderProfile({ name: 'OpenRouter' }),
      makeProviderProfile({ id: 'pp2', name: 'GLM' }),
    ]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('shows the harness disabled with claude when registering and when editing', () => {
    const { unmount } = renderForm();
    expect(screen.getByLabelText('Comando do harness')).toBeDisabled();
    expect(screen.getByLabelText('Comando do harness')).toHaveValue('claude');
    unmount();

    renderForm(makeModel());
    expect(screen.getByLabelText('Comando do harness')).toBeDisabled();
    expect(screen.getByLabelText('Comando do harness')).toHaveValue('claude');
  });

  it('registers a model with the claude harness, trimming its values', async () => {
    const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
    const { client, onClose } = renderForm();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await userEvent.type(screen.getByLabelText('Título'), ' Sonnet ');
    await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5 ');
    await save();

    expect(create).toHaveBeenCalledWith({ title: 'Sonnet', identifier: 'claude-sonnet-5', harness: 'claude' });
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    for (const queryKey of [['models'], ['agents'], ['pipeline'], ['boardPipeline'], ['cardChain']]) {
      expect(invalidate).toHaveBeenCalledWith({ queryKey });
    }
  });

  it('points out the invalid fields instead of sending them', async () => {
    const create = vi.spyOn(api, 'createModel');
    renderForm();
    await userEvent.type(screen.getByLabelText('Identificador do modelo'), '-x');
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

    await userEvent.type(screen.getByLabelText('Título'), '2');
    expect(screen.queryByText('Já existe um modelo com este título.')).not.toBeInTheDocument();
  });

  it('shows a repeated identifier on its field', async () => {
    vi.spyOn(api, 'createModel').mockRejectedValue(
      apiError(409, { detail: 'Model identifier already in use', code: 'conflict' }),
    );
    renderForm();
    await userEvent.type(screen.getByLabelText('Título'), 'Sonnet');
    await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'claude-sonnet-5');
    await save();
    expect(await screen.findByText('Já existe um modelo com este identificador.')).toBeInTheDocument();
  });

  it('shows any other failure as an alert', async () => {
    vi.spyOn(api, 'updateModel').mockRejectedValue(new Error('offline'));
    renderForm(makeModel());
    await retype('Título', 'Rápido');
    await save();
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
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

      await userEvent.click(dialog.getByRole('button', { name: 'Confirmar alteração' }));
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
      await userEvent.click(within(await impactDialog()).getByRole('button', { name: 'Cancelar' }));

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
      await userEvent.click(within(await impactDialog()).getByRole('button', { name: 'Confirmar alteração' }));

      expect(await screen.findByText('Já existe um modelo com este identificador.')).toBeInTheDocument();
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
      await userEvent.type(screen.getByLabelText('Identificador do modelo'), '{Enter}');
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
      expect(screen.getByRole('note')).toHaveTextContent('tool use e MCP');

      await userEvent.type(screen.getByLabelText('Título'), 'GPT-5');
      await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await save();

      expect(create).toHaveBeenCalled();
      await waitFor(() => expect(onClose).toHaveBeenCalled());
    });

    it('registers openai/gpt-5 with a profile and both prices', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      renderForm();
      await userEvent.type(screen.getByLabelText('Título'), 'GPT-5');
      await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await userEvent.selectOptions(screen.getByLabelText('Perfil de provedor'), await screen.findByRole('option', { name: 'OpenRouter' }));
      await userEvent.type(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'), '1.25');
      await userEvent.type(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'), '10');
      await save();

      expect(create).toHaveBeenCalledWith({
        title: 'GPT-5',
        identifier: 'openai/gpt-5',
        harness: 'claude',
        provider_profile_id: 'pp1',
        input_price_per_mtok: '1.25',
        output_price_per_mtok: '10',
      });
    });

    it('refuses a single price or a negative one without calling the API', async () => {
      const create = vi.spyOn(api, 'createModel').mockResolvedValue(makeModel());
      renderForm();
      await userEvent.type(screen.getByLabelText('Título'), 'GPT-5');
      await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await userEvent.type(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'), '1');
      await save();
      expect(await screen.findByText('Informe os dois preços ou nenhum.')).toBeInTheDocument();

      await userEvent.type(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'), '-2');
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
      await userEvent.selectOptions(screen.getByLabelText('Perfil de provedor'), '');
      await userEvent.clear(screen.getByLabelText('Preço de entrada (USD por 1M de tokens)'));
      await userEvent.clear(screen.getByLabelText('Preço de saída (USD por 1M de tokens)'));
      await save();

      await userEvent.click(await screen.findByRole('button', { name: 'Confirmar alteração' }));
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
      await userEvent.type(screen.getByLabelText('Título'), 'GPT-5');
      await userEvent.type(screen.getByLabelText('Identificador do modelo'), 'openai/gpt-5');
      await userEvent.selectOptions(screen.getByLabelText('Perfil de provedor'), await screen.findByRole('option', { name: 'GLM' }));
      await save();
      expect(await screen.findByText('O perfil de provedor não existe mais. Escolha outro.')).toBeInTheDocument();
    });
  });
});
