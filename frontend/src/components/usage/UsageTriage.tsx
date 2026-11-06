import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Input, Label, Muted, Row } from '../../styles/ui';
import { TRIAGE_NOTE_MAX, type AgentCallGroup, type TriageDecision, type TriageDecisionInput } from '../../types/api';

export const TRIAGE_LABELS: Record<TriageDecision, string> = {
  script: 'Virar script',
  smaller_model: 'Usar modelo menor',
  cache: 'Usar cache',
  keep: 'Manter como está',
};

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surface};
  color: ${({ theme }) => theme.colors.text};
`;

const Warning = styled.p`
  margin: 0;
  font-size: 12px;
  color: ${({ theme }) => theme.colors.warning};
`;

const Current = styled.p`
  margin: 0;
  font-size: 13px;
`;

/** Who decided, as the audit trail names people: GitHub login, else the email. */
const decider = (by: { email: string; github_login: string | null } | null) => (by ? (by.github_login ?? by.email) : null);

/** The current decision of a group, with the form to replace it (RF-18, RF-19). */
export function UsageTriage({ group, projectId }: { group: AgentCallGroup; projectId: string }) {
  const queryClient = useQueryClient();
  const { triage } = group;
  const [decision, setDecision] = useState<TriageDecisionInput>(triage?.decision ?? 'none');
  const [note, setNote] = useState(triage?.note ?? '');
  const stage = group.stage_kind && group.stage_key ? { kind: group.stage_kind, key: group.stage_key } : null;

  const save = useMutation({
    mutationFn: () =>
      api.saveAgentCallTriage(projectId, {
        stage_kind: stage!.kind,
        stage_key: stage!.key,
        agent_id: group.agent_id,
        agent_name: group.agent_name,
        decision,
        note: decision === 'none' ? null : note.trim() || null,
      }),
    onSuccess: (saved) => {
      if (!saved) setNote('');
      return queryClient.invalidateQueries({ queryKey: ['usage', 'call-groups', projectId] });
    },
  });

  const submit = (e: FormEvent) => {
    e.preventDefault();
    save.mutate();
  };

  if (!stage) return <Muted>Chamadas sem etapa não podem ser triadas.</Muted>;

  const unchanged = decision === (triage?.decision ?? 'none') && (decision === 'none' || note.trim() === (triage?.note ?? ''));

  return (
    <form onSubmit={submit} aria-label="Triagem do grupo">
      {triage && (
        <Current data-testid="current-triage">
          <strong>Decisão atual: {TRIAGE_LABELS[triage.decision]}</strong>
          <Muted>
            {' '}
            · {decider(triage.decided_by) ?? 'usuário removido'} em {new Date(triage.decided_at).toLocaleDateString('pt-BR')}
          </Muted>
          {triage.note && <Muted> · “{triage.note}”</Muted>}
        </Current>
      )}
      {triage && group.agent_changed && (
        <Warning role="status">
          O agente mudou de versão desde esta decisão
          {triage.agent_version !== null ? ` (decidida na v${triage.agent_version})` : ''}. Revise a triagem.
        </Warning>
      )}
      <Row $gap={2}>
        <Label>
          Decisão
          <Select value={decision} onChange={(e) => setDecision(e.target.value as TriageDecisionInput)}>
            <option value="none">Sem decisão</option>
            {(Object.keys(TRIAGE_LABELS) as TriageDecision[]).map((d) => (
              <option key={d} value={d}>
                {TRIAGE_LABELS[d]}
              </option>
            ))}
          </Select>
        </Label>
        <Label style={{ flex: 1, minWidth: 200 }}>
          Nota
          <Input
            value={note}
            maxLength={TRIAGE_NOTE_MAX}
            disabled={decision === 'none'}
            onChange={(e) => setNote(e.target.value)}
            placeholder="Por quê (opcional)"
          />
        </Label>
        <Button type="submit" disabled={save.isPending || unchanged}>
          {save.isPending ? 'Salvando…' : 'Salvar triagem'}
        </Button>
      </Row>
      {save.error && <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>}
    </form>
  );
}
