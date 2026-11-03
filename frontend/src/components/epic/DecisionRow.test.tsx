import { screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import type { TechDecision, TechDecisionVersion } from '../../types/api';
import { DecisionRow } from './DecisionRow';

afterEach(() => vi.restoreAllMocks());

function version(overrides: Partial<TechDecisionVersion> = {}): TechDecisionVersion {
  return {
    version: 1,
    round_id: 'r1',
    title: 'Chat técnico sobre o Discover',
    description: 'Uma ideia technical por épico.',
    requirement_refs: ['RF-01', 'US-02'],
    cross_cutting: false,
    tradeoffs: 'Acoplamento ao Discover',
    impacts: 'discover.py',
    adr: null,
    created_at: '2026-11-01T10:00:00Z',
    ...overrides,
  };
}

function decision(overrides: Partial<TechDecision> = {}): TechDecision {
  return {
    key: 'D1',
    position: 0,
    review_state: 'approved',
    review_comment: null,
    changed_in_round_seq: null,
    current: version(),
    previous: null,
    versions_count: 1,
    ...overrides,
  };
}

describe('DecisionRow (feature 029)', () => {
  it('shows key, title, requirements and details, anchored at #D<n>', async () => {
    renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={decision()} />);
    const row = screen.getByRole('listitem', { name: 'Decisão D1' });
    expect(row).toHaveAttribute('id', 'D1');
    expect(screen.getByText('Chat técnico sobre o Discover')).toBeInTheDocument();
    expect(screen.getByText('RF-01')).toBeInTheDocument();
    expect(screen.getByText('US-02')).toBeInTheDocument();
    expect(screen.queryByText('Ver ADR')).not.toBeInTheDocument();
    expect(screen.queryByText(/Histórico/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByText('Trade-offs e impactos'));
    expect(screen.getByText('Acoplamento ao Discover')).toBeVisible();
  });

  it('marks cross-cutting decisions and shows the ADR', () => {
    renderWithProviders(
      <DecisionRow
        projectId="p1"
        epicId="e1"
        decision={decision({ current: version({ requirement_refs: [], cross_cutting: true, adr: '# ADR: logs' }) })}
      />,
    );
    expect(screen.getByText('Transversal')).toBeInTheDocument();
    expect(screen.getByText('Ver ADR')).toBeInTheDocument();
  });

  it('loads the history when opened', async () => {
    const versions = vi
      .spyOn(api, 'getDecisionVersions')
      .mockResolvedValue([version(), version({ version: 2, title: 'Chat técnico revisado' })]);
    renderWithProviders(
      <DecisionRow
        projectId="p1"
        epicId="e1"
        decision={decision({ current: version({ version: 2, title: 'Chat técnico revisado' }), versions_count: 2 })}
      />,
    );
    expect(versions).not.toHaveBeenCalled();
    await userEvent.click(screen.getByText('Histórico (2 versões)'));
    const list = await screen.findByRole('list', { name: 'Versões de D1' });
    expect(versions).toHaveBeenCalledWith('p1', 'e1', 'D1');
    expect([...list.querySelectorAll('li > strong')].map((s) => s.textContent)).toEqual([
      'v2 · Chat técnico revisado',
      'v1 · Chat técnico sobre o Discover',
    ]);
  });
});
