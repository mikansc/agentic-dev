import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../services/api';
import { makeBoard, makeBoardColumns, renderWithProviders, withProject } from '../test/utils';
import { Route, Routes } from 'react-router';
import { BoardEditPage } from './BoardEditPage';
import { BoardsSettingsPage } from './BoardsSettingsPage';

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

  it('starts on the name and returns the focus to the button on close', async () => {
    render();
    const open = await screen.findByRole('button', { name: /novo quadro/i });
    await userEvent.click(open);
    expect(within(screen.getByRole('dialog', { name: 'Novo quadro' })).getByLabelText('Nome')).toHaveFocus();
    await userEvent.keyboard('{Escape}');
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(open).toHaveFocus();
  });

  it('suggests the prefix from the name until it is edited, upper-casing what is typed', async () => {
    render();
    await userEvent.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    const prefix = within(dialog).getByLabelText('Prefixo');
    expect(prefix).toHaveValue('SF');
    await userEvent.clear(prefix);
    await userEvent.type(prefix, 'sp-3c');
    expect(prefix).toHaveValue('SPC');
    await userEvent.clear(within(dialog).getByLabelText('Nome'));
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'Outro nome');
    expect(prefix).toHaveValue('SPC');
  });

  it('creates the board and opens its edit page', async () => {
    const create = vi.spyOn(api, 'createBoard').mockResolvedValue(makeBoard({ id: 'b3', prefix: 'SF', is_default: false }));
    render();
    await userEvent.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    await userEvent.type(within(dialog).getByLabelText('Descrição'), 'Fluxo');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(create).toHaveBeenCalledWith('p1', { name: 'Speckit flow', prefix: 'SF', description: 'Fluxo' });
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards/SF');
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
    await userEvent.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'Speckit flow');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(await screen.findByLabelText('Título')).toHaveValue('Speckit flow');
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/boards/SF');
  });

  it('shows the server errors on their field', async () => {
    vi.spyOn(api, 'createBoard').mockRejectedValue(
      apiError(422, { detail: 'Já existe um quadro com esse prefixo', code: 'prefix_taken' }),
    );
    render();
    await userEvent.click(await screen.findByRole('button', { name: /novo quadro/i }));
    const dialog = screen.getByRole('dialog', { name: 'Novo quadro' });
    await userEvent.type(within(dialog).getByLabelText('Nome'), 'Spec');
    await userEvent.clear(within(dialog).getByLabelText('Prefixo'));
    await userEvent.type(within(dialog).getByLabelText('Prefixo'), 'SPEC');
    await userEvent.click(within(dialog).getByRole('button', { name: 'Criar quadro' }));
    expect(await within(dialog).findByRole('alert')).toHaveTextContent('Já existe um quadro com esse prefixo');
  });
});
