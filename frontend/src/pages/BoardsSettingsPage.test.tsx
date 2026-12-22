import { screen, waitFor, within } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeAppSettings, makeBoard, makeBoardColumns, makeProjectRepository } from '../test/factories';
import { renderWithProviders, setupUser, withProject } from '../test/utils';
import { Route, Routes } from 'react-router';
import { BoardEditPage } from './BoardEditPage';
import { BoardsSettingsPage } from './BoardsSettingsPage';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  user = setupUser();
  vi.spyOn(api, 'getSettings').mockResolvedValue(makeAppSettings());
});

const main = makeBoard();
const spec = makeBoard({ id: 'b2', prefix: 'SPEC', name: 'Speckit', is_default: false, description: 'Fluxo speckit' });

function apiError(status: number, data: object): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('Request failed', String(status), config, null, { status, statusText: '', headers: {}, config, data });
}

const render = () =>
  renderWithProviders(withProject(<BoardsSettingsPage />), {
    route: '/projects/p1/settings/boards',
    path: '/projects/:projectId/settings/boards',
  });

describe('BoardsSettingsPage (feature 026)', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([main, spec]);
  });

  it('lists the boards with prefix, description and the default tag, default first', async () => {
    render();
    const list = await screen.findByRole('list', { name: 'Quadros do projeto' });
    const items = await within(list).findAllByRole('link');
    expect(items.map((i) => i.textContent)).toEqual(['Kanban - DemoDEPadrão', 'SpeckitSPECFluxo speckit']);
    expect(items[1]).toHaveAttribute('href', '/projects/p1/settings/boards/SPEC');
  });

  it('announces the loading state while the boards are fetched', () => {
    vi.spyOn(api, 'listBoards').mockReturnValue(new Promise(() => {}));
    render();
    expect(screen.getByText('Carregando quadros…').closest('[role="status"]')).not.toBeNull();
  });

  it('warns and announces when the edit page redirects back with a missing board', async () => {
    renderWithProviders(withProject(<BoardsSettingsPage />), {
      route: { pathname: '/projects/p1/settings/boards', state: { notFound: true } },
      path: '/projects/:projectId/settings/boards',
    });
    const warning = await screen.findByText('Quadro não encontrado.');
    expect(warning.closest('[role="status"]')).not.toBeNull();
  });

  it('starts on the name and returns the focus to the button on close', async () => {
    render();
    const open = await screen.findByRole('button', { name: /novo quadro/i });
    await user.click(open);
    expect(within(screen.getByRole('dialog', { name: 'Novo quadro' })).getByLabelText('Nome')).toHaveFocus();
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(open).toHaveFocus();
  });

  it('suggests the prefix from the name until it is edited, upper-casing what is typed', async () => {
    render();
    await user.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await user.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    const prefix = within(dialog).getByLabelText('Prefixo');
    expect(prefix).toHaveValue('SF');
    await user.clear(prefix);
    await user.type(prefix, 'sp-3c');
    expect(prefix).toHaveValue('SPC');
    await user.clear(within(dialog).getByLabelText('Nome'));
    await user.type(within(dialog).getByLabelText('Nome'), 'Outro nome');
    expect(prefix).toHaveValue('SPC');
  });

  it('creates the board and opens its edit page', async () => {
    const create = vi.spyOn(api, 'createBoard').mockResolvedValue(makeBoard({ id: 'b3', prefix: 'SF', is_default: false }));
    render();
    await user.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await user.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    await user.type(within(dialog).getByLabelText('Descrição'), 'Fluxo');
    await user.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(create).toHaveBeenCalledWith('p1', { name: 'Speckit flow', prefix: 'SF', description: 'Fluxo' });
    // The navigation happens after the mutation settles; under load it can miss the current tick.
    await waitFor(() =>
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards/SF'),
    );
  });

  it('opens the new board even before the board list is refetched (regression)', async () => {
    // The refetch after creating never answers: the edit page must find the board in the cache.
    vi.spyOn(api, 'listBoards').mockResolvedValueOnce([main, spec]).mockReturnValue(new Promise(() => {}));
    vi.spyOn(api, 'createBoard').mockResolvedValue(makeBoard({ id: 'b3', prefix: 'SF', name: 'Speckit flow', is_default: false }));
    vi.spyOn(api, 'getBoardColumns').mockResolvedValue(makeBoardColumns());
    vi.spyOn(api, 'getBoardPipeline').mockResolvedValue({ columns: {} });
    vi.spyOn(api, 'listAgents').mockResolvedValue([]);
    renderWithProviders(
      withProject(
        <Routes>
          <Route path="/projects/:projectId/settings/boards" element={<BoardsSettingsPage />} />
          <Route path="/projects/:projectId/settings/boards/:prefix" element={<BoardEditPage />} />
        </Routes>,
      ),
      { route: '/projects/p1/settings/boards' },
    );
    await user.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await user.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    await user.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(await screen.findByLabelText('Título')).toHaveValue('Speckit flow');
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards/SF');
  });

  it('shows the server errors on their field', async () => {
    vi.spyOn(api, 'createBoard').mockRejectedValue(
      apiError(422, { detail: 'Já existe um quadro com esse prefixo', code: 'prefix_taken' }),
    );
    render();
    await user.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await user.type(within(dialog).getByLabelText('Nome'), 'Spec');
    await user.clear(within(dialog).getByLabelText('Prefixo'));
    await user.type(within(dialog).getByLabelText('Prefixo'), 'SPEC');
    await user.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Já existe um quadro com esse prefixo');
  });
});
