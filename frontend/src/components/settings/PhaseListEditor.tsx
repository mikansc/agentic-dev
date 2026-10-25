import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Lock, Plus, RotateCcw, Save, Trash2 } from 'lucide-react';
import { AxiosError } from 'axios';
import { useEffect, useState, type FormEvent } from 'react';
import styled from 'styled-components';
import { useProjectPhases } from '../../hooks/useProjectPhases';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorCode, errorMessage, type ApiErrorBody } from '../../services/api';
import { Button, ErrorText, Input, Muted, Panel, Row } from '../../styles/ui';
import type { PhaseConfig, ProjectPhase } from '../../types/api';
import { Modal } from '../layout/Modal';

export const MAX_PHASES = 12;
export const MAX_PHASE_NAME = 60;
export const STALE_MESSAGE = 'A configuração de fases mudou. Recarregue para continuar.';
export const lockedMessage = (active: number) =>
  active === 1
    ? 'Arquive ou exclua a entrega ativa para editar as fases.'
    : `Arquive ou exclua as ${active} entregas ativas para editar as fases.`;

/** One row of the draft; `key` is absent for a phase added in this edit. */
interface DraftPhase {
  uid: string;
  key?: string;
  name: string;
  fixed: boolean;
  agent_count: number;
}

let uidCounter = 0;
const nextUid = () => `ph${++uidCounter}`;

const toDraft = (phases: ProjectPhase[]): DraftPhase[] =>
  phases.map(({ key, name, fixed, agent_count }) => ({ uid: nextUid(), key, name, fixed, agent_count }));

/** Client-side copy of the server rules (research R3), so mistakes show before saving. */
function nameErrors(draft: DraftPhase[]): Record<number, string> {
  const errors: Record<number, string> = {};
  const seen = new Set<string>();
  draft.forEach((phase, i) => {
    const name = phase.name.trim();
    if (!name) errors[i] = 'Informe um nome.';
    else if (name.length > MAX_PHASE_NAME) errors[i] = `Use no máximo ${MAX_PHASE_NAME} caracteres.`;
    else if (seen.has(name.toLocaleLowerCase())) errors[i] = 'Já existe uma fase com esse nome.';
    seen.add(name.toLocaleLowerCase());
  });
  return errors;
}

/** Per-row messages of a 422, from the service ("errors") or from request validation ("detail"). */
function serverErrors(error: unknown): { rows: Record<number, string>; general: string[] } {
  const body = error instanceof AxiosError ? (error.response?.data as ApiErrorBody | undefined) : undefined;
  const items = (body?.errors ?? body?.detail) as { loc: (string | number)[]; msg: string }[] | string | undefined;
  const rows: Record<number, string> = {};
  const general: string[] = [];
  if (!Array.isArray(items)) return { rows, general };
  for (const { loc, msg } of items) {
    const index = loc[2];
    if (loc[1] === 'phases' && typeof index === 'number') rows[index] = msg;
    else general.push(msg);
  }
  return { rows, general };
}

const List = styled.ol`
  list-style: none;
  margin: 0;
  padding: 0;
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

const Item = styled.li`
  display: grid;
  /* Fixed last column so rows with a lock and rows with a remove button line up. */
  grid-template-columns: 28px 1fr 36px;
  align-items: start;
  gap: 8px;
  > span:first-child {
    padding-top: 8px;
    color: ${({ theme }) => theme.colors.textMuted};
    text-align: right;
  }
`;

const Notice = styled.p`
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

const Select = styled.select`
  padding: 8px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ theme }) => theme.colors.border};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ theme }) => theme.colors.text};
`;

