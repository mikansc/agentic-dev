import { screen } from '@testing-library/react';
import { IdeaList } from '../components/discover/IdeaList';
import { api } from '../services/api';
import { makeIdea, makeNote, makeProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import { NotesPage } from './NotesPage';

// Issue #425: a failure on the next page must keep loaded items and retry only that page.
describe('useInfiniteQuery next-page error', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('NotesPage keeps page 1 and retries offset 1 when page 2 fails', async () => {
    const user = setupUser();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
    vi.spyOn(api, 'listProjects').mockResolvedValue([makeProject({ id: 'p1', name: 'Alpha' })]);
    const listSpy = vi
      .spyOn(api, 'listNotes')
      .mockResolvedValueOnce({ items: [makeNote({ id: 'n1', text: 'Primeira nota' })], next_offset: 1 })
      .mockRejectedValueOnce(new Error('falhou página 2'))
      .mockResolvedValue({ items: [makeNote({ id: 'n2', text: 'Segunda nota' })], next_offset: null });

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Primeira nota');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText(/falhou página 2/);

    expect(screen.getByText('Primeira nota')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));
    await screen.findByText('Segunda nota');
    expect(screen.getByText('Primeira nota')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(3);
    expect(listSpy).toHaveBeenLastCalledWith({ status: 'active', offset: 1 });
  });

  it('IdeaList keeps page 1 and retries offset 1 when page 2 fails', async () => {
    const user = setupUser();
    const listSpy = vi
      .spyOn(api, 'listIdeas')
      .mockResolvedValueOnce({ items: [makeIdea({ id: 'i1', title: 'Primeira ideia' })], next_offset: 1, total: 2, project_total: 2 })
      .mockRejectedValueOnce(new Error('falhou página 2'))
      .mockResolvedValue({ items: [makeIdea({ id: 'i2', title: 'Segunda ideia' })], next_offset: null, total: 1, project_total: 1 });

    renderWithProviders(<IdeaList projectId="p1" />, { route: '/' });
    await screen.findByText('Primeira ideia');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText(/falhou página 2/);

    expect(screen.getByText('Primeira ideia')).toBeInTheDocument();
    expect(screen.getByTestId('ideas-total')).toHaveTextContent('2 ideias');
    expect(screen.getByRole('button', { name: 'Carregar mais' })).toBeEnabled();
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));
    await screen.findByText('Segunda ideia');
    expect(screen.getByText('Primeira ideia')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(3);
    expect(listSpy).toHaveBeenLastCalledWith('p1', { limit: 50, offset: 1 });
  });
});
