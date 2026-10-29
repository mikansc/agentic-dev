import { Send } from 'lucide-react';
import { useState, type FormEvent, type KeyboardEvent, type ReactNode } from 'react';
import styled from 'styled-components';
import { Button, TextArea } from '../../styles/ui';

const Form = styled.form`
  display: flex;
  flex-direction: column;
  gap: 6px;
`;

const Blocked = styled.div`
  font-size: 12px;
  color: ${({ theme }) => theme.colors.textMuted};
`;

const Bar = styled.div`
  display: flex;
  gap: 8px;
  align-items: flex-end;
  textarea { flex: 1; font-family: ${({ theme }) => theme.font.body}; font-size: 14px; }
`;

interface Props {
  onSend: (text: string) => Promise<unknown>;
  /** Why sending is blocked (agent working, pending questions, runner offline, no agent); null = allowed. */
  blockedReason?: ReactNode;
  pending?: boolean;
}

/** Free-text reply to the agent: Enter sends, Shift+Enter breaks the line. */
export function ChatInput({ onSend, blockedReason = null, pending = false }: Props) {
  const [text, setText] = useState('');
  const blocked = blockedReason !== null && blockedReason !== undefined && blockedReason !== false;
  const canSend = !blocked && !pending && text.trim().length > 0;

  const send = () => {
    if (!canSend) return;
    onSend(text.trim()).then(
      () => setText(''),
      () => undefined, // the page shows the error; the text stays for another try
    );
  };
  const submit = (e: FormEvent) => {
    e.preventDefault();
    send();
  };
  const onKeyDown = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      send();
    }
  };

  return (
    <Form onSubmit={submit}>
      <Bar>
        <TextArea
          rows={3}
          aria-label="Mensagem para o agente"
          placeholder={blocked ? undefined : 'Responda ao agente… (Enter envia, Shift+Enter quebra a linha)'}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
          disabled={blocked}
          aria-describedby={blocked ? 'chat-input-blocked' : undefined}
        />
        <Button type="submit" $variant="primary" disabled={!canSend}>
          <Send size={14} aria-hidden /> Enviar
        </Button>
      </Bar>
      {blocked && (
        <Blocked id="chat-input-blocked" role="status" data-testid="chat-input-blocked">
          {blockedReason}
        </Blocked>
      )}
    </Form>
  );
}
