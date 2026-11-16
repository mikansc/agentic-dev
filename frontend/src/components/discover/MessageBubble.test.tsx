import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { makeIdeaMessage, renderWithProviders } from '../../test/utils';
import { MessageBubble } from './MessageBubble';

const error = makeIdeaMessage({ id: 'e1', seq: 2, author: 'system', kind: 'error', body: 'Runner desconectado' });
const retryTurnButton = () => screen.queryByRole('button', { name: /tentar novamente/i });

describe('MessageBubble', () => {
  it('offers "Tentar novamente" on the error of a retryable turn', async () => {
    const onRetryTurn = vi.fn();
    renderWithProviders(<MessageBubble message={error} canRetryTurn onRetryTurn={onRetryTurn} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Runner desconectado');
    await userEvent.click(retryTurnButton()!);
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
    await userEvent.click(screen.getByRole('button', { name: /reenviar/i }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