function RemoveDialog({ phase, onConfirm, onClose }: { phase: DraftPhase; onConfirm: () => void; onClose: () => void }) {
  return (
    <Modal title={`Remover a fase "${phase.name}"`} onClose={onClose}>
      <Muted>
        {phase.agent_count === 0
          ? 'Esta fase não tem agentes configurados.'
          : `Esta fase tem ${phase.agent_count} ${phase.agent_count === 1 ? 'agente configurado' : 'agentes configurados'}; essa configuração será perdida. Os agentes continuam no catálogo.`}
      </Muted>
      <Muted>Entregas arquivadas mantêm o relatório com esta fase. A remoção só vale ao salvar.</Muted>
      <Row $justify="flex-end">
        <Button type="button" onClick={onClose}>
          Cancelar
        </Button>
        <Button $variant="danger" type="button" onClick={onConfirm}>
          <Trash2 size={14} /> Remover
        </Button>
      </Row>
    </Modal>
  );
}

/** Edits the project's phases as a draft saved in one request (FR-007). */
export function PhaseListEditor({ projectId }: { projectId: string }) {
  const queryClient = useQueryClient();
  const { config } = useProjectPhases(projectId);
  const [draft, setDraft] = useState<DraftPhase[] | null>(null);
  const [baseVersion, setBaseVersion] = useState<number | null>(null);
  const [dirty, setDirty] = useState(false);
  const [removing, setRemoving] = useState<DraftPhase | null>(null);
  const [newName, setNewName] = useState('');
  const [newPosition, setNewPosition] = useState(0);

  const reset = (data: PhaseConfig) => {
    setDraft(toDraft(data.phases));
    setBaseVersion(data.version);
    setDirty(false);
    // New phases go right before the fixed ones unless the user picks another place.
    setNewPosition(Math.max(data.phases.length - 2, 0));
  };
  useEffect(() => {
    if (config && !dirty) reset(config);
  }, [config, dirty]);

  const save = useMutation({
    mutationFn: (rows: DraftPhase[]) =>
      api.updatePhases(projectId, {
        version: baseVersion ?? 0,
        phases: rows.map(({ key, name }) => (key ? { key, name: name.trim() } : { name: name.trim() })),
      }),
    onSuccess: (data) => {
      queryClient.setQueryData(queryKeys.phases(projectId), data);
      void queryClient.invalidateQueries({ queryKey: queryKeys.pipeline(projectId) });
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      reset(data);
    },
    onError: (error) => {
      if (errorCode(error) !== 'phases_locked') return;
      // Someone started a delivery meanwhile: show the lock now and reload the real configuration.
      const active = (error as AxiosError<{ active_deliveries?: number }>).response?.data?.active_deliveries ?? 1;
      queryClient.setQueryData<PhaseConfig>(queryKeys.phases(projectId), (old) =>
        old ? { ...old, editable: false, active_deliveries: active } : old,
      );
      void queryClient.invalidateQueries({ queryKey: queryKeys.phases(projectId) });
    },
  });

  if (!config || !draft) return <Muted>Carregando fases…</Muted>;

  const edit = (next: DraftPhase[]) => {
    setDraft(next);
    setDirty(true);
    save.reset();
  };
  const local = nameErrors(draft);
  const server = save.error ? serverErrors(save.error) : { rows: {}, general: [] };
  const stale = (dirty && config.version !== baseVersion) || errorCode(save.error) === 'phases_changed';
  const lastFree = draft.length - 2; // new phases go before Task Breakdown and Execution
  const locked = !config.editable;
  const full = draft.length >= MAX_PHASES;

  const add = (e: FormEvent) => {
    e.preventDefault();
    const name = newName.trim();
    if (!name || full || locked) return;
    const at = Math.min(newPosition, lastFree);
    edit([...draft.slice(0, at), { uid: nextUid(), name, fixed: false, agent_count: 0 }, ...draft.slice(at)]);
    setNewName('');
    setNewPosition(lastFree + 1);
  };
  const remove = (phase: DraftPhase) => edit(draft.filter((p) => p.uid !== phase.uid));

  return (
    <Panel aria-labelledby="phase-list-title" style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
      <Row $justify="space-between">
        <div>
          <strong id="phase-list-title">Fases da entrega</strong>
          <div>
            <Muted>
              Adicione, renomeie ou remova fases de refinamento. <Lock size={11} /> Lista de Tarefas e Execução são
              fixas no fim: podem ser renomeadas, mas não removidas.
            </Muted>
          </div>
        </div>
        <Row>
          <Button type="button" onClick={() => reset(config)} disabled={!dirty || save.isPending}>
            <RotateCcw size={14} /> Descartar
          </Button>
          <Button
            $variant="primary"
            type="button"
            onClick={() => save.mutate(draft)}
            disabled={!dirty || stale || locked || Object.keys(local).length > 0 || save.isPending}
          >
            <Save size={14} /> Salvar fases
          </Button>
        </Row>
      </Row>

      {locked && (
        <Notice role="status">
          <Lock size={14} aria-hidden /> {lockedMessage(config.active_deliveries)}
        </Notice>
      )}

      {stale && !locked && (
        <Notice role="status">
          {STALE_MESSAGE}
          <Button type="button" onClick={() => reset(config)}>
            Recarregar
          </Button>
        </Notice>
      )}

      <List aria-label="Lista de fases">
        {draft.map((phase, i) => {
          const message = local[i] ?? server.rows[i];
          return (
            <Item key={phase.uid}>
              <span>{i + 1}.</span>
              <div>
                <Input
                  aria-label={`Nome da fase ${i + 1}`}
                  aria-invalid={message ? true : undefined}
                  value={phase.name}
                  disabled={locked}
                  onChange={(e) => edit(draft.map((p) => (p.uid === phase.uid ? { ...p, name: e.target.value } : p)))}
                />
                {message && <ErrorText>{message}</ErrorText>}
                {!message && phase.name.trim().length > MAX_PHASE_NAME - 10 && (
                  <Muted>
                    {phase.name.trim().length}/{MAX_PHASE_NAME}
                  </Muted>
                )}
              </div>
              {phase.fixed ? (
                <Muted style={{ paddingTop: 8, textAlign: 'center' }} title="Fase fixa" aria-label="Fase fixa">
                  <Lock size={14} aria-hidden />
                </Muted>
              ) : (
                <Button
                  type="button"
                  $variant="ghost"
                  aria-label={`Remover ${phase.name}`}
                  disabled={locked}
                  onClick={() => (phase.key ? setRemoving(phase) : remove(phase))}
                >
                  <Trash2 size={14} />
                </Button>
              )}
            </Item>
          );
        })}
      </List>

      <form onSubmit={add}>
        <Row>
          <Input
            aria-label="Nome da nova fase"
            placeholder="Nova fase"
            value={newName}
            maxLength={MAX_PHASE_NAME}
            onChange={(e) => setNewName(e.target.value)}
            disabled={full || locked}
          />
          <Select
            aria-label="Posição da nova fase"
            value={Math.min(newPosition, lastFree)}
            onChange={(e) => setNewPosition(Number(e.target.value))}
            disabled={full || locked}
          >
            {draft.slice(0, lastFree + 1).map((phase, i) => (
              <option key={phase.uid} value={i}>
                Antes de {phase.name || `fase ${i + 1}`}
              </option>
            ))}
          </Select>
          <Button type="submit" disabled={!newName.trim() || full || locked}>
            <Plus size={14} /> Adicionar fase
          </Button>
        </Row>
        {full && <Muted>Limite de {MAX_PHASES} fases atingido.</Muted>}
      </form>

      {server.general.map((msg) => (
        <ErrorText key={msg} role="alert">
          {msg}
        </ErrorText>
      ))}
      {save.error && !stale && !locked && Object.keys(server.rows).length === 0 && server.general.length === 0 && (
        <ErrorText role="alert">{errorMessage(save.error)}</ErrorText>
      )}

      {removing && (
        <RemoveDialog
          phase={removing}
          onClose={() => setRemoving(null)}
          onConfirm={() => {
            remove(removing);
            setRemoving(null);
          }}
        />
      )}
    </Panel>
  );
}
