import { screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { makeEpic } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { Epic, TechDecision, TechDecisionVersion } from '../../types/api';
import { DecisionList } from './DecisionList';

const version: TechDecisionVersion = {
  version: 1,
  round_id: 'r1',
  title: 'OAuth do GitHub',
  description: 'Login via OAuth.',
  requirement_refs: ['RF-01'],
  repositories: [],
  cross_cutting: false,
  tradeoffs: '',
  impacts: '',
  adr: null,
  created_at: '2026-11-01T10:00:00Z',
};

function decision(key: string, pending = false): TechDecision {
  return {
    key,
    position: 0,
    review_state: 'approved',
    review_comment: null,
    changed_in_round_seq: null,
    current: { ...version, title: `Título ${key}` },
    previous: null,
    versions_count: 1,
    pending,
  };
}

function renderList(overrides: Partial<Epic>, onCreateCard = vi.fn()) {
  renderWithProviders(
    <DecisionList epic={makeEpic({ decisions: [decision('D1'), decision('D2', true)], ...overrides })} onCreateCard={onCreateCard} />,
  );
  return onCreateCard;
}

describe('DecisionList Criar card eligibility (AD-511)', () => {
  it('offers the shortcut on confirmed decisions of an active epic, and not on a pending one', async () => {
    const onCreateCard = renderList({ status: 'planning', archived_at: null });
    expect(screen.getAllByRole('button', { name: 'Criar card' })).toHaveLength(1);
    await setupUser().click(screen.getByRole('button', { name: 'Criar card' }));
    expect(onCreateCard).toHaveBeenCalledTimes(1);
    expect(onCreateCard).toHaveBeenCalledWith(expect.objectContaining({ key: 'D1' }));
  });

  it.each([
    ['completed', { status: 'completed' as const }],
    ['archived', { archived_at: '2026-11-02T10:00:00Z', archived_by: 'admin' }],
  ])('offers no shortcut on a %s epic', (_name, overrides) => {
    renderList(overrides);
    expect(screen.getByRole('list', { name: 'Decisões técnicas' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Criar card' })).not.toBeInTheDocument();
  });

  it('offers no shortcut without onCreateCard', () => {
    renderWithProviders(<DecisionList epic={makeEpic({ decisions: [decision('D1')] })} />);
    expect(screen.queryByRole('button', { name: 'Criar card' })).not.toBeInTheDocument();
  });
});
