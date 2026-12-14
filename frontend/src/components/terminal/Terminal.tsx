import { useEffect, useRef } from 'react';
import styled from 'styled-components';
import type { LogLine } from '../../hooks/logStore';
import { Text } from '../ui';

const Screen = styled.pre`
  margin: 0;
  min-height: 220px;
  max-height: 50vh;
  overflow: auto;
  padding: ${({ theme }) => theme.space(3)};
  background: ${({ theme }) => theme.colors.terminalBg};
  border: 1px solid ${({ theme }) => theme.colors.border};
  border-radius: ${({ theme }) => theme.radii.sm};
  font-family: ${({ theme }) => theme.font.mono};
  font-size: ${({ theme }) => theme.fontSize.sm};
  line-height: 1.55;
  white-space: pre-wrap;
  word-break: break-word;
`;

const Chunk = styled(Text)<{ $stream: LogLine['stream'] }>`
  font-size: inherit;
  color: ${({ $stream, theme }) =>
    $stream === 'stderr' ? theme.colors.danger : $stream === 'system' ? theme.colors.info : theme.colors.text};
`;

const Empty = styled(Text).attrs({ $tone: 'muted' })`
  font-size: inherit;
`;

/** Read-only terminal that sticks to the bottom while the user hasn't scrolled up. */
export function Terminal({ lines, emptyText = 'Sem logs ainda.' }: { lines: LogLine[]; emptyText?: string }) {
  const ref = useRef<HTMLPreElement>(null);
  const stick = useRef(true);

  useEffect(() => {
    const el = ref.current;
    if (el && stick.current) el.scrollTop = el.scrollHeight;
  }, [lines]);

  return (
    <Screen
      ref={ref}
      data-testid="terminal"
      onScroll={(e) => {
        const el = e.currentTarget;
        stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24;
      }}
    >
      {lines.length === 0 ? (
        <Empty>{emptyText}</Empty>
      ) : (
        lines.map((line, i) => (
          <Chunk key={i} $stream={line.stream}>
            {line.chunk}
          </Chunk>
        ))
      )}
    </Screen>
  );
}
