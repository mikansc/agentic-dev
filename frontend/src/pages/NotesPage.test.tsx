import { screen, waitFor, within } from '@testing-library/react';
import { queryKeys } from '../hooks/useWebSocket';
import { api } from '../services/api';
import { readNotesView, writeNotesView } from '../services/preferences';
import { makeMe, makeNote, makeProject } from '../test/factories';
import { renderWithProviders, setupUser } from '../test/utils';
import { NOTE_TEXT_MAX, type NoteListParams } from '../types/api';
import { NotesPage } from './NotesPage';

let user: ReturnType<typeof setupUser>;

describe('NotesPage', () => {
  beforeEach(() => {
    localStorage.clear();
    user = setupUser();
    vi.spyOn(api, 'getMe').mockRejectedValue(new Error('no auth'));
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

    await user.selectOptions(screen.getByLabelText('Projeto', { selector: '#note-capture-project' }), '');
    await user.type(screen.getByLabelText('Nova nota'), 'Ideia solta');
    await user.click(screen.getByRole('button', { name: 'Salvar nota' }));

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({ text: 'Ideia solta', project_id: null });
    });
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

  it('preserves the capture draft and shows the error when creating fails', async () => {
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });
    const createSpy = vi.spyOn(api, 'createNote').mockRejectedValue(new Error('Falha ao salvar nota'));

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nenhuma nota encontrada');

    const textarea = screen.getByLabelText('Nova nota');
    await user.type(textarea, 'Rascunho importante');
    await user.click(screen.getByRole('button', { name: 'Salvar nota' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao salvar nota');
    expect(createSpy).toHaveBeenCalledWith({ text: 'Rascunho importante', project_id: null });
    expect(textarea).toHaveValue('Rascunho importante');
  });

  it.each(['Control', 'Meta'])('submits the capture with %s+Enter', async (modifier) => {
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });
    const createSpy = vi.spyOn(api, 'createNote').mockResolvedValue(makeNote({ text: 'Via atalho' }));

    renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nenhuma nota encontrada');

    const textarea = screen.getByLabelText('Nova nota');
    await user.type(textarea, 'Via atalho');
    await user.keyboard(`{${modifier}>}{Enter}{/${modifier}}`);

    await waitFor(() => {
      expect(createSpy).toHaveBeenCalledWith({ text: 'Via atalho', project_id: null });
    });
    expect(textarea).toHaveValue('');
  });

  it('shows a list error and retries loading notes', async () => {
    const listSpy = vi
      .spyOn(api, 'listNotes')
      .mockRejectedValueOnce(new Error('Falha ao carregar notas'))
      .mockResolvedValue({ items: [makeNote({ id: 'n1', text: 'Nota recuperada' })], next_offset: null });

    renderWithProviders(<NotesPage />, { route: '/notes' });

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao carregar notas');
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));

    expect(await screen.findByText('Nota recuperada')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it('keeps the inline edit open with the draft when updating fails', async () => {
    const note = makeNote({ id: 'n1', text: 'Texto original', project_id: null, status: 'active' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
    vi.spyOn(api, 'updateNote').mockRejectedValue(new Error('Falha ao atualizar nota'));

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Texto original')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Editar' }));
    const editArea = screen.getByLabelText('Editar texto da nota');
    await user.clear(editArea);
    await user.type(editArea, 'Rascunho preservado');
    await user.selectOptions(screen.getByLabelText('Editar projeto da nota'), 'p2');
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao atualizar nota');
    expect(screen.getByLabelText('Editar texto da nota')).toHaveValue('Rascunho preservado');
    expect(screen.getByLabelText('Editar projeto da nota')).toHaveValue('p2');
  });

  it('validates empty inline edit and cancel discards the draft', async () => {
    const note = makeNote({ id: 'n1', text: 'Texto original', status: 'active' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
    const updateSpy = vi.spyOn(api, 'updateNote');

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Texto original')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Editar' }));
    const editArea = screen.getByLabelText('Editar texto da nota');
    await user.clear(editArea);
    await user.click(screen.getByRole('button', { name: 'Salvar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Escreva o texto da nota antes de salvar.');
    expect(updateSpy).not.toHaveBeenCalled();

    await user.type(editArea, 'Rascunho descartado');
    await user.click(screen.getByRole('button', { name: 'Cancelar' }));

    expect(screen.queryByLabelText('Editar texto da nota')).not.toBeInTheDocument();
    expect(screen.getByText('Texto original')).toBeInTheDocument();
  });

  it('shows an error when archiving fails and keeps the note active', async () => {
    const note = makeNote({ id: 'n1', text: 'Nota ativa', status: 'active' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
    vi.spyOn(api, 'archiveNote').mockRejectedValue(new Error('Falha ao arquivar nota'));

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Nota ativa')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Arquivar' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao arquivar nota');
    expect(screen.getByRole('button', { name: 'Arquivar' })).toBeInTheDocument();
  });

  it('shows an error when reopening fails', async () => {
    const note = makeNote({ id: 'n1', text: 'Nota arquivada', status: 'archived' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
    vi.spyOn(api, 'reopenNote').mockRejectedValue(new Error('Falha ao reabrir nota'));

    renderWithProviders(<NotesPage />, { route: '/notes' });
    expect(await screen.findByText('Nota arquivada')).toBeInTheDocument();

    const listItem = screen.getByText('Nota arquivada').closest('li')!;
    await user.click(within(listItem).getByRole('button', { name: 'Reabrir' }));

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha ao reabrir nota');
  });

  it('renders note text preserving line breaks and long words', async () => {
    const note = makeNote({ id: 'n1', text: 'Linha um\nLinha dois' });
    vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });

    renderWithProviders(<NotesPage />, { route: '/notes' });
    const text = await screen.findByText(/Linha um/);

    expect(text).toHaveStyle({ whiteSpace: 'pre-wrap', overflowWrap: 'break-word' });
  });

  it('returns to offset 0 without restoring page 2 from cache when switching status filter back', async () => {
    let activeFirstPageCalls = 0;
    const listSpy = vi.spyOn(api, 'listNotes').mockImplementation((params?: NoteListParams) => {
      if (params?.status === 'archived') return Promise.resolve({ items: [], next_offset: null });
      if (params?.offset === 1) {
        return Promise.resolve({ items: [makeNote({ id: 'n2', text: 'Nota da página 2' })], next_offset: null });
      }
      activeFirstPageCalls += 1;
      // O refetch ao voltar fica pendente para observar o que o cache entrega.
      if (activeFirstPageCalls > 1) return new Promise(() => {});
      return Promise.resolve({ items: [makeNote({ id: 'n1', text: 'Nota da página 1' })], next_offset: 1 });
    });

    const { client } = renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nota da página 1');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText('Nota da página 2');

    await user.click(screen.getByRole('radio', { name: 'Arquivadas' }));
    await screen.findByText('Nenhuma nota arquivada');
    await user.click(screen.getByRole('radio', { name: 'Ativas' }));

    expect(listSpy).toHaveBeenLastCalledWith({ status: 'active', offset: 0 });
    const cached = client.getQueryData<{ pages: unknown[] }>(queryKeys.notesList({ status: 'active' }));
    expect(cached?.pages.length ?? 0).toBeLessThanOrEqual(1);
    expect(screen.queryByText('Nota da página 2')).not.toBeInTheDocument();
  });

  it('returns to offset 0 without restoring page 2 from cache when switching project filter back', async () => {
    let allFirstPageCalls = 0;
    const listSpy = vi.spyOn(api, 'listNotes').mockImplementation((params?: NoteListParams) => {
      if (params?.project_id === 'p1') return Promise.resolve({ items: [], next_offset: null });
      if (params?.offset === 1) {
        return Promise.resolve({ items: [makeNote({ id: 'n2', text: 'Nota da página 2' })], next_offset: null });
      }
      allFirstPageCalls += 1;
      if (allFirstPageCalls > 1) return new Promise(() => {});
      return Promise.resolve({ items: [makeNote({ id: 'n1', text: 'Nota da página 1' })], next_offset: 1 });
    });

    const { client } = renderWithProviders(<NotesPage />, { route: '/notes' });
    await screen.findByText('Nota da página 1');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText('Nota da página 2');

    await user.selectOptions(screen.getByLabelText('Filtrar notas por projeto'), 'p1');
    await screen.findByText('Nenhuma nota encontrada');
    await user.selectOptions(screen.getByLabelText('Filtrar notas por projeto'), 'all');

    expect(listSpy).toHaveBeenLastCalledWith({ status: 'active', offset: 0 });
    const cached = client.getQueryData<{ pages: unknown[] }>(queryKeys.notesList({ status: 'active' }));
    expect(cached?.pages.length ?? 0).toBeLessThanOrEqual(1);
    expect(screen.queryByText('Nota da página 2')).not.toBeInTheDocument();
  });

  describe('visualização em lista e grade', () => {
    it('toggles between list and grid, defaulting to list', async () => {
      vi.spyOn(api, 'listNotes').mockResolvedValue({
        items: [makeNote({ id: 'n1', text: 'Nota em foco' })],
        next_offset: null,
      });

      renderWithProviders(<NotesPage />, { route: '/notes' });

      const text = await screen.findByText('Nota em foco');
      const card = text.closest('[data-view]');
      expect(card).toHaveAttribute('data-view', 'list');
      expect(card?.tagName).toBe('LI');
      expect(card?.parentElement?.tagName).toBe('UL');
      expect(screen.getByRole('radiogroup', { name: 'Visualizar notas' })).toBeInTheDocument();
      expect(screen.getByRole('radio', { name: 'Lista' })).toBeChecked();
      expect(screen.getByRole('radio', { name: /grade/i })).not.toBeChecked();

      const list = card!.closest('ul')!;
      expect(list).toHaveStyle({ display: 'flex' });

      await user.click(screen.getByRole('radio', { name: /grade/i }));
      expect(screen.getByText('Nota em foco').closest('[data-view]')).toHaveAttribute('data-view', 'grid');
      expect(screen.getByText('Nota em foco').closest('ul')).toHaveStyle({ display: 'grid' });
      expect(screen.getByRole('radio', { name: /grade/i })).toBeChecked();

      await user.click(screen.getByRole('radio', { name: 'Lista' }));
      expect(screen.getByText('Nota em foco').closest('[data-view]')).toHaveAttribute('data-view', 'list');
      expect(screen.getByText('Nota em foco').closest('ul')).toHaveStyle({ display: 'flex' });
      expect(screen.getByRole('radio', { name: 'Lista' })).toBeChecked();
    });

    it('keeps the view toggle visible when there are no notes', async () => {
      vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [], next_offset: null });

      renderWithProviders(<NotesPage />, { route: '/notes' });
      await screen.findByText('Nenhuma nota encontrada');

      expect(screen.getByRole('radiogroup', { name: 'Visualizar notas' })).toBeInTheDocument();
    });

    it('restores the saved view', async () => {
      writeNotesView('anonymous', 'grid');
      vi.spyOn(api, 'listNotes').mockResolvedValue({
        items: [makeNote({ id: 'n1', text: 'Nota salva' })],
        next_offset: null,
      });

      renderWithProviders(<NotesPage />, { route: '/notes' });

      const text = await screen.findByText('Nota salva');
      expect(text.closest('[data-view]')).toHaveAttribute('data-view', 'grid');
      expect(screen.getByRole('radio', { name: /grade/i })).toBeChecked();
    });

    it('saves the chosen view for the current user', async () => {
      vi.spyOn(api, 'listNotes').mockResolvedValue({
        items: [makeNote({ id: 'n1', text: 'Nota persistida' })],
        next_offset: null,
      });

      renderWithProviders(<NotesPage />, { route: '/notes' });

      await user.click(await screen.findByRole('radio', { name: /grade/i }));
      expect(readNotesView('anonymous')).toBe('grid');

      await user.click(screen.getByRole('radio', { name: 'Lista' }));
      expect(readNotesView('anonymous')).toBe('list');
    });

    it('restores the saved view of the signed-in user', async () => {
      vi.spyOn(api, 'getMe').mockResolvedValue(makeMe({ username: 'ana' }));
      vi.spyOn(api, 'listNotes').mockResolvedValue({
        items: [makeNote({ id: 'n1', text: 'Nota da Ana' })],
        next_offset: null,
      });
      writeNotesView('ana', 'grid');
      writeNotesView('bob', 'list');

      renderWithProviders(<NotesPage />, { route: '/notes' });

      await screen.findByText('Nota da Ana');
      await waitFor(() =>
        expect(screen.getByText('Nota da Ana').closest('[data-view]')).toHaveAttribute('data-view', 'grid'),
      );
    });

    it('supports inline editing in grid mode', async () => {
      writeNotesView('anonymous', 'grid');
      const note = makeNote({ id: 'n1', text: 'Nota na grade', project_id: null, status: 'active' });
      vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });
      const updateSpy = vi.spyOn(api, 'updateNote').mockResolvedValue({
        ...note,
        text: 'Nota editada na grade',
        project_id: 'p1',
      });

      renderWithProviders(<NotesPage />, { route: '/notes' });
      const text = await screen.findByText('Nota na grade');
      expect(text.closest('[data-view]')).toHaveAttribute('data-view', 'grid');

      await user.click(screen.getByRole('button', { name: 'Editar' }));
      const editArea = screen.getByLabelText('Editar texto da nota');
      await user.clear(editArea);
      await user.type(editArea, 'Nota editada na grade');
      await user.selectOptions(screen.getByLabelText('Editar projeto da nota'), 'p1');
      await user.click(screen.getByRole('button', { name: 'Salvar' }));

      await waitFor(() => {
        expect(updateSpy).toHaveBeenCalledWith('n1', { text: 'Nota editada na grade', project_id: 'p1' });
      });
    });

    it('preserves inline edit draft and list element when toggling between list and grid', async () => {
      const note = makeNote({ id: 'n1', text: 'Texto original', project_id: null, status: 'active' });
      vi.spyOn(api, 'listNotes').mockResolvedValue({ items: [note], next_offset: null });

      renderWithProviders(<NotesPage />, { route: '/notes' });
      const text = await screen.findByText('Texto original');
      const initialList = text.closest('ul')!;

      await user.click(screen.getByRole('button', { name: 'Editar' }));
      const editArea = screen.getByLabelText('Editar texto da nota');
      await user.clear(editArea);
      await user.type(editArea, 'Rascunho em andamento');
      await user.selectOptions(screen.getByLabelText('Editar projeto da nota'), 'p2');

      await user.click(screen.getByRole('radio', { name: /grade/i }));

      expect(screen.getByLabelText('Editar texto da nota')).toHaveValue('Rascunho em andamento');
      expect(screen.getByLabelText('Editar projeto da nota')).toHaveValue('p2');
      expect(screen.getByLabelText('Editar texto da nota').closest('ul')).toBe(initialList);

      await user.click(screen.getByRole('radio', { name: 'Lista' }));

      expect(screen.getByLabelText('Editar texto da nota')).toHaveValue('Rascunho em andamento');
      expect(screen.getByLabelText('Editar projeto da nota')).toHaveValue('p2');
      expect(screen.getByLabelText('Editar texto da nota').closest('ul')).toBe(initialList);
    });
  });
});
