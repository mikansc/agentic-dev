import { Bot } from 'lucide-react';
import styled from 'styled-components';
import { useMyRunners } from '../../hooks/useMyRunners';
import { RUNNER_PATH } from '../../routes/paths';
import { ButtonLink, StatusDotBadge } from '../ui';
import { NAVBAR_COMPACT_MAX } from '../layout/navbarLayout';

const StatusButton = styled(ButtonLink)`
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) {
    .label { display: none; }
  }
`;

/** "Runner online", "2 runners online" or "Runner offline": the user's own machines (D8). */
export function runnerStatusText(online: number): string {
  if (online === 0) return 'Runner offline';
  return online === 1 ? 'Runner online' : `${online} runners online`;
}

/**
 * Status of the user's own runner machines, linking to /runner (D12). Follows the runner list that
 * RUNNER_STATUS events refresh, and its 30 s rule, so it changes live.
 */
export function RunnerStatusButton() {
  const { runners } = useMyRunners();
  const online = runners?.filter((r) => r.online).length ?? 0;
  const text = runnerStatusText(online);
  return (
    <StatusButton
      to={RUNNER_PATH}
      $size="sm"
      data-testid="runner-status"
      title="Ver os seus runners"
      aria-label={text}
    >
      <Bot size={14} aria-hidden />
      <StatusDotBadge $tone={online > 0 ? 'success' : 'warning'} aria-hidden />
      <span className="label">{text}</span>
    </StatusButton>
  );
}
