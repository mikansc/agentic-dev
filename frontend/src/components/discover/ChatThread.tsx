import { Fragment, useEffect, useRef, type ReactNode } from 'react';
import type { IdeaMessage } from '../../types/api';
import { Stack } from '../ui';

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
    <Stack role="log" aria-label="Conversa com o agente" aria-live="polite" $gap={3} style={{ minHeight: 200 }}>
      {sorted.map((m) => (
        <Fragment key={m.id}>{renderMessage(m)}</Fragment>
      ))}
      {children}
      <div ref={end} />
    </Stack>
  );
}
