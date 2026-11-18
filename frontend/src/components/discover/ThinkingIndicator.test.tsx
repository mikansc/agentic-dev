import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeIdeaTurn, renderWithProviders } from '../../test/utils';
import { ThinkingIndicator } from './ThinkingIndicator';

const render = (turn = makeIdeaTurn()) =>
  renderWithProviders(<ThinkingIndicator ideaId="i1" turn={turn} onCancel={vi.fn()} />);

describe('ThinkingIndicator', () => {
  it('shows the agent thinking while the turn runs', () => {
    render();
    expect(screen.getByRole('status')).toHaveTextContent('Pensando');
  });

  it('shows the wait for the clone and still offers to stop (epic 3a00a718, RF-05)', () => {
    render(makeIdeaTurn({ status: 'waiting_clone' }));
    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('Aguardando o clone do projeto');
    expect(status).not.toHaveTextContent('Pensando');
    expect(screen.getByRole('button', { name: /Interromper/ })).toBeEnabled();
  });
});
