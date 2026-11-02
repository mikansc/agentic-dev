import { useMutation, useQueryClient } from '@tanstack/react-query';
import { ArrowRight, Bot, CheckCircle2, Save } from 'lucide-react';
import { useEffect, useState } from 'react';
import { stageLogKey, useLiveLogs } from '../../hooks/logStore';
import { useProjectPhases } from '../../hooks/useProjectPhases';
import { useSlotQueue } from '../../hooks/useSlotQueue';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Row, TextArea } from '../../styles/ui';
import { TASK_BREAKDOWN, type Delivery, type ExecutionPreview, type Stage } from '../../types/api';
import { stageWaitingText, WAITING_SLOT_HINT } from '../kanban/StatusBadge';
import { StageRuns } from '../runs/AgentRunList';
import { ExecutionConfirmDialog } from './ExecutionConfirmDialog';
import { Terminal } from '../terminal/Terminal';

// Hints for the default phases; keys never change on rename, and phases added by a project have none.
const HINTS: Record<string, string> = {
  discovery: 'Requisitos, escopo e critérios de aceite.',
  technical_studies: 'Inspeção do código, viabilidade e spikes.',
  technical_decisions: 'Registros de decisão (ADR) — revise e aprove o texto.',
  task_breakdown: 'Uma tarefa por item: "- [ ] Título" com detalhes indentados abaixo. Cada item vira um card no Backlog.',
};

const STATUS_LABEL: Record<Stage['status'], string> = {
  draft: 'Rascunho',
  waiting_slot: 'Aguardando vaga',
  running: 'Agentes executando…',
  approved: 'Aprovado',
  failed: 'Falhou',
};

interface Props {
  delivery: Delivery;
  stage: Stage;
  editable: boolean;
}

export function StageEditor({ delivery, stage, editable }: Props) {
  const queryClient = useQueryClient();
  const [content, setContent] = useState(stage.content);
  const [error, setError] = useState<string | null>(null);
  // Leaving Task Breakdown creates the cards on the default board: confirmed in a dialog first (FR-034).
  const [preview, setPreview] = useState<ExecutionPreview | null>(null);
  const liveLogs = useLiveLogs(stageLogKey(delivery.id, stage.phase));
  const dirty = content !== stage.content;
  const p = delivery.project_id;
  const phaseName = useProjectPhases(p).nameOf(stage.phase);
  const { positionOfStage } = useSlotQueue(p);

  // Adopt server-side content whenever it changes (agent output, saves from another tab).
  useEffect(() => setContent(stage.content), [stage.content]);

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: queryKeys.delivery(p, delivery.id) });
    void queryClient.invalidateQueries({ queryKey: queryKeys.deliveries(p) });
  };
  const mutation = useMutation({
    mutationFn: async (kind: 'save' | 'approve' | 'run' | 'advance') => {
      if (kind === 'save') return api.updateStage(p, delivery.id, stage.phase, content);
      if (kind === 'run') return api.runStage(p, delivery.id, stage.phase);
      if (kind === 'approve') {
        if (dirty) await api.updateStage(p, delivery.id, stage.phase, content);
        return api.approveStage(p, delivery.id, stage.phase);
      }
      return api.advanceDelivery(p, delivery.id);
    },
    onSuccess: () => {
      setError(null);
      setPreview(null);
      refresh();
    },
    onError: (err) => setError(errorMessage(err)),
  });
  const askExecution = useMutation({
    mutationFn: () => api.getExecutionPreview(p, delivery.id),
    onSuccess: (data) => {
      setError(null);
      setPreview(data);
    },
    onError: (err) => setError(errorMessage(err)),
  });
  const advance = () => (stage.phase === TASK_BREAKDOWN ? askExecution.mutate() : mutation.mutate('advance'));

  // Waiting for a runner slot (feature 028) locks the phase exactly like running agents.
  const waiting = stage.status === 'waiting_slot';
  const running = stage.status === 'running' || waiting;
  const tasks = stage.artifacts.tasks ?? [];

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between">
        <div>
          <strong>{phaseName}</strong> · <Muted>{STATUS_LABEL[stage.status]}</Muted>
          <div>
            <Muted>{HINTS[stage.phase]}</Muted>
          </div>
        </div>
        {editable && (
          <Button onClick={() => mutation.mutate('run')} disabled={running || mutation.isPending}>
            <Bot size={14} /> Executar agentes
          </Button>
        )}
      </Row>
      {waiting && (
        <Muted role="status" title={WAITING_SLOT_HINT}>
          {stageWaitingText(positionOfStage(delivery.id, stage.phase))}
        </Muted>
      )}
      {stage.artifacts.error && <ErrorText>Última execução: {String(stage.artifacts.error)}</ErrorText>}
      <TextArea
        aria-label={`Artefato ${phaseName}`}
        rows={14}
        value={content}
        readOnly={!editable || running}
        onChange={(e) => setContent(e.target.value)}
      />
      {stage.phase === 'task_breakdown' && tasks.length > 0 && !dirty && (
        <Muted>{tasks.length} tarefa(s) detectada(s) — serão criadas no Backlog ao concluir o refinamento.</Muted>
      )}
      {((running && !waiting) || liveLogs.length > 0) && <Terminal lines={liveLogs} emptyText="Aguardando saída dos agentes…" />}
      <details>
        <summary>
          <Muted>Respostas dos agentes desta fase</Muted>
        </summary>
        <StageRuns projectId={p} deliveryId={delivery.id} phase={stage.phase} />
      </details>
      {error && <ErrorText role="alert">{error}</ErrorText>}
      {editable && (
        <Row $justify="flex-end">
          <Button onClick={() => mutation.mutate('save')} disabled={!dirty || running || mutation.isPending}>
            <Save size={14} /> Salvar
          </Button>
          <Button
            onClick={() => mutation.mutate('approve')}
            disabled={running || mutation.isPending || (stage.status === 'approved' && !dirty)}
          >
            <CheckCircle2 size={14} /> Aprovar
          </Button>
          <Button
            $variant="primary"
            onClick={advance}
            disabled={stage.status !== 'approved' || dirty || mutation.isPending || askExecution.isPending}
          >
            {stage.phase === 'task_breakdown' ? 'Concluir refinamento' : 'Próxima fase'} <ArrowRight size={14} />
          </Button>
        </Row>
      )}
      {preview && (
        <ExecutionConfirmDialog
          preview={preview}
          pending={mutation.isPending}
          error={mutation.error ? errorMessage(mutation.error) : null}
          onConfirm={() => mutation.mutate('advance')}
          onCancel={() => setPreview(null)}
        />
      )}
    </div>
  );
}
