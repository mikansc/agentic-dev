import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useContext, useEffect, useState, type KeyboardEvent } from 'react';
import styled from 'styled-components';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import type { Board } from '../../types/api';
import { ProjectContext } from '../layout/ProjectContext';
import { Badge, ErrorText, Input, Label, Muted, Row, Stack, TextArea } from '../ui';
import { BOARD_DESCRIPTION_MAX, BOARD_NAME_MAX } from './NewBoardDialog';

type Field = 'name' | 'description';

const TitleLabel = styled(Label)`
  flex: 1;
`;

/**
 * Title and description of a board, edited in place and saved on blur or Enter; Esc puts back the saved
 * value (feature 026, FR-032). The prefix is read-only.
 */
export function BoardHeaderForm({ board }: { board: Board }) {
  const queryClient = useQueryClient();
  const contextProject = useContext(ProjectContext)?.project;
  const repositories = useQuery({
    queryKey: queryKeys.projectRepositories(board.project_id),
    queryFn: () => api.listProjectRepositories(board.project_id),
    initialData: contextProject?.id === board.project_id ? contextProject.repositories : undefined,
  });
  const activeRepositories = (repositories.data ?? []).filter((repo) => repo.unlinked_at == null);
  const [name, setName] = useState(board.name);
  const [description, setDescription] = useState(board.description ?? '');
  const [saved, setSaved] = useState(false);
  useEffect(() => setName(board.name), [board.name]);
  useEffect(() => setDescription(board.description ?? ''), [board.description]);

  const save = useMutation({
    mutationFn: (body: { name?: string; description?: string | null; default_repository_id?: string | null }) =>
      api.updateBoard(board.id, body),
    onSuccess: () => {
      setSaved(true);
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(board.project_id) });
    },
    onError: () => {
      setName(board.name);
      setDescription(board.description ?? '');
    },
  });

  const commit = (field: Field) => {
    if (field === 'name') {
      const value = name.trim();
      if (!value || value === board.name) return setName(board.name);
      save.mutate({ name: value });
    } else {
      const value = description.trim() || null;
      if (value === (board.description ?? null)) return;
      save.mutate({ description: value });
    }
  };
  const keys = (field: Field) => (e: KeyboardEvent<HTMLInputElement | HTMLTextAreaElement>) => {
    if (e.key === 'Escape') {
      e.preventDefault();
      if (field === 'name') setName(board.name);
      else setDescription(board.description ?? '');
    } else if (e.key === 'Enter' && (field === 'name' || !e.shiftKey)) {
      e.preventDefault();
      (e.target as HTMLElement).blur();
    }
  };

  return (
    <Stack $gap={2}>
      <Row $justify="space-between">
        <TitleLabel>
          Título
          <Input
            value={name}
            maxLength={BOARD_NAME_MAX}
            onChange={(e) => setName(e.target.value)}
            onBlur={() => commit('name')}
            onKeyDown={keys('name')}
          />
        </TitleLabel>
        <Label>
          Prefixo
          <Badge $mono aria-label={`Prefixo ${board.prefix}`}>
            {board.prefix}
          </Badge>
        </Label>
      </Row>
      <Label>
        Descrição
        <TextArea
          rows={2}
          value={description}
          maxLength={BOARD_DESCRIPTION_MAX}
          onChange={(e) => setDescription(e.target.value)}
          onBlur={() => commit('description')}
          onKeyDown={keys('description')}
        />
      </Label>
      {activeRepositories.length > 0 && (
        <Label>
          Repositório padrão
          <Input
            as="select"
            value={board.default_repository_id ?? ''}
            disabled={save.isPending}
            onChange={(e) => save.mutate({ default_repository_id: e.target.value || null })}
          >
            <option value="">Nenhum</option>
            {activeRepositories.map((repo) => (
              <option key={repo.id} value={repo.id}>
                {repo.label}
              </option>
            ))}
          </Input>
        </Label>
      )}
      <Muted aria-live="polite">{save.isPending ? 'Salvando…' : saved && !save.error ? 'Salvo' : ''}</Muted>
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
    </Stack>
  );
}
