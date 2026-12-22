import { QueryClient } from '@tanstack/react-query';
import { screen, within } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeNote, makeProject } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { NoteListParams } from '../../types/api';
import { NotesSourceScreen } from './NotesSourceScreen';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.restoreAllMocks();
  user = setupUser();
  vi.spyOn(api, 'listProjects').mockResolvedValue([
    makeProject({ id: 'p1', name: 'Alpha' }),
    makeProject({ id: 'p2', name: 'Beta' }),
  ]);
});

describe('NotesSourceScreen', () => {
  it('loads active notes for the current project plus unassigned notes by default', async () => {
    const listSpy = vi.spyOn(api, 'listNotes').mockResolvedValue({
      items: [
        makeNote({ id: 'n1', project_id: 'p1', text: 'Ideia do projeto Alpha', updated_at: '2026-10-28T14:30:00Z' }),
        makeNote({ id: 'n2', project_id: null, text: 'Ideia global sem projeto', updated_at: '2026-10-28T15:00:00Z' }),
      ],
      next_offset: null,
    });

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />);

    expect(await screen.findByText('Ideia do projeto Alpha')).toBeInTheDocument();
    expect(screen.getByText('Ideia global sem projeto')).toBeInTheDocument();
    expect(screen.getByText('Alpha')).toBeInTheDocument();
    expect(screen.getByText('Sem projeto')).toBeInTheDocument();
    expect(screen.getAllByText(/Atualizada em/)).toHaveLength(2);
    expect(listSpy).toHaveBeenCalledWith({
      status: 'active',
      project_id: 'p1',
      include_unassigned: true,
      offset: 0,
    });
  });

  it('switches to all active notes when selecting "Todas as notas ativas"', async () => {
    const listSpy = vi
      .spyOn(api, 'listNotes')
      .mockResolvedValueOnce({
        items: [makeNote({ id: 'n1', project_id: 'p1', text: 'Nota do Alpha' })],
        next_offset: null,
      })
      .mockResolvedValueOnce({
        items: [
          makeNote({ id: 'n1', project_id: 'p1', text: 'Nota do Alpha' }),
          makeNote({ id: 'n3', project_id: 'p2', text: 'Nota do Beta' }),
        ],
        next_offset: null,
      });

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText('Nota do Alpha')).toBeInTheDocument();

    await user.click(screen.getByRole('radio', { name: 'Todas as notas ativas' }));

    expect(await screen.findByText('Nota do Beta')).toBeInTheDocument();
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(listSpy).toHaveBeenLastCalledWith({
      status: 'active',
      offset: 0,
    });
  });

  it('calls onImport with note text without mutating the note or creating an idea', async () => {
    const onImport = vi.fn();
    const createIdeaSpy = vi.spyOn(api, 'createIdea');
    const archiveSpy = vi.spyOn(api, 'archiveNote');
    const updateSpy = vi.spyOn(api, 'updateNote');

    vi.spyOn(api, 'listNotes').mockResolvedValue({
      items: [makeNote({ id: 'n1', project_id: 'p1', text: 'Texto pronto para importar' })],
      next_offset: null,
    });

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={onImport} />);
    const item = (await screen.findByText('Texto pronto para importar')).closest('li')!;
    await user.click(within(item).getByRole('button', { name: 'Importar' }));

    expect(onImport).toHaveBeenCalledWith('Texto pronto para importar');
    expect(createIdeaSpy).not.toHaveBeenCalled();
    expect(archiveSpy).not.toHaveBeenCalled();
    expect(updateSpy).not.toHaveBeenCalled();
  });

  it('paginates with "Carregar mais" when next_offset is returned', async () => {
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

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />);
    expect(await screen.findByText('Primeira nota')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    expect(await screen.findByText('Segunda nota')).toBeInTheDocument();
    expect(listSpy).toHaveBeenLastCalledWith({
      status: 'active',
      project_id: 'p1',
      include_unassigned: true,
      offset: 1,
    });
  });

  it('refetches on mount to reflect notes created externally via MCP', async () => {
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    const listSpy = vi
      .spyOn(api, 'listNotes')
      .mockResolvedValueOnce({
        items: [makeNote({ id: 'n1', text: 'Nota inicial' })],
        next_offset: null,
      })
      .mockResolvedValueOnce({
        items: [
          makeNote({ id: 'n2', text: 'Nota criada via MCP' }),
          makeNote({ id: 'n1', text: 'Nota inicial' }),
        ],
        next_offset: null,
      });

    const firstMount = renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />, { client });
    expect(await screen.findByText('Nota inicial')).toBeInTheDocument();
    firstMount.unmount();

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />, { client });
    expect(await screen.findByText('Nota criada via MCP')).toBeInTheDocument();
    expect(listSpy).toHaveBeenCalledTimes(2);
  });

  it('shows empty state and error retry', async () => {
    vi.spyOn(api, 'listNotes')
      .mockRejectedValueOnce(new Error('Falha de rede'))
      .mockResolvedValueOnce({ items: [], next_offset: null });

    renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />);

    expect(await screen.findByRole('alert')).toHaveTextContent('Falha de rede');
    await user.click(screen.getByRole('button', { name: 'Tentar novamente' }));

    expect(await screen.findByText('Nenhuma nota ativa encontrada')).toBeInTheDocument();
  });

  it('returns to offset 0 without restoring page 2 from cache when switching scope filter back', async () => {
    let projectFirstPageCalls = 0;
    const listSpy = vi.spyOn(api, 'listNotes').mockImplementation((params?: NoteListParams) => {
      if (!params?.project_id) return Promise.resolve({ items: [], next_offset: null });
      if (params.offset === 1) {
        return Promise.resolve({ items: [makeNote({ id: 'n2', text: 'Nota da página 2' })], next_offset: null });
      }
      projectFirstPageCalls += 1;
      // O refetch ao voltar fica pendente para observar o que o cache entrega.
      if (projectFirstPageCalls > 1) return new Promise(() => {});
      return Promise.resolve({ items: [makeNote({ id: 'n1', text: 'Nota da página 1' })], next_offset: 1 });
    });

    const { client } = renderWithProviders(<NotesSourceScreen projectId="p1" onImport={vi.fn()} />);
    await screen.findByText('Nota da página 1');
    await user.click(screen.getByRole('button', { name: 'Carregar mais' }));
    await screen.findByText('Nota da página 2');

    await user.click(screen.getByRole('radio', { name: 'Todas as notas ativas' }));
    await screen.findByText('Nenhuma nota ativa encontrada');
    await user.click(screen.getByRole('radio', { name: 'Projeto atual e globais' }));

    expect(listSpy).toHaveBeenLastCalledWith({
      status: 'active',
      project_id: 'p1',
      include_unassigned: true,
      offset: 0,
    });
    const cached = client.getQueryData<{ pages: unknown[] }>(
      queryKeys.notesList({ status: 'active', project_id: 'p1', include_unassigned: true }),
    );
    expect(cached?.pages.length ?? 0).toBeLessThanOrEqual(1);
    expect(screen.queryByText('Nota da página 2')).not.toBeInTheDocument();
  });
});
