import { arrayMove } from '@dnd-kit/sortable';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AxiosError } from 'axios';
import { useCallback, useRef, useState } from 'react';
import { nextStepUid } from '../components/settings/PipelineBox';
import type { StepDraft } from '../components/settings/StepEditor';
import { api, errorCode, errorMessage } from '../services/api';
import type { PhaseConfig, Pipeline, ProjectPhase } from '../types/api';
import { queryKeys } from './useWebSocket';

/** One user action on the phases tab, saved in order by the queue (research R5). */
export type PhaseIntent =
  | { kind: 'addPhase'; tempId: string; name: string; description: string | null }
  | { kind: 'editPhase'; key: string; name: string; description: string | null }
  /** `toIndex` counts the free (non-fixed) phases only. */
  | { kind: 'movePhase'; key: string; toIndex: number }
  | { kind: 'removePhase'; key: string }
  | { kind: 'setSteps'; phaseKey: string; steps: StepDraft[] };

export type AutosaveStatus = 'idle' | 'saving' | 'saved';

export const CONFLICT_NOTICE = 'As fases foram alteradas em outro lugar. A configuração atual foi recarregada.';

let tempCounter = 0;
/** Key of a phase added on screen but not saved yet. */
const TEMP_PREFIX = 'tmp_';
export const nextTempId = () => `${TEMP_PREFIX}${++tempCounter}`;

const withPositions = (phases: ProjectPhase[]) => phases.map((p, position) => ({ ...p, position }));

/** The phase list after one intent; step intents leave it untouched. */
export function applyPhaseIntent(phases: ProjectPhase[], intent: PhaseIntent): ProjectPhase[] {
  switch (intent.kind) {
    case 'addPhase': {
      // New phases go last among the free ones, right before Task Breakdown.
      const at = phases.findIndex((p) => p.fixed);
      const index = at === -1 ? phases.length : at;
      const added: ProjectPhase = {
        key: intent.tempId,
        name: intent.name,
        description: intent.description,
        position: index,
        fixed: false,
        agent_count: 0,
      };
      return withPositions([...phases.slice(0, index), added, ...phases.slice(index)]);
    }
    case 'editPhase':
      return phases.map((p) => (p.key === intent.key ? { ...p, name: intent.name, description: intent.description } : p));
    case 'movePhase': {
      const free = phases.filter((p) => !p.fixed);
      const from = free.findIndex((p) => p.key === intent.key);
      if (from === -1) return phases;
      const to = Math.max(0, Math.min(intent.toIndex, free.length - 1));
      return withPositions([...arrayMove(free, from, to), ...phases.filter((p) => p.fixed)]);
    }
    case 'removePhase':
      return withPositions(phases.filter((p) => p.key !== intent.key));
    case 'setSteps':
      return phases;
  }
}

/** What the screen shows: the confirmed state with every pending intent applied in order. */
export function applyIntents(
  phases: ProjectPhase[],
  stepsByKey: Record<string, StepDraft[]>,
  pending: PhaseIntent[],
): { phases: ProjectPhase[]; stepsByKey: Record<string, StepDraft[]> } {
  let shown = phases;
  const steps = { ...stepsByKey };
  for (const intent of pending) {
    shown = applyPhaseIntent(shown, intent);
    if (intent.kind === 'setSteps') steps[intent.phaseKey] = intent.steps;
    if (intent.kind === 'removePhase') delete steps[intent.key];
  }
  // agent_count is the number of steps of the phase, so it follows the steps shown.
  return { phases: shown.map((p) => (steps[p.key] ? { ...p, agent_count: steps[p.key]!.length } : p)), stepsByKey: steps };
}

const keyOf = (intent: PhaseIntent): string | undefined =>
  intent.kind === 'setSteps' ? intent.phaseKey : intent.kind === 'addPhase' ? undefined : intent.key;

const rekey = (intent: PhaseIntent, from: string, to: string): PhaseIntent => {
  if ((intent.kind === 'editPhase' || intent.kind === 'movePhase' || intent.kind === 'removePhase') && intent.key === from)
    return { ...intent, key: to };
  if (intent.kind === 'setSteps' && intent.phaseKey === from) return { ...intent, phaseKey: to };
  return intent;
};

/**
 * Autosave of the "Fases da entrega" tab: every action shows at once and is saved through a serial queue.
 * Each request is built from the latest confirmed state, so quick actions never conflict on `version`.
 * A failure undoes only its own action; `phases_changed` drops everything pending and reloads.
 */
