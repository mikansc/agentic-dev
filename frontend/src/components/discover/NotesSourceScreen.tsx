import { useInfiniteQuery, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useMemo, useRef, useState } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage as getApiErrorMessage } from '../../services/api';
import type { Note, NoteListParams } from '../../types/api';
import {
  Badge,
  Button,
  EmptyState,
  InsetCard,
  LoadingState,
  Muted,
  Notice,
  PlainList,
  Row,
  SegmentedControl,
  Stack,
  Text,
} from '../ui';
import type { IdeaSourceScreenProps } from './ideaSources';

type NotesScope = 'project' | 'all';

const SCOPE_OPTIONS = [
  { value: 'project', label: 'Projeto atual e globais' },
  { value: 'all', label: 'Todas as notas ativas' },
] as const;

function uniqueNotes(notes: Note[]): Note[] {
  return [...new Map(notes.map((note) => [note.id, note])).values()];
}

/**
 * Lists active personal notes for the Discover "Importar ideias" modal.
 * Defaults to notes linked to the current project plus unassigned notes, and
 * refills on mount so notes created via MCP appear immediately (D7, D8).
 */
export function NotesSourceScreen({ projectId, onImport }: IdeaSourceScreenProps) {
  const [scope, setScope] = useState<NotesScope>('project');

  const filterParams = useMemo<Omit<NoteListParams, 'offset'>>(
    () =>
      scope === 'project'
        ? { status: 'active', project_id: projectId, include_unassigned: true }
        : { status: 'active' },
    [scope, projectId],
  );

  const projectsQuery = useQuery({
    queryKey: queryKeys.projects,
    queryFn: api.listProjects,
  });

  const projectNames = useMemo(
    () => new Map((projectsQuery.data ?? []).map((project) => [project.id, project.name])),
    [projectsQuery.data],
  );

  const queryClient = useQueryClient();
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

  const notes = useMemo(
    () => uniqueNotes(notesQuery.data?.pages.flatMap((page) => page.items) ?? []),
    [notesQuery.data],
  );

  return (
    <Stack $gap={3}>
      <Row $justify="space-between" $gap={2}>
        <SegmentedControl
          aria-label="Escopo das notas"
          options={SCOPE_OPTIONS}
          value={scope}
          onChange={(value) => setScope(value as NotesScope)}
        />
      </Row>

      {notesQuery.isLoading && <LoadingState label="Carregando notas…" />}

      {notesQuery.isError && (
        <Notice
          $tone="danger"
          role="alert"
          action={
            <Button
              type="button"
              $size="sm"
              onClick={() =>
                void (notesQuery.isFetchNextPageError ? notesQuery.fetchNextPage() : notesQuery.refetch())
              }
              disabled={notesQuery.isFetching}
            >
              Tentar novamente
            </Button>
          }
        >
          {getApiErrorMessage(notesQuery.error)}
        </Notice>
      )}

      {notesQuery.isSuccess && notes.length === 0 && (
        <EmptyState
          title="Nenhuma nota ativa encontrada"
          description={
            scope === 'project'
              ? 'Não há notas ativas neste projeto nem notas globais sem projeto.'
              : 'Você ainda não possui notas ativas.'
          }
        />
      )}

      {notes.length > 0 && (
        <PlainList aria-label="Notas ativas" $gap={2}>
          {notes.map((note) => {
            const projectName = note.project_id ? projectNames.get(note.project_id) : undefined;
            const formattedDate = new Date(note.updated_at).toLocaleString('pt-BR', {
              dateStyle: 'short',
              timeStyle: 'short',
            });

            return (
              <InsetCard
                as="li"
                key={note.id}
                $gap={2}
                $padding={3}
                $radius="sm"
                $surface="surface"
              >
                <Row $justify="space-between" $gap={2}>
                  <Row $gap={2}>
                    <Badge $tone={projectName ? 'primary' : 'neutral'}>
                      {projectName ?? 'Sem projeto'}
                    </Badge>
                    <Muted>Atualizada em {formattedDate}</Muted>
                  </Row>
                </Row>

                <Text as="p" $size="md" $overflowWrap="anywhere">
                  {note.text}
                </Text>

                <Row $justify="flex-end">
                  <Button type="button" onClick={() => onImport(note.text)}>
                    Importar
                  </Button>
                </Row>
              </InsetCard>
            );
          })}
        </PlainList>
      )}

      {notesQuery.hasNextPage && (
        <Row $justify="center">
          <Button
            type="button"
            onClick={() => void notesQuery.fetchNextPage()}
            disabled={notesQuery.isFetchingNextPage}
          >
            {notesQuery.isFetchingNextPage ? 'Carregando…' : 'Carregar mais'}
          </Button>
        </Row>
      )}
    </Stack>
  );
}
