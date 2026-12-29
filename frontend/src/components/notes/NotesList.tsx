import { useMemo } from 'react';
import type { NotesView } from '../../services/preferences';
import type { Note, NoteStatus, NoteUpdate, Project } from '../../types/api';
import { Button, CardGrid, EmptyState, LoadingState, Notice, PlainList, Row, Stack } from '../ui';
import { NoteCard } from './NoteCard';

interface NotesListProps {
  notes: Note[];
  projects: Project[];
  status: NoteStatus;
  isLoading: boolean;
  isError: boolean;
  /** Whether any page is loaded: a next-page or refetch failure keeps the list and shows the error inline. */
  hasData: boolean;
  errorMessage?: string | null;
  isRetrying?: boolean;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  busyNoteId?: string | null;
  view?: NotesView;
  onLoadMore: () => void;
  onRetry: () => void;
  onUpdate: (noteId: string, body: NoteUpdate) => Promise<boolean>;
  onArchive: (noteId: string) => Promise<unknown>;
  onReopen: (noteId: string) => Promise<unknown>;
}

export function NotesList({
  notes,
  projects,
  status,
  isLoading,
  isError,
  hasData,
  errorMessage,
  isRetrying = false,
  hasNextPage,
  isFetchingNextPage,
  busyNoteId,
  view = 'list',
  onLoadMore,
  onRetry,
  onUpdate,
  onArchive,
  onReopen,
}: NotesListProps) {
  const projectNames = useMemo(() => new Map(projects.map((p) => [p.id, p.name])), [projects]);

  if (isLoading) {
    return <LoadingState label="Carregando notas…" />;
  }

  const errorNotice = isError && (
    <Notice
      $tone="danger"
      role="alert"
      action={
        <Button type="button" $size="sm" onClick={onRetry} disabled={isRetrying}>
          Tentar novamente
        </Button>
      }
    >
      {errorMessage ?? 'Não foi possível carregar as notas.'}
    </Notice>
  );

  if (isError && !hasData) {
    return errorNotice;
  }

  if (notes.length === 0) {
    return (
      <Stack $gap={3}>
        {errorNotice}
        <EmptyState
          title={status === 'archived' ? 'Nenhuma nota arquivada' : 'Nenhuma nota encontrada'}
          description={
            status === 'archived'
              ? 'As notas arquivadas aparecerão aqui quando você arquivar uma anotação ativa.'
              : 'Use o campo acima para capturar uma nova nota rapidamente.'
          }
        />
      </Stack>
    );
  }

  const List = view === 'grid' ? CardGrid : PlainList;

  return (
    <Stack $gap={3}>
      <List $gap={3}>
        {notes.map((note) => (
          <li key={note.id}>
            <NoteCard
              note={note}
              projects={projects}
              projectName={note.project_id ? projectNames.get(note.project_id) : undefined}
              isBusy={busyNoteId === note.id}
              view={view}
              onUpdate={onUpdate}
              onArchive={onArchive}
              onReopen={onReopen}
            />
          </li>
        ))}
      </List>

      {errorNotice}

      {hasNextPage && (
        <Row $justify="center">
          <Button type="button" onClick={onLoadMore} disabled={isFetchingNextPage}>
            {isFetchingNextPage ? 'Carregando…' : 'Carregar mais'}
          </Button>
        </Row>
      )}
    </Stack>
  );
}
