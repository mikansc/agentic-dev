import { screen, waitFor } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeModel, makeModelUsage } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { CatalogModel } from '../../types/api';
import { ModelDeleteDialog } from './ModelDeleteDialog';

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

function renderDialog(model: CatalogModel = makeModel()) {
  const onClose = vi.fn();
  return { onClose, ...renderWithProviders(<ModelDeleteDialog model={model} onClose={onClose} />) };
}

const USAGES = [
  makeModelUsage({ agent_id: 'a1', agent_name: 'Dev' }),
  makeModelUsage({ project_id: 'p2', project_name: 'Beta', agent_id: 'a2', agent_name: 'Docs' }),
];

describe('ModelDeleteDialog', () => {
  afterEach(() => vi.restoreAllMocks());

  it('asks for a plain confirmation when unused and sends no title', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    const remove = vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
    const { client, onClose } = renderDialog();
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    await user.click(await screen.findByRole('button', { name: 'Excluir' }));

    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    expect(remove).toHaveBeenCalledWith('m1', undefined);
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    for (const queryKey of [['models'], ['agents'], ['pipeline'], ['boardPipeline'], ['cardChain'], ['appSettings']]) {
      expect(invalidate).toHaveBeenCalledWith({ queryKey });
    }
  });

  it('offers no deletion until the usage is known', () => {
    vi.spyOn(api, 'getModelUsage').mockReturnValue(new Promise(() => {}));
    renderDialog();
    expect(screen.getByText('Carregando…')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
  });

  it('shows who is affected and enables deletion only with the exact title', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
    const remove = vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
    const { onClose } = renderDialog();

    const input = await screen.findByLabelText('Digite o título do modelo para confirmar');
    expect(screen.getByText(/afeta 2 agentes em 2 projetos/)).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['Alpha: Dev', 'Beta: Docs']);

    const submit = screen.getByRole('button', { name: 'Excluir definitivamente' });
    expect(submit).toBeDisabled();
    await user.type(input, 'sonnet');
    expect(submit).toBeDisabled();
    await user.type(input, '{Enter}');
    expect(remove).not.toHaveBeenCalled();

    await user.clear(input);
    await user.type(input, 'Sonnet');
    expect(submit).toBeEnabled();
    await user.click(submit);

    expect(remove).toHaveBeenCalledWith('m1', 'Sonnet');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('says agents go back to the default model when they use it as primary', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
    renderDialog();

    expect(
      await screen.findByText(
        'A exclusão afeta 2 agentes em 2 projetos: eles voltam ao modelo padrão e têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
  });

  it('requires the title for a model used only as fallback and says the fallback is cleared', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([
      makeModelUsage({
          project_id: null,
          project_name: null,
          agent_id: 'g1',
          agent_name: 'GlobalBackup',
          role: 'fallback',
      }),
      makeModelUsage({ agent_id: 'a1', agent_name: 'Backup', role: 'fallback' }),
    ]);
    const remove = vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
    renderDialog(makeModel({ usage_count: 2 }));

    const input = await screen.findByLabelText('Digite o título do modelo para confirmar');
    expect(
      screen.getByText(
        'A exclusão afeta 2 agentes em 1 projeto e globais: eles ficam sem modelo de fallback e têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
    expect(screen.queryByText(/voltam ao modelo padrão/)).not.toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual([
      'Globais: GlobalBackup (fallback)',
      'Alpha: Backup (fallback)',
    ]);
    expect(screen.queryByRole('button', { name: 'Excluir' })).not.toBeInTheDocument();

    await user.type(input, 'Sonnet');
    await user.click(screen.getByRole('button', { name: 'Excluir definitivamente' }));
    expect(remove).toHaveBeenCalledWith('m1', 'Sonnet');
  });

  it('describes both effects when some agents use the model as primary and others as fallback', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([
      makeModelUsage({ agent_id: 'a1', agent_name: 'Dev' }),
      makeModelUsage({ agent_id: 'a2', agent_name: 'Backup', role: 'fallback' }),
    ]);
    renderDialog();

    expect(
      await screen.findByText(
        'A exclusão afeta 2 agentes em 1 projeto: quem o usa como modelo principal volta ao modelo padrão, ' +
          'quem o usa como fallback fica sem modelo de fallback, e todos têm a versão incrementada.',
      ),
    ).toBeInTheDocument();
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['Alpha: Dev, Backup (fallback)']);
  });

  it('decides by the API, not by a stale usage_count', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
    renderDialog(makeModel({ usage_count: 0 }));
    expect(await screen.findByLabelText('Digite o título do modelo para confirmar')).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Excluir' })).not.toBeInTheDocument();
  });

  it('switches to typing the title when a usage came up after the confirmation opened', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    const remove = vi
      .spyOn(api, 'deleteModel')
      .mockRejectedValueOnce(apiError(409, { detail: 'Model is used by agents', code: 'model_in_use', usages: USAGES }))
      .mockResolvedValueOnce(undefined);
    const { onClose } = renderDialog();

    await user.click(await screen.findByRole('button', { name: 'Excluir' }));

    const input = await screen.findByLabelText('Digite o título do modelo para confirmar');
    expect(input).toHaveFocus();
    expect(screen.getByRole('alert')).toHaveTextContent('passou a ser usado por agentes');
    expect(screen.getAllByRole('listitem').map((item) => item.textContent)).toEqual(['Alpha: Dev', 'Beta: Docs']);
    expect(screen.queryByRole('button', { name: 'Excluir' })).not.toBeInTheDocument();
    expect(onClose).not.toHaveBeenCalled();

    await user.type(input, 'Sonnet');
    await user.click(screen.getByRole('button', { name: 'Excluir definitivamente' }));
    expect(remove).toHaveBeenLastCalledWith('m1', 'Sonnet');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });

  it('explains a title the API refused and keeps the dialog open', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue(USAGES);
    vi.spyOn(api, 'deleteModel').mockRejectedValue(
      apiError(422, { detail: 'Confirmation does not match', code: 'validation_error', errors: [] }),
    );
    const { onClose } = renderDialog();

    await user.type(await screen.findByLabelText('Digite o título do modelo para confirmar'), 'Sonnet');
    await user.click(screen.getByRole('button', { name: 'Excluir definitivamente' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('não coincide com o título atual');
    expect(onClose).not.toHaveBeenCalled();
  });

  it('shows any other failure of the deletion', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    vi.spyOn(api, 'deleteModel').mockRejectedValue(new Error('offline'));
    renderDialog();
    await user.click(await screen.findByRole('button', { name: 'Excluir' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
    expect(screen.getByRole('button', { name: 'Excluir' })).toBeEnabled();
  });

  it('offers no deletion when the usage cannot be read', async () => {
    vi.spyOn(api, 'getModelUsage').mockRejectedValue(new Error('offline'));
    renderDialog();
    expect(await screen.findByRole('alert')).toHaveTextContent('offline');
    expect(screen.queryByRole('button', { name: /excluir/i })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Cancelar' })).toBeInTheDocument();
  });

  it('reads the usage again each time it opens', async () => {
    const usage = vi.spyOn(api, 'getModelUsage').mockResolvedValueOnce([]).mockResolvedValueOnce(USAGES);
    const { client, unmount } = renderDialog();
    await screen.findByRole('button', { name: 'Excluir' });
    unmount();

    renderWithProviders(<ModelDeleteDialog model={makeModel()} onClose={() => {}} />, client);
    expect(await screen.findByLabelText('Digite o título do modelo para confirmar')).toBeInTheDocument();
    expect(usage).toHaveBeenCalledTimes(2);
  });

  it('requires typed title confirmation when used_in_settings is true even with zero agent usages', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    const remove = vi.spyOn(api, 'deleteModel').mockResolvedValue(undefined);
    const { client, onClose } = renderDialog(makeModel({ used_in_settings: true }));
    const invalidate = vi.spyOn(client, 'invalidateQueries');

    const input = await screen.findByLabelText('Digite o título do modelo para confirmar');
    expect(screen.getByText(/Sem modelo padrão/)).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Excluir' })).not.toBeInTheDocument();

    const submit = screen.getByRole('button', { name: 'Excluir definitivamente' });
    expect(submit).toBeDisabled();
    await user.type(input, 'Sonnet');
    await user.click(submit);

    expect(remove).toHaveBeenCalledWith('m1', 'Sonnet');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
    expect(invalidate).toHaveBeenCalledWith({ queryKey: ['appSettings'] });
  });

  it('switches to title confirmation when 409 reports used_in_settings', async () => {
    vi.spyOn(api, 'getModelUsage').mockResolvedValue([]);
    const remove = vi
      .spyOn(api, 'deleteModel')
      .mockRejectedValueOnce(
        apiError(409, {
          detail: 'Model is used in settings',
          code: 'model_in_use',
          usages: [],
          used_in_settings: true,
        }),
      )
      .mockResolvedValueOnce(undefined);
    const { onClose } = renderDialog();

    await user.click(await screen.findByRole('button', { name: 'Excluir' }));

    const input = await screen.findByLabelText('Digite o título do modelo para confirmar');
    expect(screen.getByRole('alert')).toHaveTextContent('passou a ser usado nas Configurações globais');
    expect(screen.getByText(/Sem modelo padrão/)).toBeInTheDocument();

    await user.type(input, 'Sonnet');
    await user.click(screen.getByRole('button', { name: 'Excluir definitivamente' }));
    expect(remove).toHaveBeenLastCalledWith('m1', 'Sonnet');
    await waitFor(() => expect(onClose).toHaveBeenCalled());
  });
});
