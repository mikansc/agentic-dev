import { Bot } from 'lucide-react';
import { Link } from 'react-router';
import styled from 'styled-components';
import { useMyRunners } from '../../hooks/useMyRunners';
import { RUNNER_PATH } from '../../routes/paths';
import { NAVBAR_COMPACT_MAX } from '../layout/navbarLayout';

const StatusLink = styled(Link)<{ $on: boolean }>`
  display: inline-flex;
  align-items: center;
  gap: 6px;
  padding: 5px 10px;
  border-radius: ${({ theme }) => theme.radii.sm};
  border: 1px solid ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.warning)};
  background: ${({ theme }) => theme.colors.surfaceRaised};
  color: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.textMuted)};
  font-size: 13px;
  text-decoration: none;
  white-space: nowrap;
  &:hover { background: ${({ theme }) => theme.colors.surface}; }
  @media (max-width: ${NAVBAR_COMPACT_MAX}px) { .label { display: none; } }
`;

const Dot = styled.span<{ $on: boolean }>`
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: ${({ $on, theme }) => ($on ? theme.colors.success : theme.colors.warning)};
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
    <StatusLink to={RUNNER_PATH} $on={online > 0} data-testid="runner-status" title="Ver os seus runners" aria-label={text}>
      <Bot size={14} aria-hidden />
      <Dot $on={online > 0} aria-hidden />
      <span className="label">{text}</span>
    </StatusLink>
  );
}
