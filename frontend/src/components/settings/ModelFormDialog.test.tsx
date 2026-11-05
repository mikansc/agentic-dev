import { screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { api } from '../../services/api';
import { makeModel, renderWithProviders } from '../../test/utils';
import type { CatalogModel } from '../../types/api';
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
});
