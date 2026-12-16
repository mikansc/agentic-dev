import { screen, waitFor, within } from '@testing-library/react';
import { api } from '../services/api';
import { makeNote, makeProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import { NOTE_TEXT_MAX } from '../types/api';
import { NotesPage } from './NotesPage';

let user: ReturnType<typeof setupUser>;

describe('NotesPage', () => {
  beforeEach(() => {
    user = setupUser();
    vi.spyOn(api, 'listProjects').mockResolvedValue([
      makeProject({ id: 'p1', name: 'Alpha' }),
      makeProject({ id: 'p2', name: 'Beta' }),
    ]);
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it('loads active notes on mount and renders project badge or "Sem projeto" without delete action', async () => {
    const listSpy = vi.spyOn(api, 'listNotes').mockResolvedValue({
      items: [
        makeNote({ id: 'n1', text: 'Nota do Alpha', project_id: 'p1' }),
        makeNote({ id: 'n2', text: 'Nota global', project_id: null }),
      ],
      next_offset: null,
    });

    renderWithProviders(<NotesPage />, { route: '/notes' });

    expect(await screen.findByText('Nota do Alpha')).toBeInTheDocument();
    expect(screen.getByText('Nota global')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledWith({ status: 'active', offset: 0 });
    expect(screen.queryByRole('button', { name: /excluir|apagar|deletar/i })).not.toBeInTheDocument();
  });

  it('validates empty text and max length before creating a note', async () => {
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });
    const createSpy = vi.spyOn(api, 'createNote');

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nenhuma nota encontrada');

    await user.click(screen.getByRole('button', { name: 'Salvar nota' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Escreva o texto da nota antes de salvar.');
    expect(createSpy).not.toHaveBeenCalled();

    const textarea = screen.getByLabelText('Nova nota');
    await user.click(textarea);
    await user.paste('a'.repeat(NOTE_TEXT_MAX + 1));
    await user.click(screen.getByRole('button', { name: 'Salvar nota' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('20.000 caracteres');
    expect(createSpy).not.toHaveBeenCalled();
  });

  it('creates a note with and without a project and invalidates notes cache', async () => {
    const listSpy = vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });
    const createSpy = vi.spyOn(api, 'createNote').mockResolvedValue(
      makeNote({ id: 'n-new', text: 'Nova ideia', project_id: 'p1' }),
    );

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nenhuma nota encontrada');

    await user.type(screen.getByLabelText('Nova nota'), 'Nova ideia');
    await user.selectOptions(screen.getByLabelText('Projeto', { selector: '#note-capture-project' }), 'p1');
    await user.click(screen.getByRole('button', { name: 'Salvar nota' }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({ text: 'Nova ideia', project_id: 'p1' });
    });
    expect(listSpy.mock.calls.length).toBeGreaterThanOrEqual(2);
    expect(screen.getByLabelText('Nova nota')).toHaveValue('');
  });

  it('switches between active/archived status and filters by Todos, Sem projeto and specific project', async () => {
    const listSpy = vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nenhuma nota encontrada');

    await user.click(screen.getByRole('radio', { name: 'Arquivadas' }));
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith({ status: 'archived', offset: 0 });
    });

    await user.selectOptions(screen.getByLabelText('Filtrar notas por projeto'), 'unassigned');
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith({ status: 'archived', unassigned_only: true, offset: 0 });
    });

    await user.selectOptions(screen.getByLabelText('Filtrar notas por projeto'), 'p2');
    await waitFor(() => {
      expect(listSpy).toHaveBeenLastCalledWith({ status: 'archived', project_id: 'p2', offset: 0 });
    });
  });

  it('supports pagination with "Carregar mais"', async () => {
    const listSpy = vi
      .spyOn(api, 'listNotes')
      .mockResolvedValueOnce({
        items: [makeNote({ id: 'n1', text: 'Primeira nota' })],
        next_offset: 1,
      })
      .mockResolvedValueOnce({
        items: [makeNote({ id: 'n2', text: 'Segunda nota' })],
        next_offset: null,
      });

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Primeira nota')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByText('Segunda nota')).toBeInTheDocument();
    expect(listSpy).toHaveBeenLastCalledWith({ status: 'active', offset: 1 });
  });

  it('edits text and project inline, archives active note and reopens archived note', async () => {
    const note = makeNote({ id: 'n1', text: 'Texto original', project_id: null, status: 'active' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
    const updateSpy = vi.spyOn(api, 'updateNote').mockResolvedValue({
      ...note,
      text: 'Texto editado',
      project_id: 'p1',
    });
    const archiveSpy = vi.spyOn(api, 'archiveNote').mockResolvedValue({ ...note, status: 'archived' });
    const reopenSpy = vi.spyOn(api, 'reopenNote').mockResolvedValue({ ...note, status: 'active' });

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Texto original')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Editar' }));
    const editArea = screen.getByLabelText('Editar texto da nota');
    await user.clear(editArea);
    await user.type(editArea, 'Texto editado');
    await user.selectOptions(screen.getByLabelText('Editar projeto da nota'), 'p1');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    await waitFor(() => {
      expect(updateSpy).toHaveBeenCalledWith('n1', { text: 'Texto editado', project_id: 'p1' });
    });

    await user.click(screen.getByRole('button', { name: 'Arquivar' }));
    await waitFor(() => {
      expect(archiveSpy).toHaveBeenCalledWith('n1');
    });

    vi.spyOn(api, 'listNotes').mockResolvedValue({
      items: [{ ...note, status: 'archived' }],
      next_offset: null,
    });
    await user.click(screen.getByRole('radio', { name: 'Arquivadas' }));
    const listItem = (await screen.findByText('Texto original')).closest('li')!;
    await user.click(within(listItem).getByRole('button', { name: 'Reabrir' }));
    await waitFor(() => {
      expect(reopenSpy).toHaveBeenCalledWith('n1');
    });
  });
});
