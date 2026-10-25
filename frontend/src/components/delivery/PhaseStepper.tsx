import { Check } from 'lucide-react';
import styled from 'styled-components';
import type { DeliveryPhase, ProjectPhase } from '../../types/api';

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
}

export function PhaseStepper({ phases, current, selected, onSelect }: Props) {
  const currentIdx = phases.findIndex((p) => p.key === current);
  return (
    <Steps aria-label="Fases da entrega">
      {phases.map(({ key: phase, name }, idx) => {
        const state = idx < currentIdx ? 'done' : idx === currentIdx ? 'current' : 'todo';
        return (
          <Step key={phase} $state={state} $selected={phase === selected} aria-current={state === 'current' ? 'step' : undefined}>
            <button type="button" disabled={state === 'todo'} onClick={() => onSelect(phase)}>
              {state === 'done' && <Check size={13} />}
              {idx + 1}. {name}
            </button>
          </Step>
        );
      })}
    </Steps>
  );
}
