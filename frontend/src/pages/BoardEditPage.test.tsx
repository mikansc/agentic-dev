import { screen, waitFor, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeAgent, makeAppSettings, makeBoard, makeBoardColumns, makeProjectRepository } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import type { BoardColumns } from '../types/api';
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
          role: c.role,
          auto_advance: c.auto_advance,
          auto_merge: c.auto_merge,
          auto_archive: c.auto_archive,
          open_pr: c.open_pr ?? false,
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
      expect(card.getByRole('img', { name: key === 'backlog' ? 'Coluna inicial' : 'Coluna final' })).toBeInTheDocument();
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
      role: 'free',
      auto_merge: false,
      auto_archive: false,
      open_pr: false,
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

  it('has no auto-advance switch or handoff checkboxes on the final column', async () => {
    render();
    const production = within(await screen.findByTestId('phase-card-production'));
    await user.click(production.getByRole('button', { name: 'Editar Production' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    expect(dialog.queryByLabelText('Avançar automaticamente')).not.toBeInTheDocument();
    expect(dialog.queryByRole('checkbox', { name: 'Consome handoff' })).not.toBeInTheDocument();
    expect(dialog.queryByRole('checkbox', { name: 'Produz handoff' })).not.toBeInTheDocument();
  });

  it('turns a free column into the final one: the previous final becomes free and the options are saved', async () => {
    render();
    const staging = within(await screen.findByTestId('phase-card-staging'));
    await user.click(staging.getByRole('button', { name: 'Editar Staging' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    await user.click(dialog.getByRole('radio', { name: 'Final' }));
    expect(dialog.queryByLabelText('Avançar automaticamente')).not.toBeInTheDocument();
    await user.click(dialog.getByRole('switch', { name: /arquivar automaticamente/i }));
    await user.click(dialog.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    const saved = vi.mocked(api.putBoardColumns).mock.calls[0]![1].columns;
    expect(saved.map((c) => [c.key, c.role, c.auto_merge, c.auto_archive])).toEqual([
      ['backlog', 'initial', false, false],
      ['todo', 'free', false, false],
      ['doing', 'free', false, false],
      ['review', 'free', false, false],
      ['production', 'free', false, false],
      ['staging', 'final', true, false],
    ]);
  });

  it('turns a free column into the initial one, which moves to the top', async () => {
    render();
    const doing = within(await screen.findByTestId('phase-card-doing'));
    await user.click(doing.getByRole('button', { name: 'Editar Doing' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    await user.click(dialog.getByRole('radio', { name: 'Inicial' }));
    await user.click(dialog.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    const saved = vi.mocked(api.putBoardColumns).mock.calls[0]![1].columns;
    expect(saved.map((c) => [c.key, c.role])).toEqual([
      ['doing', 'initial'],
      ['backlog', 'free'],
      ['todo', 'free'],
      ['review', 'free'],
      ['staging', 'free'],
      ['production', 'final'],
    ]);
  });

  it('shows the options of the final column and saves them independently', async () => {
    render();
    const production = within(await screen.findByTestId('phase-card-production'));
    await user.click(production.getByRole('button', { name: 'Editar Production' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    expect(dialog.queryByRole('radio', { name: 'Inicial' })).not.toBeInTheDocument();
    expect(dialog.getByRole('switch', { name: /mesclar o pr automaticamente/i })).toBeChecked();
    await user.click(dialog.getByRole('switch', { name: /mesclar o pr automaticamente/i }));
    await user.click(dialog.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => expect(api.putBoardColumns).toHaveBeenCalledTimes(1));
    const final = vi.mocked(api.putBoardColumns).mock.calls[0]![1].columns.at(-1)!;
    expect([final.role, final.auto_merge, final.auto_archive]).toEqual(['final', false, true]);
  });

  it('disables Abrir PR on other columns with a tooltip naming the active column', async () => {
    render();
    const doing = within(await screen.findByTestId('phase-card-doing'));
    await user.click(doing.getByRole('button', { name: 'Editar Doing' }));
    const dialog = within(screen.getByRole('dialog', { name: 'Editar coluna' }));
    const toggle = dialog.getByRole('switch', { name: /abrir pr/i });
    expect(toggle).toBeDisabled();
    await user.hover(toggle);
    expect(await screen.findByRole('tooltip')).toHaveTextContent('Ativa em Review');
  });

  it('no longer shows legacy handoff icons, table or PR writer offer', async () => {
    render();
    await screen.findByRole('list', { name: 'Colunas do quadro' });
    expect(screen.queryByText('Handoff entre colunas')).not.toBeInTheDocument();
    expect(screen.queryByRole('table', { name: 'Handoff das colunas' })).not.toBeInTheDocument();
    expect(screen.queryByText(/PR writer/i)).not.toBeInTheDocument();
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
