import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { TechDecision, TechDecisionVersion, TechRound } from '../../types/api';
import { DecisionRow } from './DecisionRow';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

afterEach(() => vi.restoreAllMocks());

function version(overrides: Partial<TechDecisionVersion> = {}): TechDecisionVersion {
  return {
    version: 1,
    round_id: 'r1',
    title: 'Chat técnico sobre o Discover',
    description: 'Uma ideia technical por épico.',
    requirement_refs: ['RF-01', 'US-02'],
    repositories: [{ id: 'repo-1', label: 'Backend', unlinked: false }],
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
    pending: false,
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
    const repoGroup = screen.getByRole('group', { name: 'Repositórios' });
    expect(repoGroup).toHaveTextContent('Backend');
    expect(repoGroup).toHaveStyle({ display: 'inline-flex' });
    expect(screen.queryByText('Ver ADR')).not.toBeInTheDocument();
    expect(screen.queryByText(/Histórico/)).not.toBeInTheDocument();
    await user.click(screen.getByText('Trade-offs e impactos'));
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

  it('shows "Projeto" for project-level decisions and "(desvinculado)" for unlinked repositories', async () => {
    const v1 = version({
      version: 1,
      repositories: [
        { id: 'repo-1', label: 'Backend', unlinked: false },
        { id: 'repo-2', label: 'acme/old', unlinked: true },
      ],
    });
    const v2 = version({ version: 2, title: 'Decisão conceitual', repositories: [] });
    vi.spyOn(api, 'getDecisionVersions').mockResolvedValue([v1, v2]);

    renderWithProviders(
      <DecisionRow projectId="p1" epicId="e1" decision={decision({ current: v2, versions_count: 2 })} />,
    );
    expect(screen.getByRole('group', { name: 'Repositórios' })).toHaveTextContent('Projeto');

    await user.click(screen.getByText('Histórico (2 versões)'));
    const list = await screen.findByRole('list', { name: 'Versões de D1' });
    expect(list).toHaveTextContent('Backend');
    expect(list).toHaveTextContent('acme/old (desvinculado)');
    const historyRepoGroups = list.querySelectorAll('[role="group"][aria-label="Repositórios"]');
    expect(historyRepoGroups).toHaveLength(2);
    expect(historyRepoGroups[0]).toHaveStyle({ display: 'inline-flex' });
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
    await user.click(screen.getByText('Histórico (2 versões)'));
    const list = await screen.findByRole('list', { name: 'Versões de D1' });
    expect(versions).toHaveBeenCalledWith('p1', 'e1', 'D1');
    expect([...list.querySelectorAll('li > strong')].map((s) => s.textContent)).toEqual([
      'v2 · Chat técnico revisado',
      'v1 · Chat técnico sobre o Discover',
    ]);
  });
});

const lastRound: TechRound = {
  id: 'r2',
  kind: 'review',
  seq: 2,
  scope: [{ key: 'D2', comment: null }],
  changed_outside_scope: ['D1'],
  started_at: '2026-11-02T10:00:00Z',
  closed_at: '2026-11-02T11:00:00Z',
  objective: null,
  cancelled_at: null,
};

