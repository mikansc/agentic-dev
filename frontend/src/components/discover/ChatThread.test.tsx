import { screen } from '@testing-library/react';
import { ThemeProvider } from 'styled-components';
import { describe, expect, it, vi } from 'vitest';
import { theme } from '../../styles/theme';
import { renderWithProviders } from '../../test/utils';
import { makeIdeaMessage } from '../../test/factories';
import type { IdeaMessage } from '../../types/api';
import { ChatThread } from './ChatThread';
import { MessageBubble } from './MessageBubble';

const messages = [
  makeIdeaMessage({ id: 'a1', seq: 2, author: 'agent', body: 'Quem vai usar?' }),
  makeIdeaMessage({ id: 'u1', seq: 1, body: 'Quero exportar PDF' }),
  makeIdeaMessage({ id: 'u2', seq: 3, body: 'Admins' }),
  makeIdeaMessage({ id: 'a2', seq: 4, author: 'agent', body: 'Entendido.' }),
];

function thread(list: IdeaMessage[], onRestart?: (id: string) => void) {
  return (
    <ChatThread
      messages={list}
      renderMessage={(m) => <MessageBubble message={m} onRestart={onRestart && (() => onRestart(m.id))} />}
    />
  );
}

describe('ChatThread', () => {
  it('renders the messages in seq order', () => {
    renderWithProviders(thread(messages));
    const texts = screen.getAllByTestId('message-text').map((el) => el.textContent);
    expect(texts).toEqual(['Quero exportar PDF', 'Quem vai usar?', 'Admins', 'Entendido.']);
  });

  it('offers "Recomeçar daqui" on each agent reply, including the last one', () => {
    const onRestart = vi.fn();
    renderWithProviders(thread(messages, onRestart));
    const buttons = screen.getAllByRole('button', { name: /recomeçar daqui/i });
    expect(buttons).toHaveLength(2);
    buttons[1]!.click();
    expect(onRestart).toHaveBeenCalledWith('a2');
  });

  it('shows only the active messages once the idea comes back restarted', () => {
    const { rerender } = renderWithProviders(thread(messages));
    rerender(<ThemeProvider theme={theme}>{thread(messages.filter((m) => m.seq < 4))}</ThemeProvider>);
    expect(screen.queryByText('Entendido.')).not.toBeInTheDocument();
    expect(screen.getAllByTestId('message-text')).toHaveLength(3);
  });
});
