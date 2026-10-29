import { Fragment, useEffect, useRef, type ReactNode } from 'react';
import styled from 'styled-components';
import type { IdeaMessage } from '../../types/api';

const Thread = styled.div`
  display: flex;
  flex-direction: column;
  gap: ${({ theme }) => theme.space(3)};
  min-height: 200px;
`;

interface Props {
  messages: IdeaMessage[];
  renderMessage: (message: IdeaMessage) => ReactNode;
  /** Rendered after the last message (the thinking bubble). */
  children?: ReactNode;
}

/** The conversation in `seq` order, scrolled to the end whenever a message arrives or the agent starts. */
export function ChatThread({ messages, renderMessage, children }: Props) {
  const end = useRef<HTMLDivElement>(null);
  const sorted = [...messages].sort((a, b) => a.seq - b.seq);
  const last = sorted.at(-1)?.id;
  const tail = Boolean(children);

  useEffect(() => {
    const reduce = window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
    end.current?.scrollIntoView?.({ block: 'end', behavior: reduce ? 'auto' : 'smooth' });
  }, [last, tail]);

  return (
    <Thread role="log" aria-label="Conversa com o agente" aria-live="polite">
      {sorted.map((m) => (
        <Fragment key={m.id}>{renderMessage(m)}</Fragment>
      ))}
      {children}
      <div ref={end} />
    </Thread>
  );
}
