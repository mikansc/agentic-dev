import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeIdeaMessage } from '../../test/factories';
import { MessageBubble } from './MessageBubble';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

const error = makeIdeaMessage({ id: 'e1', seq: 2, author: 'system', kind: 'error', body: 'Runner desconectado' });
const retryTurnButton = () => screen.queryByRole('button', { name: /tentar novamente/i });
const restartButton = () => screen.queryByRole('button', { name: /recomeçar daqui/i });
const questions = makeIdeaMessage({
  id: 'q1',
  author: 'agent',
  kind: 'questions',
  body: 'Algumas dúvidas',
  payload: { questions: [], answered: false },
});

describe('MessageBubble', () => {
  it('offers "Tentar novamente" on the error of a retryable turn', async () => {
    const onRetryTurn = vi.fn();
    renderWithProviders(<MessageBubble message={error} canRetryTurn onRetryTurn={onRetryTurn} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    await user.click(retryTurnButton()!);
    expect(onRetryTurn).toHaveBeenCalledTimes(1);
  });

  it('offers "Tentar novamente" on the error of a failed close turn', async () => {
    const onRetryTurn = vi.fn();
    const closeError = makeIdeaMessage({
      id: 'e-close',
      seq: 4,
      author: 'system',
      kind: 'error',
      body: 'Resposta de fechamento inválida',
      turn_id: 'turn-close-1',
    });
    renderWithProviders(<MessageBubble message={closeError} canRetryTurn onRetryTurn={onRetryTurn} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Resposta de fechamento inválida');
    await user.click(retryTurnButton()!);
    expect(onRetryTurn).toHaveBeenCalledTimes(1);
  });

  it('shows the error without the button when the turn cannot be retried', () => {
    renderWithProviders(<MessageBubble message={error} onRetryTurn={vi.fn()} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    expect(retryTurnButton()).not.toBeInTheDocument();
  });

  it('disables "Tentar novamente" while the retry is being sent', () => {
    renderWithProviders(<MessageBubble message={error} canRetryTurn onRetryTurn={vi.fn()} retryingTurn />);
    expect(retryTurnButton()).toBeDisabled();
  });

  it('keeps "Reenviar" on a failed user message', async () => {
    const onRetry = vi.fn();
    renderWithProviders(
      <MessageBubble message={makeIdeaMessage({ state: 'failed' })} canRetry onRetry={onRetry} canRetryTurn />,
    );
    expect(retryTurnButton()).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /reenviar/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['text', makeIdeaMessage({ id: 'a1', author: 'agent', kind: 'text', body: 'Resposta' })],
    ['questions', questions],
  ])('offers "Recomeçar daqui" on an agent %s reply', async (_kind, message) => {
    const onRestart = vi.fn();
    renderWithProviders(<MessageBubble message={message} onRestart={onRestart} />);
    await user.click(restartButton()!);
    expect(onRestart).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['user text', makeIdeaMessage({ author: 'user', kind: 'text' })],
    ['user answers', makeIdeaMessage({ author: 'user', kind: 'answers' })],
    ['system error', error],
    ['system prd_status', makeIdeaMessage({ author: 'system', kind: 'prd_status', payload: { status: 'ready' } })],
  ])('never offers "Recomeçar daqui" on a %s message', (_kind, message) => {
    renderWithProviders(<MessageBubble message={message} onRestart={vi.fn()} />);
    expect(restartButton()).not.toBeInTheDocument();
  });

  it('hides "Recomeçar daqui" when the page does not allow a restart', () => {
    renderWithProviders(<MessageBubble message={makeIdeaMessage({ author: 'agent', kind: 'text' })} />);
    expect(restartButton()).not.toBeInTheDocument();
  });
});
