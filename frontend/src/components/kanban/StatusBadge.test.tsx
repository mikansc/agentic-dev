import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { renderWithProviders } from '../../test/utils';
import { queuedLabel, StatusBadge, WAITING_CLONE_HINT } from './StatusBadge';

describe('StatusBadge for queued cards (D13)', () => {
  it('says "Aguardando seu runner" on the current user\'s card', () => {
    renderWithProviders(<StatusBadge status="queued" requestedBy={{ id: 'u1', name: 'Ana' }} currentUserId="u1" />);
    expect(screen.getByText('Aguardando seu runner')).toHaveAttribute('data-status', 'queued');
  });

  it('names the colleague whose runner the card waits for, without a link', () => {
    renderWithProviders(<StatusBadge status="queued" requestedBy={{ id: 'u2', name: 'Bruno' }} currentUserId="u1" />);
    const badge = screen.getByText('Aguardando runner de Bruno');
    expect(badge.closest('a')).toBeNull();
    expect(screen.queryByRole('link')).not.toBeInTheDocument();
  });

  it('falls back when the colleague has no name', () => {
    expect(queuedLabel({ id: 'u2', name: null }, 'u1')).toBe('Aguardando runner de outro usuário');
  });

  it('keeps the generic label while the requester or the current user is unknown', () => {
    expect(queuedLabel(null, 'u1')).toBe('Aguardando runner');
    expect(queuedLabel({ id: 'u1', name: 'Ana' }, undefined)).toBe('Aguardando runner');
  });

  it('says "Aguardando clone" for a card waiting for the project\'s clone, with no progress (RF-05)', () => {
    renderWithProviders(<StatusBadge status="waiting_clone" requestedBy={{ id: 'u1', name: 'Ana' }} currentUserId="u1" />);
    const badge = screen.getByText('Aguardando clone');
    expect(badge).toHaveAttribute('data-status', 'waiting_clone');
    expect(badge).toHaveAttribute('title', WAITING_CLONE_HINT);
  });

  it('leaves the other statuses as they were', () => {
    renderWithProviders(
      <StatusBadge status="waiting_slot" queuePosition={2} requestedBy={{ id: 'u1', name: 'Ana' }} currentUserId="u1" />,
    );
    expect(screen.getByText('Aguardando vaga (posição 2)')).toBeInTheDocument();
  });
});
