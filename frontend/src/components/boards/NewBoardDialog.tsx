import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useContext, useState, type FormEvent } from 'react';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage } from '../../services/api';
import type { Board } from '../../types/api';
import { isValidPrefix, normalizePrefix, PREFIX_MAX, suggestPrefix } from '../../utils/boardPrefix';
import { ProjectContext } from '../layout/ProjectContext';
import { Button, ErrorText, Input, Label, Modal, Muted, Row, Stack, TextArea } from '../ui';

export const BOARD_NAME_MAX = 60;
export const BOARD_DESCRIPTION_MAX = 160;

type Field = 'name' | 'prefix' | 'description';

/** Which field a server error belongs to (data-model.md, "Mapa de validação → erro"). */
export function boardErrorField(code: string | undefined): Field | null {
  if (code === 'board_name_taken' || code === 'board_name_invalid') return 'name';
  if (code === 'prefix_taken' || code === 'prefix_invalid') return 'prefix';
  if (code === 'board_description_too_long') return 'description';
  return null;
}

/**
 * "Novo quadro": name, prefix and description (feature 026). The prefix follows the name until the user
 * edits it; it is upper-cased as typed and never changes after creation.
 */
export function NewBoardDialog({
  projectId,
  boards,
  onCreated,
  onClose,
}: {
  projectId: string;
  boards: Board[];
  onCreated: (board: Board) => void;
  onClose: () => void;
}) {
  const queryClient = useQueryClient();
  const contextProject = useContext(ProjectContext)?.project;
  const repositories = useQuery({
    queryKey: queryKeys.projectRepositories(projectId),
    queryFn: () => api.listProjectRepositories(projectId),
    initialData: contextProject?.id === projectId ? contextProject.repositories : undefined,
  });
  const activeRepositories = (repositories.data ?? []).filter((repo) => repo.unlinked_at == null);
  const taken = boards.map((b) => b.prefix);
  const [name, setName] = useState('');
  const [prefix, setPrefix] = useState('');
  const [prefixEdited, setPrefixEdited] = useState(false);
  const [description, setDescription] = useState('');
  const [defaultRepositoryId, setDefaultRepositoryId] = useState('');
  const shownPrefix = prefixEdited ? prefix : name.trim() ? suggestPrefix(name, taken) : '';

  const create = useMutation({
    mutationFn: () =>
      api.createBoard(projectId, {
        name: name.trim(),
        prefix: shownPrefix,
        description: description.trim() || null,
        ...(defaultRepositoryId ? { default_repository_id: defaultRepositoryId } : {}),
      }),
    onSuccess: (board) => {
      // In the cache before navigating: the edit page looks the new board up by its prefix.
      queryClient.setQueryData<Board[]>(queryKeys.boards(projectId), (old) => [...(old ?? []), board]);
      void queryClient.invalidateQueries({ queryKey: queryKeys.boards(projectId) });
      onCreated(board);
    },
  });
  const field = boardErrorField(errorCode(create.error));
  const fieldError = (f: Field) => (field === f ? errorMessage(create.error) : null);
  const invalid =
    !name.trim() || name.trim().length > BOARD_NAME_MAX || !isValidPrefix(shownPrefix) || description.trim().length > BOARD_DESCRIPTION_MAX;

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!invalid) create.mutate();
  };

  return (
    <Modal title="Novo quadro" onClose={onClose}>
      <form onSubmit={submit}>
        <Stack $gap={3}>
        <Label>
          Nome
          <Input autoFocus value={name} maxLength={BOARD_NAME_MAX} onChange={(e) => setName(e.target.value)} />
        </Label>
        {fieldError('name') && <ErrorText role="alert">{fieldError('name')}</ErrorText>}
        <Label>
          Prefixo
          <Input
            value={shownPrefix}
            maxLength={PREFIX_MAX}
            aria-describedby="new-board-prefix-hint"
            onChange={(e) => {
              setPrefixEdited(true);
              setPrefix(normalizePrefix(e.target.value));
            }}
          />
        </Label>
        <Muted id="new-board-prefix-hint">
          De 2 a 10 letras. Forma a chave dos cards (ex.: {shownPrefix || 'SPEC'}-1) e não pode ser alterado depois.
        </Muted>
        {fieldError('prefix') && <ErrorText role="alert">{fieldError('prefix')}</ErrorText>}
        <Label>
          Descrição
          <TextArea rows={2} value={description} onChange={(e) => setDescription(e.target.value)} />
        </Label>
        <Muted>
          {description.trim().length}/{BOARD_DESCRIPTION_MAX}
        </Muted>
        {fieldError('description') && <ErrorText role="alert">{fieldError('description')}</ErrorText>}
        {activeRepositories.length > 0 && (
          <Label>
            Repositório padrão (opcional)
            <Input
              as="select"
              value={defaultRepositoryId}
              onChange={(e) => setDefaultRepositoryId(e.target.value)}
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
        {create.error && !field && <ErrorText role="alert">{errorMessage(create.error)}</ErrorText>}
          <Row $justify="flex-end">
            <Button type="button" onClick={onClose}>
              Cancelar
            </Button>
            <Button $variant="primary" type="submit" disabled={invalid || create.isPending}>
              Criar quadro
            </Button>
          </Row>
        </Stack>
      </form>
    </Modal>
  );
}
