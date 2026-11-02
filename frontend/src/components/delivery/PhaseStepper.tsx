import { Check, Hourglass } from 'lucide-react';
import { useId } from 'react';
import styled from 'styled-components';
import type { DeliveryPhase, ProjectPhase, Stage } from '../../types/api';
import { stageWaitingText, WAITING_SLOT_HINT } from '../kanban/StatusBadge';

const Steps = styled.ol`
  display: flex;
  gap: 4px;
  list-style: none;
  margin: 0;
  padding: 0;
  overflow-x: auto;
`;

const Step = styled.li<{ $state: 'done' | 'current' | 'todo'; $selected: boolean }>`
  flex: 1;
  min-width: 130px;
  button {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px 10px;
    border: none;
    border-bottom: 2px solid
      ${({ $state, theme }) =>
        $state === 'done' ? theme.colors.success : $state === 'current' ? theme.colors.primary : theme.colors.border};
    background: ${({ $selected, theme }) => ($selected ? theme.colors.surfaceRaised : 'transparent')};
    color: ${({ $state, theme }) => ($state === 'todo' ? theme.colors.textMuted : theme.colors.text)};
    cursor: ${({ $state }) => ($state === 'todo' ? 'default' : 'pointer')};
    font-weight: ${({ $state }) => ($state === 'current' ? 600 : 400)};
  }
`;

interface Props {
  /** The project's phases, in order. */
  phases: ProjectPhase[];
  current: DeliveryPhase;
  selected: DeliveryPhase;
  onSelect: (phase: DeliveryPhase) => void;
  /** The delivery's stages, to show the ones waiting for a runner slot (feature 028). */
  stages?: Pick<Stage, 'phase' | 'status'>[];
  /** Project-wide slot queue position of a phase of this delivery. */
  queuePositionOf?: (phase: DeliveryPhase) => number | null;
}

const Waiting = styled.span`
  display: inline-flex;
  margin-left: auto;
  color: ${({ theme }) => theme.colors.warning};
`;

const Hidden = styled.span`
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip: rect(0 0 0 0);
  white-space: nowrap;
`;

export function PhaseStepper({ phases, current, selected, onSelect, stages, queuePositionOf }: Props) {
  const idPrefix = useId();
  const currentIdx = phases.findIndex((p) => p.key === current);
  return (
    <Steps aria-label="Fases da entrega">
      {phases.map(({ key: phase, name }, idx) => {
        const state = idx < currentIdx ? 'done' : idx === currentIdx ? 'current' : 'todo';
        const waiting = stages?.some((s) => s.phase === phase && s.status === 'waiting_slot');
        const waitingId = `${idPrefix}-${phase}-waiting`;
        return (
          <Step key={phase} $state={state} $selected={phase === selected} aria-current={state === 'current' ? 'step' : undefined}>
            <button
              type="button"
              disabled={state === 'todo'}
              onClick={() => onSelect(phase)}
              aria-describedby={waiting ? waitingId : undefined}
            >
              {state === 'done' && <Check size={13} />}
              {idx + 1}. {name}
              {waiting && (
                <Waiting title={`${stageWaitingText(queuePositionOf?.(phase))}. ${WAITING_SLOT_HINT}`}>
                  <Hourglass size={13} aria-hidden />
                  <Hidden id={waitingId}>{stageWaitingText(queuePositionOf?.(phase))}</Hidden>
                </Waiting>
              )}
            </button>
          </Step>
        );
      })}
    </Steps>
  );
}
