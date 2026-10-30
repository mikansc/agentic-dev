import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import { useBoards } from '../../hooks/useBoards';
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
  if (input.delivery_id !== card.delivery_id) diff.delivery_id = input.delivery_id;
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
 * Creates a card in the Backlog of `boardId`, standalone or linked to an active delivery (FR-011),
 * or edits an idle Backlog card when `card` is given (FR-013). Delivery cards live only on the default
 * board (feature 026, FR-020), so the delivery field shows there only.
 */
export function CardFormDialog({ projectId, boardId, card, onClose }: Props) {
  const queryClient = useQueryClient();
  const boards = useBoards(projectId);
  const targetBoard = card?.board_id ?? boardId;
  // Until the boards load, assume the default board (where most cards are) rather than hide the field.
  const onDefaultBoard = !targetBoard || !boards.data || (boards.data.find((b) => b.id === targetBoard)?.is_default ?? false);
  const [title, setTitle] = useState(card?.title ?? '');
  const [description, setDescription] = useState(card?.description ?? '');
  const [deliveryId, setDeliveryId] = useState(card?.delivery_id ?? '');
  const deliveries = useQuery({ queryKey: queryKeys.deliveries(projectId), queryFn: () => api.listDeliveries(projectId) });
  const input: CardInput = {
    title: title.trim(),
    description,
    // Off the default board the link cannot change: keep what the card has (none for new cards).
    delivery_id: onDefaultBoard ? deliveryId || null : (card?.delivery_id ?? null),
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
          <TextArea value={description} onChange={(e) => setDescription(e.target.value)} rows={6} />
        </Label>
        {onDefaultBoard && (
          <Label>
            Entrega
            <Input as="select" value={deliveryId} onChange={(e) => setDeliveryId(e.target.value)}>
              <option value="">Nenhuma</option>
              {deliveries.data?.map((d) => (
                <option key={d.id} value={d.id}>
                  {d.title}
                </option>
              ))}
            </Input>
          </Label>
        )}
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
