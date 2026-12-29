import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { NoteCaptureForm } from '../components/notes/NoteCaptureForm';
import { NoteFilters, toNoteListParams, type NoteProjectFilter } from '../components/notes/NoteFilters';
import { NotesList } from '../components/notes/NotesList';
import { Notice, PageHeader, Stack } from '../components/ui';
import { useCurrentUsername } from '../hooks/useCurrentUsername';
import { queryKeys } from '../hooks/useWebSocket';
import { api, errorMessage as getApiErrorMessage } from '../services/api';
import { readNotesView, writeNotesView, type NotesView } from '../services/preferences';
import type { NoteCreate, NoteStatus, NoteUpdate } from '../types/api';

export function NotesPage() {
  const queryClient = useQueryClient();
  const { username } = useCurrentUsername();
  const [status, setStatus] = useState<NoteStatus>('active');
  const [projectFilter, setProjectFilter] = useState<NoteProjectFilter>('all');
  const [busyNoteId, setBusyNoteId] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [view, setView] = useState<NotesView>(() => readNotesView(username) ?? 'list');

  useEffect(() => setView(readNotesView(username) ?? 'list'), [username]);

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects,
    queryFn: api.listProjects,
  });
  const projects = projectsQuery.data ?? [];

  const filterParams = useMemo(() => toNoteListParams(status, projectFilter), [status, projectFilter]);
  const notesQueryKey = useMemo(() => queryKeys.notesList(filterParams), [filterParams]);
  const previousNotesKey = useRef<readonly unknown[] | null>(null);

  const notesQuery = useInfiniteQuery({
    queryKey: notesQueryKey,
    initialPageParam: 0,
    queryFn: ({ pageParam }) => api.listNotes({ ...filterParams, offset: pageParam }),
    getNextPageParam: (lastPage) => lastPage.next_offset ?? undefined,
    refetchOnMount: 'always',
  });

  // Cada mudança de filtro começa em offset 0: a variante anterior perde as páginas acumuladas,
  // então voltar a ela não restaura páginas antigas nem refaz cada uma delas.
  useEffect(() => {
    const previous = previousNotesKey.current;
    previousNotesKey.current = notesQueryKey;
    if (previous && JSON.stringify(previous) !== JSON.stringify(notesQueryKey)) {
      queryClient.removeQueries({ queryKey: previous, exact: true });
    }
  }, [notesQueryKey, queryClient]);

  const notes = useMemo(() => notesQuery.data?.pages.flatMap((page) => page.items) ?? [], [notesQuery.data]);

  const createMutation = useMutation({
    mutationFn: (body: NoteCreate) => api.createNote(body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.notes }),
  });

  const updateMutation = useMutation({
    mutationFn: ({ noteId, body }: { noteId: string; body: NoteUpdate }) => api.updateNote(noteId, body),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.notes }),
  });

  const archiveMutation = useMutation({
    mutationFn: (noteId: string) => api.archiveNote(noteId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.notes }),
  });

  const reopenMutation = useMutation({
    mutationFn: (noteId: string) => api.reopenNote(noteId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: queryKeys.notes }),
  });

  async function runNoteAction(noteId: string, action: () => Promise<unknown>): Promise<boolean> {
    setBusyNoteId(noteId);
    setActionError(null);
    try {
      await action();
      return true;
    } catch (error) {
      setActionError(getApiErrorMessage(error));
      return false;
    } finally {
      setBusyNoteId(null);
    }
  }

  return (
    <Stack $gap={5}>
      <PageHeader
        title="Notas"
        description="Capture anotações rápidas, vincule a um projeto quando quiser e reutilize no Discover."
      />

      <NoteCaptureForm
        projects={projects}
        isSubmitting={createMutation.isPending}
        errorMessage={createMutation.isError ? getApiErrorMessage(createMutation.error) : null}
        onCreate={(payload) => createMutation.mutateAsync(payload)}
      />

      {actionError && (
        <Notice $tone="danger" role="alert" onDismiss={() => setActionError(null)}>
          {actionError}
        </Notice>
      )}

      <NoteFilters
        status={status}
        onStatusChange={setStatus}
        projectFilter={projectFilter}
        onProjectFilterChange={setProjectFilter}
        projects={projects}
        view={view}
        onViewChange={(next) => {
          setView(next);
          writeNotesView(username, next);
        }}
      />

      <NotesList
        notes={notes}
        projects={projects}
        status={status}
        isLoading={notesQuery.isLoading}
        isError={notesQuery.isError}
        hasData={notesQuery.data !== undefined}
        errorMessage={notesQuery.isError ? getApiErrorMessage(notesQuery.error) : null}
        hasNextPage={Boolean(notesQuery.hasNextPage)}
        isFetchingNextPage={notesQuery.isFetchingNextPage}
        busyNoteId={busyNoteId}
        view={view}
        onLoadMore={() => void notesQuery.fetchNextPage()}
        isRetrying={notesQuery.isFetching}
        onRetry={() => void (notesQuery.isFetchNextPageError ? notesQuery.fetchNextPage() : notesQuery.refetch())}
        onUpdate={(noteId, body) => runNoteAction(noteId, () => updateMutation.mutateAsync({ noteId, body }))}
        onArchive={(noteId) => runNoteAction(noteId, () => archiveMutation.mutateAsync(noteId))}
        onReopen={(noteId) => runNoteAction(noteId, () => reopenMutation.mutateAsync(noteId))}
      />
    </Stack>
  );
}
