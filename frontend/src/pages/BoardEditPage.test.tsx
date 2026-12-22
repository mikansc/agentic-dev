import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { PR_WRITER_OFFER } from '../components/boards/handoff';
import { api } from '../services/api';
import { makeAgent, makeAppSettings, makeBoard, makeBoardColumns, makeProjectRepository } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { AgentDetail, BoardColumns } from '../types/api';
import { BoardEditPage } from './BoardEditPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
});

const main = makeBoard();
const spec = makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false });

const render = (prefix = 'SPEC') =>
  renderWithProviders(withProject(<BoardEditPage />), {
    route: `/projects/p1/settings/boards/${prefix}`,
    path: '/projects/:projectId/settings/boards/:prefix',
  });
const columnNames = () =>
  [...screen.getByRole('list', { name: 'Colunas do quadro' }).children].map((li) => li.querySelector('strong')!.textContent);

describe('BoardEditPage (feature 026)', () => {
  let columns: BoardColumns;
  beforeEach(() => {
    columns = makeBoardColumns([{}, { active_cards: 3 }]);
    vi.spyOn(api, 'listBoards').mockResolvedValue([main, spec]);
    vi.spyOn(api, 'getBoardColumns').mockImplementation(async () => columns);
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listAgents').mockResolvedValue([makeAgent({ id: 'dev', name: 'Dev' })]);
    vi.spyOn(api, 'putBoardColumns').mockImplementation(async (_id, body) => {
      columns = {
        columns_version: columns.columns_version + 1,
        columns: body.columns.map((c, i) => ({
          key: c.key ?? `c_0000000${i}`,
          name: c.name,
          description: c.description,
          role: i === 0 ? 'initial' : i === body.columns.length - 1 ? 'final' : 'free',
          auto_advance: c.auto_advance,
          handoff_produces: c.handoff_produces,
          handoff_consumes: c.handoff_consumes,
          active_cards: 0,
        })),
      };
      return columns;
    });
  });

  it('announces the loading state while the boards load', () => {
    vi.spyOn(api, 'listBoards').mockReturnValue(new Promise(() => {}));
    render();

    expect(screen.getByText('Carregando quadro…')).toHaveAttribute('role', 'status');
  });

  it('edits title and description in place: saved on blur, Esc undoes', async () => {
    const update = vi.spyOn(api, 'updateBoard').mockResolvedValue({ ...spec, name: 'Speckit flow' });
    render();
    const title = await screen.findByLabelText('Título');
    expect(screen.getByLabelText('Prefixo SPEC')).toBeInTheDocument();
    await user.clear(title);
    await user.type(title, 'Rascunho{Escape}');
    expect(title).toHaveValue('Speckit');
    await user.clear(title);
    await user.type(title, 'Speckit flow');
    await user.tab();
    expect(update).toHaveBeenCalledWith('b2', { name: 'Speckit flow' });
  });

  it('sets and clears the board default repository', async () => {
    const update = vi.spyOn(api, 'updateBoard').mockResolvedValue({ ...spec, default_repository_id: 'repo-1' });
    render();
    const select = await screen.findByLabelText('Repositório padrão');
    await user.selectOptions(select, 'repo-1');
    expect(update).toHaveBeenCalledWith('b2', { default_repository_id: 'repo-1' });

    update.mockResolvedValueOnce({ ...spec, default_repository_id: null });
    await user.selectOptions(select, '');
    expect(update).toHaveBeenCalledWith('b2', { default_repository_id: null });
  });

  it('shows the columns with Backlog and the final column fixed', async () => {
    render();
    await screen.findByRole('list', { name: 'Colunas do quadro' });
    expect(columnNames()).toEqual(['Backlog', 'To Do', 'Doing', 'Review', 'Staging', 'Production']);
    for (const key of ['backlog', 'production']) {
      const card = within(screen.getByTestId(`phase-card-${key}`));
      expect(card.getByRole('img', { name: 'Coluna fixa' })).toBeInTheDocument();
      expect(card.queryByRole('button', { name: /reordenar/i })).not.toBeInTheDocument();
      expect(card.queryByRole('button', { name: /mais ações/i })).not.toBeInTheDocument();
    }
  });

  it('adds a column before the final one, with auto-advance', async () => {
    render();
    await user.click(await screen.findByRole('button', { name: /adicionar coluna/i }));
    const dialog = screen.getByRole('dialog', { name: 'Adicionar coluna' });
    await user.type(within(dialog).getByLabelText('Título'), 'Spec review');
    await user.click(within(dialog).getByLabelText('Avançar automaticamente'));
    await user.click(within(dialog).getByRole('button', { name: 'Adicionar' }));
    await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
    expect(body.expected_version).toBe(0);
    expect(body.columns.at(-2)).toEqual({
      key: null,
      name: 'Spec review',
      description: null,
      auto_advance: true,
      handoff_produces: false,
      handoff_consumes: false,
    });
    expect(body.columns.at(-1)!.key).toBe('production');
  });

  it('blocks removing a column with active cards, saying how many', async () => {
    render();
    const todo = within(await screen.findByTestId('phase-card-todo'));
    await user.click(todo.getByRole('button', { name: 'Mais ações de To Do' }));
    await user.click(screen.getByRole('menuitem', { name: /remover/i }));
    expect(screen.getByRole('alert')).toHaveTextContent('Há 3 cards ativos nesta coluna. Mova-os antes de remover.');
    expect(api.putBoardColumns).not.toHaveBeenCalled();
  });

  it('removes a column without cards after confirming', async () => {
    render();
    const doing = within(await screen.findByTestId('phase-card-doing'));
    await user.click(doing.getByRole('button', { name: 'Mais ações de Doing' }));
    await user.click(screen.getByRole('menuitem', { name: /remover/i }));
    const dialog = screen.getByRole('dialog', { name: 'Remover a coluna "Doing"' });
    await user.click(within(dialog).getByRole('button', { name: /remover/i }));
    await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    expect(vi.mocked(api.putBoardColumns).mock.calls[0]![1].columns.map((c) => c.key)).not.toContain('doing');
  });

  it('returns the focus to the actions menu when the removal is cancelled', async () => {
    render();
    const doing = within(await screen.findByTestId('phase-card-doing'));
    const trigger = doing.getByRole('button', { name: 'Mais ações de Doing' });
    await user.click(trigger);
    await user.click(screen.getByRole('menuitem', { name: /remover/i }));
    const dialog = screen.getByRole('dialog', { name: 'Remover a coluna "Doing"' });
    await user.click(within(dialog).getByRole('button', { name: 'Cancelar' }));
    expect(trigger).toHaveFocus();
  });

  it('has no auto-advance switch on the final column, but has the handoff ones', async () => {
    render();
    const production = within(await screen.findByTestId('phase-card-production'));
    await user.click(production.getByRole('button', { name: 'Editar Production' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    expect(dialog.queryByLabelText('Avançar automaticamente')).not.toBeInTheDocument();
    expect(dialog.getByRole('checkbox', { name: 'Consome handoff' })).toBeEnabled();
    expect(dialog.getByRole('checkbox', { name: 'Produz handoff' })).toBeInTheDocument();
  });

  it('shows the saved handoff flags as icons on free and fixed column cards', async () => {
    columns = makeBoardColumns([{}, {}, { handoff_produces: true }, {}, {}, { handoff_consumes: true }]);
    render();
    const doing = within(await screen.findByTestId('phase-card-doing'));
    expect(doing.getByRole('img', { name: 'Produz handoff' })).toBeInTheDocument();
    expect(doing.queryByRole('img', { name: 'Consome handoff' })).not.toBeInTheDocument();
    const production = within(screen.getByTestId('phase-card-production'));
    expect(production.getByRole('img', { name: 'Consome handoff' })).toBeInTheDocument();
    expect(production.queryByRole('img', { name: 'Produz handoff' })).not.toBeInTheDocument();
    const todo = within(screen.getByTestId('phase-card-todo'));
    expect(todo.queryByRole('img', { name: /handoff/ })).not.toBeInTheDocument();
  });

  describe('handoff in the column modal (AD-94)', () => {
    const editDoing = async () => {
      const doing = within(await screen.findByTestId('phase-card-doing'));
      await user.click(doing.getByRole('button', { name: 'Editar Doing' }));
      return within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    };

    it('saves produces of a column with agents on Salvar', async () => {
      vi.mocked(api.getBoardPipeline).mockResolvedValue({ columns: { doing: [{ agent_id: 'dev', chain_previous: false }] } });
      render();
      const dialog = await editDoing();
      await user.click(dialog.getByRole('checkbox', { name: 'Produz handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
      const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
      expect(body.columns.find((c) => c.key === 'doing')).toMatchObject({ handoff_produces: true, handoff_consumes: false });
    });

    it('shows the produces icon on the card after Salvar with Produz marked', async () => {
      vi.mocked(api.getBoardPipeline).mockResolvedValue({ columns: { doing: [{ agent_id: 'dev', chain_previous: false }] } });
      render();
      const dialog = await editDoing();
      const doing = within(screen.getByTestId('phase-card-doing'));
      expect(doing.queryByRole('img', { name: 'Produz handoff' })).not.toBeInTheDocument();
      await user.click(dialog.getByRole('checkbox', { name: 'Produz handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Salvar' }));
      expect(await doing.findByRole('img', { name: 'Produz handoff' })).toHaveAttribute('title', 'Produz handoff');
      expect(doing.queryByRole('img', { name: 'Consome handoff' })).not.toBeInTheDocument();
    });

    it('opens with the saved flags and keeps them when only the title changes', async () => {
      columns = makeBoardColumns([{}, {}, { handoff_consumes: true }]);
      render();
      const dialog = await editDoing();
      expect(dialog.getByRole('checkbox', { name: 'Consome handoff' })).toBeChecked();
      await user.type(dialog.getByLabelText('Título'), ' 2');
      await user.click(dialog.getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
      const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
      expect(body.columns.find((c) => c.key === 'doing')).toMatchObject({ name: 'Doing 2', handoff_consumes: true });
    });

    it('saves nothing when consumes is marked and the modal is cancelled', async () => {
      render();
      const dialog = await editDoing();
      await user.click(dialog.getByRole('checkbox', { name: 'Consome handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Cancelar' }));
      expect(screen.queryByRole('dialog', { name: 'Editar coluna' })).not.toBeInTheDocument();
      expect(api.putBoardColumns).not.toHaveBeenCalled();
    });

    it('disables both switches on Backlog with the initial-column hint', async () => {
      render();
      const backlog = within(await screen.findByTestId('phase-card-backlog'));
      await user.click(backlog.getByRole('button', { name: 'Editar Backlog' }));
      const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
      expect(dialog.getByRole('checkbox', { name: 'Produz handoff' })).toBeDisabled();
      expect(dialog.getByRole('checkbox', { name: 'Consome handoff' })).toBeDisabled();
      expect(dialog.getAllByText('A coluna inicial não troca handoff')).toHaveLength(2);
    });

    it('adds a column that consumes handoff, with produces blocked', async () => {
      render();
      await user.click(await screen.findByRole('button', { name: /adicionar coluna/i }));
      const dialog = within(screen.getByRole('dialog', { name: 'Adicionar coluna' }));
      expect(dialog.getByRole('checkbox', { name: 'Produz handoff' })).toBeDisabled();
      expect(dialog.getByText('Adicione ao menos um agente para produzir handoff')).toBeInTheDocument();
      await user.type(dialog.getByLabelText('Título'), 'Spec review');
      await user.click(dialog.getByRole('checkbox', { name: 'Consome handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Adicionar' }));
      await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
      const body = vi.mocked(api.putBoardColumns).mock.calls[0]![1];
      expect(body.columns.at(-2)).toMatchObject({ key: null, name: 'Spec review', handoff_produces: false, handoff_consumes: true });
    });
  });

  describe('PR writer offer (AD-94)', () => {
    const devStep = { agent_id: 'dev', chain_previous: false };
    const writerStep = { agent_id: 'pw', chain_previous: false };
    const writer = makeAgent({ id: 'pw', name: 'PR writer' });

    const editColumn = async (name: string) => {
      const card = within(await screen.findByTestId(`phase-card-${name.toLowerCase()}`));
      await user.click(card.getByRole('button', { name: `Editar ${name}` }));
      return within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    };
    const saveConsuming = async (name: string) => {
      const dialog = await editColumn(name);
      await user.click(dialog.getByRole('checkbox', { name: 'Consome handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    };

    beforeEach(() => {
      vi.mocked(api.getBoardPipeline).mockResolvedValue({ columns: { review: [devStep] } });
      vi.spyOn(api, 'putBoardPipeline').mockImplementation(async (_id, body) => ({ columns: body }));
      vi.spyOn(api, 'ensurePrWriterAgent').mockResolvedValue({ ...writer, usages: [] } as AgentDetail);
    });

    it('no longer shows the handoff table', async () => {
      render();
      await screen.findByRole('list', { name: 'Colunas do quadro' });
      expect(screen.queryByText('Handoff entre colunas')).not.toBeInTheDocument();
      expect(screen.queryByRole('table', { name: 'Handoff das colunas' })).not.toBeInTheDocument();
    });

    it('offers the PR writer at the top after saving review with consumes on, and adds it as the first step', async () => {
      render();
      await saveConsuming('Review');
      const offer = screen.getByText(PR_WRITER_OFFER).closest('[role="status"]') as HTMLElement;
      expect(offer.compareDocumentPosition(screen.getByRole('list', { name: 'Colunas do quadro' }))).toBe(
        Node.DOCUMENT_POSITION_FOLLOWING,
      );
      await user.click(within(offer).getByRole('button', { name: 'Adicionar' }));
      expect(api.ensurePrWriterAgent).toHaveBeenCalledWith('p1');
      await waitFor(() => expect(api.putBoardPipeline).toHaveBeenCalledWith('b2', { review: [writerStep, devStep] }));
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    });

    it('"Agora não" closes the offer without touching the agents', async () => {
      render();
      await saveConsuming('Review');
      await user.click(screen.getByRole('button', { name: 'Agora não' }));
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
      expect(api.ensurePrWriterAgent).not.toHaveBeenCalled();
      expect(api.putBoardPipeline).not.toHaveBeenCalled();
    });

    it('keeps the offer open and shows the error when the PR writer cannot be created', async () => {
      vi.mocked(api.ensurePrWriterAgent).mockRejectedValue(new Error('Falhou'));
      render();
      await saveConsuming('Review');
      await user.click(screen.getByRole('button', { name: 'Adicionar' }));
      expect(await screen.findByRole('alert')).toHaveTextContent('Falhou');
      expect(screen.getByText(PR_WRITER_OFFER)).toBeInTheDocument();
      expect(api.putBoardPipeline).not.toHaveBeenCalled();
      await user.click(screen.getByRole('button', { name: 'Agora não' }));
      expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    });

    it('does not offer when the PR writer already runs first', async () => {
      vi.mocked(api.listAgents).mockResolvedValue([makeAgent({ id: 'dev', name: 'Dev' }), writer]);
      vi.mocked(api.getBoardPipeline).mockResolvedValue({ columns: { review: [writerStep, devStep] } });
      render();
      await saveConsuming('Review');
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    });

    it('does not offer when consumes was already on', async () => {
      columns = makeBoardColumns([{}, {}, {}, { handoff_consumes: true }]);
      render();
      const dialog = await editColumn('Review');
      await user.type(dialog.getByLabelText('Título'), ' 2');
      await user.click(dialog.getByRole('button', { name: 'Salvar' }));
      await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    });

    it('does not offer on other columns', async () => {
      render();
      await saveConsuming('Doing');
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
    });

    it('does not offer when the modal is cancelled', async () => {
      render();
      const dialog = await editColumn('Review');
      await user.click(dialog.getByRole('checkbox', { name: 'Consome handoff' }));
      await user.click(dialog.getByRole('button', { name: 'Cancelar' }));
      expect(screen.queryByText(PR_WRITER_OFFER)).not.toBeInTheDocument();
      expect(api.putBoardColumns).not.toHaveBeenCalled();
    });
  });

  it('makes a board the default after confirming', async () => {
    const update = vi.spyOn(api, 'updateBoard').mockResolvedValue({ ...spec, is_default: true });
    render();
    await user.click(await screen.findByRole('checkbox', { name: /tornar padrão/i }));
    const dialog = screen.getByRole('dialog', { name: 'Tornar padrão' });
    expect(dialog).toHaveTextContent('Novas idas à Execução criarão cards em "Speckit". Os cards existentes ficam onde estão.');
    await user.click(within(dialog).getByRole('button', { name: 'Tornar padrão' }));
    expect(update).toHaveBeenCalledWith('b2', { is_default: true });
  });

  it('keeps the default checkbox checked and disabled, and delete disabled, on the default board', async () => {
    render('DE');
    const checkbox = await screen.findByRole('checkbox', { name: /tornar padrão/i });
    expect(checkbox).toBeChecked();
    expect(checkbox).toBeDisabled();
    const remove = screen.getByRole('button', { name: /excluir quadro/i });
    expect(remove).toBeDisabled();
    await user.hover(remove);
    expect(screen.getByRole('tooltip')).toHaveTextContent('Torne outro quadro padrão antes de excluir este');
  });

  it('disables delete while the board has active cards', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([main, { ...spec, active_cards: 2 }]);
    render();
    expect(await screen.findByRole('button', { name: /excluir quadro/i })).toBeDisabled();
    expect(screen.getByText('Há 2 cards ativos neste quadro.')).toBeInTheDocument();
  });

  it('deletes after a confirmation that warns about archived cards, then goes back to the list', async () => {
    const remove = vi.spyOn(api, 'deleteBoard').mockResolvedValue(undefined);
    render();
    await user.click(await screen.findByRole('button', { name: /excluir quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Excluir o quadro "Speckit"' });
    expect(dialog).toHaveTextContent('cards arquivados serão apagados');
    await user.click(within(dialog).getByRole('button', { name: 'Excluir quadro' }));
    expect(remove).toHaveBeenCalledWith('b2');
    await waitFor(() => expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards'));
  });
});
