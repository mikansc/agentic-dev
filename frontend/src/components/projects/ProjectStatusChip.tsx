import styled from 'styled-components';
import { StatusDotBadge } from '../ui';

const Chip = styled.span`
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
`;

interface Props {
  running: number;
  queued: number;
  failed: number;
}

/**
 * Compact live status of one project for its home card (feature 038, FR-003): running / queued /
 * failed counts with semantic tones; a quiet neutral marker when nothing is happening. Never
 * color-only — every value carries its label.
 */
export function ProjectStatusChip({ running, queued, failed }: Props) {
  if (running === 0 && queued === 0 && failed === 0) {
    return (
      <Chip>
        <StatusDotBadge $tone="neutral">Sem atividade</StatusDotBadge>
      </Chip>
    );
  }
  return (
    <Chip aria-label="Estado do projeto">
      {running > 0 && (
        <StatusDotBadge $tone="info" $pulse>
          {running} em execução
        </StatusDotBadge>
      )}
      {queued > 0 && <StatusDotBadge $tone="warning">{queued} na fila</StatusDotBadge>}
      {failed > 0 && <StatusDotBadge $tone="danger">{failed} com falha</StatusDotBadge>}
    </Chip>
  );
}
