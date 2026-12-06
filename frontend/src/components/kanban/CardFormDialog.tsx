import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { boardShowsCard, queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Row, TextArea } from '../../styles/ui';
import type { CardInput, TaskCard } from '../../types/api';
import { Modal } from '../layout/Modal';

const TITLE_MAX = 300;

/** Replaces the card in every cached board list of the project that shows it, and drops it from the others. */
export function upsertBoardCard(client: ReturnType<typeof useQueryClient>, card: TaskCard): void {
  for (const [key] of client.getQueriesData<TaskCard[]>({ queryKey: ['board', card.project_id] })) {
    const visible = boardShowsCard(key, card);
    client.setQueryData<TaskCard[]>(key, (old) => {
      if (!old) return old;
      const rest = old.filter((c) => c.id !== card.id);
      return visible ? [...rest, card] : rest;
    });
  }
}

/** Only the fields that differ from the card, so an edit never overwrites what it did not change. */
function changes(card: TaskCard, input: CardInput): Partial<CardInput> {
  const diff: Partial<CardInput> = {};
  if (input.title !== card.title) diff.title = input.title;
  if (input.description !== card.description) diff.description = input.description;
  if (input.epic_id !== card.epic_id) diff.epic_id = input.epic_id;
  return diff;
}

interface Props {
  projectId: string;
  /** Board of a new card (feature 026); ignored when editing `card`. */
  boardId?: string;
  card?: TaskCard;
  onClose: () => void;
}

/**
 * Creates a card in the Backlog of `boardId`, standalone or linked to an active epic (FR-011),
 * or edits an idle Backlog card when `card` is given (FR-013). Epic cards live on any board (feature 029).
 */
export function CardFormDialog({ projectId, boardId, card, onClose }: Props) {
  const queryClient = useQueryClient();
  const [title, setTitle] = useState(card?.title ?? '');
  const [description, setDescription] = useState(card?.description ?? '');
  const [epicId, setEpicId] = useState(card?.epic_id ?? '');
  const epics = useQuery({ queryKey: queryKeys.epics(projectId), queryFn: () => api.listEpics(projectId) });
  const input: CardInput = {
    title: title.trim(),
    description,
    epic_id: epicId || null,
    ...(!card && boardId ? { board_id: boardId } : {}),
  };

  const save = useMutation({
    mutationFn: () => {
      if (!card) return api.createProjectCard(projectId, input);
      const diff = changes(card, input);
      return Object.keys(diff).length ? api.updateCard(card.id, diff) : Promise.resolve(card);
    },
    onSuccess: (saved) => {
      upsertBoardCard(queryClient, saved);
      onClose();
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (input.title) save.mutate();
  };

  return (
    <Modal title={card ? 'Editar card' : 'Novo card'} onClose={onClose}>
      <form onSubmit={submit} style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
        <Label>
          Título
          <Input value={title} onChange={(e) => setTitle(e.target.value)} maxLength={TITLE_MAX} required autoFocus />
        </Label>
        <Label>
          Descrição
          <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={20} />
        </Label>
        <Label>
          Épico
          <Input as="select" value={epicId} onChange={(e) => setEpicId(e.target.value)}>
            <option value="">Nenhum</option>
            {epics.data?.map((epic) => (
              <option key={epic.id} value={epic.id}>
                {epic.title}
              </option>
            ))}
          </Input>
        </Label>
        {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
        <Row $justify="flex-end">
          <Button type="button" onClick={onClose}>
            Cancelar
          </Button>
          <Button $variant="primary" type="submit" disabled={!input.title || save.isPending}>
            Salvar
          </Button>
        </Row>
      </form>
    </Modal>
  );
}
