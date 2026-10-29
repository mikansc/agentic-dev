import { useQuery } from '@tanstack/react-query';
import { BrainCircuit, Lock, Plus } from 'lucide-react';
import { useState, type ReactNode } from 'react';
import styled from 'styled-components';
import { nextTempId, usePhaseAutosave } from '../../hooks/usePhaseAutosave';
import { queryKeys } from '../../hooks/useWebSocket';
import { api, errorMessage } from '../../services/api';
import { Button, ErrorText, Muted, Panel, Row } from '../../styles/ui';
import type { ProjectPhase } from '../../types/api';
import { tabElementId, TabPanel } from '../layout/RouteTabs';
import { PhaseCardRow, RemoveDialog } from './PhaseCardRow';
import { PhaseFormModal } from './PhaseFormModal';
import { Grid, LockedPhaseBox, PipelineBox } from './PipelineBox';
import { PIPELINES_PANEL } from './PipelineSettings';
import { lockedMessage, MAX_PHASES } from './phaseRules';

const Notice = styled.p`
  margin: 0;
  display: flex;
  align-items: center;
  gap: 8px;
  padding: 8px 12px;
  border-radius: ${({ theme }) => theme.radii.sm};
  background: ${({ theme }) => theme.colors.primaryMuted};
`;

const EmptyState = styled.div`
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: ${({ theme }) => theme.space(3)};
`;

type Editing = { mode: 'add' } | { mode: 'edit'; phase: ProjectPhase };

interface Props {
  projectId: string;
  tabs?: ReactNode;
  onOpenAgents: () => void;
  onGoToColumns: () => void;
}

/** The "Fases da entrega" tab: phase cards and their agents, every action saved on the spot (feature 023). */
export function DeliveryPhasesTab({ projectId, tabs, onOpenAgents, onGoToColumns }: Props) {
  const autosave = usePhaseAutosave(projectId);
  const agents = useQuery({ queryKey: queryKeys.agents(projectId), queryFn: () => api.listAgents(projectId) });
  const [editing, setEditing] = useState<Editing | null>(null);
  const [removing, setRemoving] = useState<ProjectPhase | null>(null);
  const { config, phases, stepsByKey, pendingKeys, dispatch, status } = autosave;

  const body = () => {
    const failure = autosave.loadError ?? agents.error;
    if (failure) return <ErrorText>{errorMessage(failure)}</ErrorText>;
    if (autosave.isLoading || agents.isLoading || !config) return <Muted>Carregando fases…</Muted>;
    const locked = !config.editable;
    const full = phases.length >= MAX_PHASES;
    const catalog = agents.data ?? [];

    return (
      <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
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
              <Muted aria-live="polite">{status === 'saving' ? 'Salvando…' : status === 'saved' ? 'Salvo' : ''}</Muted>
              <Button
                type="button"
                $variant="primary"
                disabled={full || locked}
                title={full ? `Limite de ${MAX_PHASES} fases atingido.` : undefined}
                onClick={() => setEditing({ mode: 'add' })}
              >
                <Plus size={14} /> Adicionar fase
              </Button>
            </Row>
          </Row>
          {full && <Muted>Limite de {MAX_PHASES} fases atingido.</Muted>}

          {locked && (
            <Notice role="status">
              <Lock size={14} aria-hidden /> {lockedMessage(config.active_deliveries)}
            </Notice>
          )}
          {autosave.notice && <Notice role="status">{autosave.notice}</Notice>}
          {autosave.error && <ErrorText role="alert">{autosave.error}</ErrorText>}

          <PhaseCardRow
            phases={phases}
            disabledStructure={locked}
            pendingKeys={pendingKeys}
            onEdit={(phase) => setEditing({ mode: 'edit', phase })}
            onRemove={setRemoving}
            onMove={(key, toIndex) => dispatch({ kind: 'movePhase', key, toIndex })}
          />
        </Panel>

        {catalog.length === 0 ? (
          <Panel>
            <EmptyState>
              <strong>Nenhum agente cadastrado</strong>
              <Muted>
                Os pipelines são montados escolhendo agentes do catálogo do projeto. Cadastre o primeiro agente para
                começar.
              </Muted>
              <Button $variant="primary" onClick={onOpenAgents}>
                <BrainCircuit size={14} /> Cadastrar agente
              </Button>
            </EmptyState>
          </Panel>
        ) : (
          <>
            <Muted>
              Escolha os agentes de cada etapa. A ordem define a sequência: um passo só inicia se o anterior concluir com
              sucesso.
            </Muted>
            <Grid>
              {phases.map((phase) =>
                phase.key === 'execution' ? (
                  <LockedPhaseBox key={phase.key} title={phase.name} onGoToColumns={onGoToColumns} />
                ) : (
                  <PipelineBox
                    key={phase.key}
                    title={phase.name}
                    entries={stepsByKey[phase.key] ?? []}
                    agents={catalog}
                    disabled={pendingKeys.has(phase.key)}
                    onChange={(steps) => dispatch({ kind: 'setSteps', phaseKey: phase.key, steps })}
                    onOpenAgents={onOpenAgents}
                  />
                ),
              )}
            </Grid>
          </>
        )}

        {editing && (
          <PhaseFormModal
            mode={editing.mode}
            initial={editing.mode === 'edit' ? editing.phase : undefined}
            otherNames={phases.filter((p) => editing.mode === 'add' || p.key !== editing.phase.key).map((p) => p.name)}
            onClose={() => setEditing(null)}
            onSubmit={({ name, description }) => {
              setEditing(null);
              dispatch(
                editing.mode === 'add'
                  ? { kind: 'addPhase', tempId: nextTempId(), name, description }
                  : { kind: 'editPhase', key: editing.phase.key, name, description },
              );
            }}
          />
        )}
        {removing && (
          <RemoveDialog
            phase={removing}
            onClose={() => setRemoving(null)}
            onConfirm={() => {
              dispatch({ kind: 'removePhase', key: removing.key });
              setRemoving(null);
            }}
          />
        )}
      </div>
    );
  };

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
      {tabs}
      <TabPanel id={PIPELINES_PANEL} aria-labelledby={tabElementId(PIPELINES_PANEL, 'phases')}>
        {body()}
      </TabPanel>
    </div>
  );
}