export function usePhaseAutosave(projectId: string) {
  const queryClient = useQueryClient();
  const phasesKey = queryKeys.phases(projectId);
  const pipelineKey = queryKeys.pipeline(projectId);
  const phasesQuery = useQuery({ queryKey: phasesKey, queryFn: () => api.getPhases(projectId) });
  const pipelineQuery = useQuery({ queryKey: pipelineKey, queryFn: () => api.getPipeline(projectId) });

  const queue = useRef<PhaseIntent[]>([]);
  const running = useRef(false);
  const tempKeys = useRef(new Map<string, string>());
  // Last uids shown per phase, so server responses keep the dnd-kit items mounted.
  const shownUids = useRef(new Map<string, StepDraft[]>());
  const [pending, setPending] = useState<PhaseIntent[]>([]);
  const [status, setStatus] = useState<AutosaveStatus>('idle');
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const run = useCallback(
    async (raw: PhaseIntent) => {
      // An action dispatched while its phase was still being added carries the temporary key.
      const key = keyOf(raw);
      const real = key && tempKeys.current.get(key);
      const intent = key && real ? rekey(raw, key, real) : raw;
      if (intent.kind === 'setSteps') {
        const steps = intent.steps.map(({ agent_id, chain_previous }) => ({ agent_id, chain_previous }));
        const saved = await api.updatePipeline(projectId, { phases: { [intent.phaseKey]: steps } });
        // A refetch started before this save would bring the old steps back.
        await queryClient.cancelQueries({ queryKey: pipelineKey });
        queryClient.setQueryData(pipelineKey, saved);
        return;
      }
      const confirmed = queryClient.getQueryData<PhaseConfig>(phasesKey);
      if (!confirmed) throw new Error('Configuração de fases não carregada.');
      const before = new Set(confirmed.phases.map((p) => p.key));
      const next = applyPhaseIntent(confirmed.phases, intent);
      const saved = await api.updatePhases(projectId, {
        version: confirmed.version,
        phases: next.map(({ key, name, description }) =>
          before.has(key) ? { key, name, description } : { name, description },
        ),
      });
      await queryClient.cancelQueries({ queryKey: phasesKey });
      queryClient.setQueryData(phasesKey, saved);
      void queryClient.invalidateQueries({ queryKey: pipelineKey });
      void queryClient.invalidateQueries({ queryKey: queryKeys.agents(projectId) });
      if (intent.kind === 'addPhase') {
        const key = saved.phases.find((p) => !before.has(p.key))?.key;
        if (key) {
          tempKeys.current.set(intent.tempId, key);
          queue.current = queue.current.map((i) => rekey(i, intent.tempId, key));
        }
      }
    },
    [projectId, queryClient, phasesKey, pipelineKey],
  );

  const drain = useCallback(async () => {
    if (running.current) return;
    running.current = true;
    // "Salvo" only when the last job of the queue succeeded; otherwise its error is on screen.
    let failed = false;
    while (queue.current.length > 0) {
      const intent = queue.current[0]!;
      try {
        await run(intent);
        queue.current = queue.current.slice(1);
        failed = false;
        setError(null);
        setNotice(null);
      } catch (e) {
        failed = true;
        const code = errorCode(e);
        if (code === 'phases_changed') {
          // Pending actions were based on a version the user never saw: drop them all and reload.
          queue.current = [];
          setNotice(CONFLICT_NOTICE);
          setError(null);
          void queryClient.invalidateQueries({ queryKey: phasesKey });
          void queryClient.invalidateQueries({ queryKey: pipelineKey });
        } else {
          queue.current = queue.current.slice(1);
          // Later actions on a phase that was never created have nothing to apply to.
          if (intent.kind === 'addPhase') queue.current = queue.current.filter((i) => keyOf(i) !== intent.tempId);
          setError(errorMessage(e));
          if (code === 'phases_locked') {
            // Someone started a delivery meanwhile: show the lock now and reload the real configuration.
            const active = (e as AxiosError<{ active_deliveries?: number }>).response?.data?.active_deliveries ?? 1;
            queryClient.setQueryData<PhaseConfig>(phasesKey, (old) =>
              old ? { ...old, editable: false, active_deliveries: active } : old,
            );
            void queryClient.invalidateQueries({ queryKey: phasesKey });
          }
        }
      }
      setPending(queue.current);
    }
    running.current = false;
    setStatus(failed ? 'idle' : 'saved');
  }, [run, queryClient, phasesKey, pipelineKey]);

  const dispatch = useCallback(
    (intent: PhaseIntent) => {
      queue.current = [...queue.current, intent];
      setPending(queue.current);
      setStatus('saving');
      void drain();
    },
    [drain],
  );

  // Read the cache directly: it already holds a response saved in the same tick that removed its intent.
  const config = queryClient.getQueryData<PhaseConfig>(phasesKey) ?? phasesQuery.data;
  const pipeline = queryClient.getQueryData<Pipeline>(pipelineKey) ?? pipelineQuery.data;

  const confirmedSteps: Record<string, StepDraft[]> = {};
  for (const phase of pipeline?.phases ?? []) {
    const previous = [...(shownUids.current.get(phase.key) ?? [])];
    confirmedSteps[phase.key] = phase.steps.map(({ agent_id, chain_previous }) => {
      // Reuse the uid of the same agent shown before (in order), else a new one.
      const match = previous.findIndex((p) => p.agent_id === agent_id);
      const uid = match === -1 ? nextStepUid() : previous.splice(match, 1)[0]!.uid;
      return { uid, agent_id, chain_previous };
    });
  }
  const shown = applyIntents(config?.phases ?? [], confirmedSteps, pending);
  for (const [key, steps] of Object.entries(shown.stepsByKey)) shownUids.current.set(key, steps);

  const pendingKeys = new Set(shown.phases.filter((p) => p.key.startsWith(TEMP_PREFIX)).map((p) => p.key));

  return {
    config,
    phases: shown.phases,
    stepsByKey: shown.stepsByKey,
    /** Phases added on screen whose key the server has not returned yet. */
    pendingKeys,
    dispatch,
    status,
    error,
    notice,
    isLoading: phasesQuery.isLoading || pipelineQuery.isLoading,
    loadError: phasesQuery.error ?? pipelineQuery.error,
  };
}
