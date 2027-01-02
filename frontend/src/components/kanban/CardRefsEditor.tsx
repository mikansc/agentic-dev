import { useMutation } from '@tanstack/react-query';
import { useState } from 'react';
import { api, errorMessage } from '../../services/api';
import type { Epic, TaskCard } from '../../types/api';
import { Button, ErrorText, Row, Stack } from '../ui';
import { CardRefsPicker } from './CardRefsPicker';

/** Whether the card's decision and requirement links can be edited in isolation (AD-510, D8). */
export function canEditRefs(card: TaskCard, epic: Epic | undefined): epic is Epic {
  return (
    !card.is_archived &&
    card.type !== 'epic' &&
    epic !== undefined &&
    epic.id === card.epic_id &&
    epic.status !== 'completed' &&
    epic.archived_at === null
  );
}

function sameList(a: string[], b: string[]): boolean {
  return a.length === b.length && a.every((item, index) => item === b[index]);
}

/**
 * Edits only the card's links to the epic's decisions and PRD requirements, in any column and even while an
 * agent runs: the request carries nothing else, so the queue, the column, the status and the job stay as they are.
 */
export function CardRefsEditor({ card, epic, onSaved }: { card: TaskCard; epic: Epic; onSaved: (card: TaskCard) => void }) {
  const [open, setOpen] = useState(false);
  const [decisionKeys, setDecisionKeys] = useState<string[]>([]);
  const [requirementRefs, setRequirementRefs] = useState<string[]>([]);
  const currentDecisions = card.decision_keys ?? [];
  const currentRequirements = card.requirement_refs ?? [];
  const save = useMutation({
    mutationFn: () =>
      api.updateCard(card.id, {
        ...(sameList(decisionKeys, currentDecisions) ? {} : { decision_keys: decisionKeys }),
        ...(sameList(requirementRefs, currentRequirements) ? {} : { requirement_refs: requirementRefs }),
      }),
    onSuccess: (updated) => {
      onSaved(updated);
      setOpen(false);
    },
  });
  const unchanged = sameList(decisionKeys, currentDecisions) && sameList(requirementRefs, currentRequirements);

  if (!open) {
    return (
      <Row>
        <Button
          type="button"
          onClick={() => {
            setDecisionKeys(currentDecisions);
            setRequirementRefs(currentRequirements);
            save.reset();
            setOpen(true);
          }}
        >
          Editar vínculos
        </Button>
      </Row>
    );
  }
  return (
    <Stack $gap={3} role="group" aria-label="Editar vínculos do card">
      <CardRefsPicker
        epic={epic}
        decisionKeys={decisionKeys}
        requirementRefs={requirementRefs}
        onDecisionKeys={setDecisionKeys}
        onRequirementRefs={setRequirementRefs}
        disabled={save.isPending}
      />
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
      <Row>
        <Button type="button" onClick={() => setOpen(false)} disabled={save.isPending}>
          Cancelar
        </Button>
        <Button $variant="primary" type="button" onClick={() => save.mutate()} disabled={unchanged || save.isPending}>
          Salvar vínculos
        </Button>
      </Row>
    </Stack>
  );
}
