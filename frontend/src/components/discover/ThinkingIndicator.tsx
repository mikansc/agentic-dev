import { Square } from 'lucide-react';
import styled, { keyframes } from 'styled-components';
import { useDiscoverLog } from '../../hooks/useDiscoverLog';
import type { IdeaTurn, IdeaTurnKind } from '../../types/api';
import { Button, Disclosure, Row } from '../ui';
import { HarnessBadge } from '../agents/AgentCatalog';
import { ChatBubbleSurface } from './ChatBubbleSurface';

const blink = keyframes`
  0%, 80%, 100% { opacity: 0.2; }
  40% { opacity: 1; }
`;

const Thinking = styled.span`
  color: ${({ theme }) => theme.colors.textMuted};
  font-size: ${({ theme }) => theme.fontSize.md};
  span {
    display: inline-block;
    animation: ${blink} 1.4s infinite both;
  }
  span:nth-child(2) { animation-delay: 0.2s; }
  span:nth-child(3) { animation-delay: 0.4s; }
  @media (prefers-reduced-motion: reduce) {
    span { animation: none; opacity: 1; }
  }
`;

const Activity = styled(Disclosure)`
  font-size: ${({ theme }) => theme.fontSize.sm};
  color: ${({ theme }) => theme.colors.textMuted};
  pre {
    margin: ${({ theme }) => theme.space(1.5)} 0 0;
    max-height: 200px;
    overflow: auto;
    padding: ${({ theme }) => theme.space(2)};
    border-radius: ${({ theme }) => theme.radii.sm};
    background: ${({ theme }) => theme.colors.terminalBg};
    font-family: ${({ theme }) => theme.font.mono};
    white-space: pre-wrap;
  }
`;

const THINKING: Record<IdeaTurnKind, string> = { chat: 'Pensando', close: 'Gerando PRD', tech_close: 'Gerando decisões' };
// The turn waits for the project's clone on the user's machine (epic 3a00a718, RF-05): the agent starts on its own
// once the clone is there, and the user can still stop waiting.
const WAITING_CLONE = 'Aguardando o clone do projeto';

interface Props {
  ideaId: string;
  turn: IdeaTurn;
  onCancel: () => void;
  cancelling?: boolean;
}

/** The agent's "typing" bubble while a turn runs (from `idea.active_turn`), with stop and live activity. */
export function ThinkingIndicator({ ideaId, turn, onCancel, cancelling = false }: Props) {
  const lines = useDiscoverLog(ideaId, turn.id);
  const waiting = turn.status === 'waiting_clone';
  return (
    <ChatBubbleSurface data-testid="thinking-indicator">
      <Row $justify="space-between">
        <Row $gap={2}>
          <Thinking role="status" aria-label={waiting ? WAITING_CLONE : `${THINKING[turn.kind]}…`}>
            {waiting ? (
              WAITING_CLONE
            ) : (
              <>
                {THINKING[turn.kind]}
                <span aria-hidden>.</span>
                <span aria-hidden>.</span>
                <span aria-hidden>.</span>
              </>
            )}
          </Thinking>
          {turn.effort != null && (
            <HarnessBadge title="Esforço registrado no snapshot">{turn.effort}</HarnessBadge>
          )}
        </Row>
        <Button type="button" $variant="ghost" onClick={onCancel} disabled={cancelling}>
          <Square size={12} aria-hidden /> Interromper
        </Button>
      </Row>
      {lines.length > 0 && (
        <Activity summary={`Atividade (${lines.length})`}>
          <pre>{lines.map((l) => l.chunk).join('')}</pre>
        </Activity>
      )}
    </ChatBubbleSurface>
  );
}
