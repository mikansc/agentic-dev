import { act, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makePhaseConfig, renderWithProviders } from '../../test/utils';
import { lockedMessage, PhaseListEditor, STALE_MESSAGE } from './PhaseListEditor';

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', 'ERR_BAD_REQUEST', config, null, {
    status,
    statusText: '',
    headers: {},
    config,
    data,
  });
}

function setup(config = makePhaseConfig()) {
  vi.spyOn(api, 'getPhases').mockResolvedValue(config);
  const save = vi.spyOn(api, 'updatePhases').mockImplementation(async (_id, body) => ({
    ...config,
    version: body.version + 1,
    phases: body.phases.map((p, position) => ({
      key: p.key ?? `p_new${position}`,
      name: p.name,
      position,
      fixed: p.key === 'task_breakdown' || p.key === 'execution',
      agent_count: 0,
    })),
  }));
  const view = renderWithProviders(<PhaseListEditor projectId="p1" />);
  return { save, ...view };
}

const nameInput = (position: number) => screen.getByRole('textbox', { name: `Nome da fase ${position}` });

describe('PhaseListEditor', () => {
  it('adds, renames and removes phases and saves the whole list at once', async () => {
    const config = makePhaseConfig();
    config.phases[2]!.agent_count = 2;
    const { save } = setup(config);
    await screen.findByRole('list', { name: 'Lista de fases' });

    await userEvent.type(screen.getByRole('textbox', { name: 'Nome da nova fase' }), 'Revisão de Segurança');
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Posição da nova fase' }), 'Antes de Estudos Técnicos');
    await userEvent.click(screen.getByRole('button', { name: /adicionar fase/i }));

    await userEvent.clear(nameInput(1));
    await userEvent.type(nameInput(1), 'Descoberta');

    await userEvent.click(screen.getByRole('button', { name: 'Remover Decisões Técnicas' }));
    const dialog = screen.getByRole('dialog');
    expect(dialog).toHaveTextContent('Esta fase tem 2 agentes configurados');
    await userEvent.click(within(dialog).getByRole('button', { name: /remover/i }));

    await userEvent.click(screen.getByRole('button', { name: /salvar fases/i }));
    expect(save).toHaveBeenCalledWith('p1', {
      version: 0,
      phases: [
        { key: 'discovery', name: 'Descoberta' },
        { name: 'Revisão de Segurança' },
        { key: 'technical_studies', name: 'Estudos Técnicos' },
        { key: 'task_breakdown', name: 'Lista de Tarefas' },
        { key: 'execution', name: 'Execução' },
      ],
    });
  });

  it('lets the fixed phases be renamed but not removed', async () => {
    setup();
    await screen.findByRole('list', { name: 'Lista de fases' });
    expect(screen.queryByRole('button', { name: 'Remover Lista de Tarefas' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Remover Execução' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Remover Discovery' })).toBeInTheDocument();
    expect(nameInput(5)).toBeEnabled();
  });

  it('offers positions for a new phase only before Lista de Tarefas', async () => {
    setup();
    const select = await screen.findByRole('combobox', { name: 'Posição da nova fase' });
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Antes de Discovery',
      'Antes de Estudos Técnicos',
      'Antes de Decisões Técnicas',
      'Antes de Lista de Tarefas',
    ]);
  });

  it('blocks saving duplicate or empty names', async () => {
    const { save } = setup();
    await screen.findByRole('list', { name: 'Lista de fases' });
    await userEvent.clear(nameInput(2));
    await userEvent.type(nameInput(2), 'discovery ');
    expect(screen.getByText('Já existe uma fase com esse nome.')).toBeInTheDocument();
    await userEvent.clear(nameInput(3));
    expect(screen.getByText('Informe um nome.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /salvar fases/i })).toBeDisabled();
    expect(save).not.toHaveBeenCalled();
  });

  it('shows server validation errors on the row they refer to', async () => {
    const { save } = setup();
    save.mockRejectedValueOnce(
      apiError(422, { detail: 'Invalid', code: 'validation_error', errors: [{ loc: ['body', 'phases', 0, 'name'], msg: 'Nome reservado' }] }),
    );
    await screen.findByRole('list', { name: 'Lista de fases' });
    await userEvent.type(nameInput(1), '!');
    await userEvent.click(screen.getByRole('button', { name: /salvar fases/i }));
    expect(await screen.findByText('Nome reservado')).toBeInTheDocument();
  });

  it('warns when someone else saved the phases meanwhile', async () => {
    const { save } = setup();
    save.mockRejectedValueOnce(apiError(409, { detail: 'changed', code: 'phases_changed', version: 1 }));
    await screen.findByRole('list', { name: 'Lista de fases' });
    await userEvent.type(nameInput(1), '!');
    await userEvent.click(screen.getByRole('button', { name: /salvar fases/i }));
    expect(await screen.findByText(STALE_MESSAGE)).toBeInTheDocument();
  });

  it('keeps a dirty draft when the configuration changes elsewhere and offers to reload', async () => {
    const { client } = setup();
    await screen.findByRole('list', { name: 'Lista de fases' });
    await userEvent.type(nameInput(1), '!');

    act(() => client.setQueryData(queryKeys.phases('p1'), makePhaseConfig({ version: 3 })));
    expect(await screen.findByText(STALE_MESSAGE)).toBeInTheDocument();
    expect(nameInput(1)).toHaveValue('Discovery!');
    expect(screen.getByRole('button', { name: /salvar fases/i })).toBeDisabled();

    await userEvent.click(screen.getByRole('button', { name: 'Recarregar' }));
    expect(nameInput(1)).toHaveValue('Discovery');
    expect(screen.queryByText(STALE_MESSAGE)).not.toBeInTheDocument();
  });

  it('disables editing while deliveries are active', async () => {
    const { save } = setup(makePhaseConfig({ editable: false, active_deliveries: 2 }));
    expect(await screen.findByText('Arquive ou exclua as 2 entregas ativas para editar as fases.')).toBeInTheDocument();
    expect(nameInput(1)).toBeDisabled();
    expect(screen.getByRole('button', { name: 'Remover Discovery' })).toBeDisabled();
    expect(screen.getByRole('textbox', { name: 'Nome da nova fase' })).toBeDisabled();
    expect(screen.getByRole('button', { name: /adicionar fase/i })).toBeDisabled();
    expect(screen.getByRole('button', { name: /salvar fases/i })).toBeDisabled();
    expect(save).not.toHaveBeenCalled();
    expect(lockedMessage(1)).toBe('Arquive ou exclua a entrega ativa para editar as fases.');
  });

  it('unlocks when the configuration reloads without active deliveries', async () => {
    const { client } = setup(makePhaseConfig({ editable: false, active_deliveries: 1 }));
    await screen.findByText(lockedMessage(1));
    act(() => client.setQueryData(queryKeys.phases('p1'), makePhaseConfig()));
    await waitFor(() => expect(screen.queryByText(lockedMessage(1))).not.toBeInTheDocument());
    expect(nameInput(1)).toBeEnabled();
  });

  it('shows the lock when a delivery started before saving', async () => {
    const { save } = setup();
    save.mockRejectedValueOnce(apiError(409, { detail: 'locked', code: 'phases_locked', active_deliveries: 1 }));
    await screen.findByRole('list', { name: 'Lista de fases' });
    await userEvent.type(nameInput(1), '!');
    // The reload after the 409 sees the new delivery too.
    vi.mocked(api.getPhases).mockResolvedValue(makePhaseConfig({ editable: false, active_deliveries: 1 }));
    await userEvent.click(screen.getByRole('button', { name: /salvar fases/i }));
    expect(await screen.findByText(lockedMessage(1))).toBeInTheDocument();
    expect(nameInput(1)).toBeDisabled();
  });
});