describe('DecisionRow approval choice (feature 029, US3)', () => {
  it('chooses Aprovado or Revisar, with a comment when reviewing', async () => {
    const onChange = vi.fn();
    const { unmount } = renderWithProviders(
      <DecisionRow projectId="p1" epicId="e1" decision={decision()} choice={{ state: 'approved', comment: '' }} onChange={onChange} />,
    );
    expect(screen.getByRole('radio', { name: 'Aprovado' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.queryByLabelText('O que te incomoda? (opcional)')).not.toBeInTheDocument();
    await user.click(screen.getByRole('radio', { name: 'Revisar' }));
    expect(onChange).toHaveBeenLastCalledWith({ state: 'review' });

    unmount();
    renderWithProviders(
      <DecisionRow projectId="p1" epicId="e1" decision={decision()} choice={{ state: 'review', comment: '' }} onChange={onChange} />,
    );
    expect(screen.getByRole('radio', { name: 'Revisar' })).toHaveAttribute('aria-checked', 'true');
    await user.type(screen.getByLabelText('O que te incomoda? (opcional)'), 'x');
    expect(onChange).toHaveBeenLastCalledWith({ comment: 'x' });
  });

  it('is read-only without onChange', () => {
    renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={decision()} />);
    expect(screen.queryByRole('radio')).not.toBeInTheDocument();
  });

  it('flags a decision changed outside the round and shows the diff', async () => {
    const changed = decision({
      changed_in_round_seq: 2,
      previous: version({ description: 'Uma ideia technical por épico.' }),
      current: version({ version: 2, round_id: 'r2', description: 'Uma conversa técnica por épico.' }),
      versions_count: 2,
    });
    renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={changed} lastRound={lastRound} />);
    expect(screen.getByText('alterada nesta rodada')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Ver diferenças' }));
    const diff = screen.getByLabelText('Diferenças entre v1 e v2');
    expect(diff.querySelector('[data-diff="del"]')?.textContent).toContain('Uma ideia technical por épico.');
    expect(diff.querySelector('[data-diff="add"]')?.textContent).toContain('Uma conversa técnica por épico.');
  });

  it('marks a decision revised in scope without the outside badge', () => {
    const revised = decision({
      key: 'D2',
      previous: version(),
      current: version({ version: 2, round_id: 'r2' }),
      versions_count: 2,
    });
    renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={revised} lastRound={lastRound} />);
    expect(screen.queryByText('alterada nesta rodada')).not.toBeInTheDocument();
    expect(screen.getByText('revisada nesta rodada')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ver diferenças' })).toBeInTheDocument();
  });

  it('shows no badge for a decision older than the last round', () => {
    renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={decision()} lastRound={lastRound} />);
    expect(screen.queryByText(/nesta rodada/)).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Ver diferenças' })).not.toBeInTheDocument();
  });
  describe('complement round badges (AD-507)', () => {
    const complementRound: TechRound = { ...lastRound, kind: 'complement', scope: [], changed_outside_scope: ['D1'] };

    it('tells approved, new and altered decisions apart', async () => {
      const altered = decision({
        key: 'D1',
        changed_in_round_seq: 2,
        previous: version({ description: 'Antes.' }),
        current: version({ version: 2, round_id: 'r2', description: 'Depois.' }),
        versions_count: 2,
      });
      const added = decision({ key: 'D4', pending: true, current: version({ round_id: 'r2' }) });
      const kept = decision({ key: 'D2' });
      renderWithProviders(
        <>
          <DecisionRow projectId="p1" epicId="e1" decision={altered} lastRound={complementRound} approved />
          <DecisionRow projectId="p1" epicId="e1" decision={added} lastRound={complementRound} approved />
          <DecisionRow projectId="p1" epicId="e1" decision={kept} lastRound={complementRound} approved />
        </>,
      );
      const row = (key: string) => within(screen.getByLabelText(`Decisão ${key}`));
      expect(row('D1').getByText('alterada fora do escopo')).toBeInTheDocument();
      expect(row('D1').queryByText('aprovada')).not.toBeInTheDocument();
      expect(row('D1').getByRole('button', { name: 'Ver diferenças' })).toBeInTheDocument();
      expect(row('D4').getByText('nova, aguardando confirmação')).toBeInTheDocument();
      expect(row('D4').queryByText('aprovada')).not.toBeInTheDocument();
      expect(row('D2').getByText('aprovada')).toBeInTheDocument();
      expect(row('D2').queryByText('nova, aguardando confirmação')).not.toBeInTheDocument();
      await user.click(row('D1').getByRole('button', { name: 'Ver diferenças' }));
      expect(screen.getByLabelText('Diferenças entre v1 e v2')).toBeInTheDocument();
    });

    it('shows no approved badge while the epic holds no approval', () => {
      renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={decision()} />);
      expect(screen.queryByText('aprovada')).not.toBeInTheDocument();
    });
  });

  describe('Criar card shortcut (AD-511)', () => {
    it('calls onCreateCard with the decision', async () => {
      const onCreateCard = vi.fn();
      const d = decision();
      renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={d} onCreateCard={onCreateCard} />);
      await user.click(screen.getByRole('button', { name: 'Criar card' }));
      expect(onCreateCard).toHaveBeenCalledWith(d);
    });

    it('has no shortcut without onCreateCard', () => {
      renderWithProviders(<DecisionRow projectId="p1" epicId="e1" decision={decision()} />);
      expect(screen.queryByRole('button', { name: 'Criar card' })).not.toBeInTheDocument();
    });
  });
});
