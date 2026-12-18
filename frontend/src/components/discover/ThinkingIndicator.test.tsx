import { screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { discoverLogStore } from '../../hooks/useDiscoverLog';
import { renderWithProviders } from '../../test/utils';
import { makeIdeaTurn } from '../../test/factories';
import { ThinkingIndicator } from './ThinkingIndicator';

const render = (turn = makeIdeaTurn()) =>
  renderWithProviders(<ThinkingIndicator ideaId="i1" turn={turn} onCancel={vi.fn()} />);

beforeEach(() => discoverLogStore.clear('i1'));

describe('ThinkingIndicator', () => {
  it('shows the agent thinking while the turn runs', () => {
    render();
    expect(screen.getByRole('status')).toHaveTextContent('Pensando');
  });

  it('shows the effort recorded in the turn snapshot (D13)', () => {
    render(makeIdeaTurn({ effort: 'max' }));
    expect(screen.getByText('max')).toBeInTheDocument();
    expect(screen.getByTitle('Esforço registrado no snapshot')).toBeInTheDocument();
  });

  it('shows nothing about effort when the snapshot has none', () => {
    render();
    expect(screen.queryByTitle('Esforço registrado no snapshot')).not.toBeInTheDocument();
    expect(screen.queryByText('max')).not.toBeInTheDocument();
  });

  it('shows the wait for the clone and still offers to stop (epic 3a00a718, RF-05)', () => {
    render(makeIdeaTurn({ status: 'waiting_clone' }));
    const status = screen.getByRole('status');
    expect(status).toHaveTextContent('Aguardando o clone do projeto');
    expect(status).not.toHaveTextContent('Pensando');
    expect(screen.getByRole('button', { name: /Interromper/ })).toBeEnabled();
  });

  it('keeps the live activity in a native disclosure (D17)', () => {
    const turn = makeIdeaTurn();
    discoverLogStore.append('i1', { turn_id: turn.id, chunk: 'linha 1' });
    const { container } = render(turn);

    const summary = screen.getByText('Atividade (1)');
    expect(summary.tagName).toBe('SUMMARY');
    expect(summary.closest('details')).not.toBeNull();
    expect(container.querySelector('details')).not.toHaveAttribute('open');
    expect(screen.getByText('linha 1')).toBeInTheDocument();
  });
});
