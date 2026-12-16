import { useMemo } from 'react';
import type { Note, NoteStatus, NoteUpdate, Project } from '../../types/api';
import { Button, EmptyState, LoadingState, Notice, PlainList, Row, Stack } from '../ui';
import { NoteCard } from './NoteCard';

interface NotesListProps {
  notes: Note[];
  projects: Project[];
  status: NoteStatus;
  isLoading: boolean;
  isError: boolean;
  errorMessage?: string | null;
  hasNextPage: boolean;
  isFetchingNextPage: boolean;
  busyNoteId?: string | null;
  onLoadMore: () => void;
  onRetry: () => void;
  onUpdate: (noteId: string, body: NoteUpdate) => Promise<unknown>;
  onArchive: (noteId: string) => Promise<unknown>;
  onReopen: (noteId: string) => Promise<unknown>;
}

export function NotesList({
  notes,
  projects,
  status,
  isLoading,
  isError,
  errorMessage,
  hasNextPage,
  isFetchingNextPage,
  busyNoteId,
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

  if (isError) {
    return (
      <Notice
        $tone="danger"
        role="alert"
        action={
          <Button type="button" $size="sm" onClick={onRetry}>
            Tentar novamente
          </Button>
        }
      >
        {errorMessage ?? 'Não foi possível carregar as notas.'}
      </Notice>
    );
  }

  if (notes.length === 0) {
    return (
      <EmptyState
        title={status === 'archived' ? 'Nenhuma nota arquivada' : 'Nenhuma nota encontrada'}
        description={
          status === 'archived'
            ? 'As notas arquivadas aparecerão aqui quando você arquivar uma anotação ativa.'
            : 'Use o campo acima para capturar uma nova nota rapidamente.'
        }
      />
    );
  }

  return (
    <Stack $gap={3}>
      <PlainList $gap={3}>
        {notes.map((note) => (
          <li key={note.id}>
            <NoteCard
              note={note}
              projects={projects}
              projectName={note.project_id ? projectNames.get(note.project_id) : undefined}
              isBusy={busyNoteId === note.id}
              onUpdate={onUpdate}
              onArchive={onArchive}
              onReopen={onReopen}
            />
          </li>
        ))}
      </PlainList>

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
