import { screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeBoard, makeEpic, makeEpicRepository } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import type { Epic, TechDecision } from '../../types/api';
import { ApproveDialog, NO_AFFECTED_TEXT } from './ApproveDialog';

beforeEach(() => {
  vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
});
afterEach(() => vi.restoreAllMocks());

function decision(key: string, title: string, repositories: TechDecision['current']['repositories']): TechDecision {
  return {
    key,
    position: 0,
    review_state: 'approved',
    review_comment: null,
    changed_in_round_seq: null,
    current: {
      version: 1,
      round_id: 'r1',
      title,
      description: '',
      requirement_refs: [],
      repositories,
      cross_cutting: false,
      tradeoffs: '',
      impacts: '',
      adr: null,
      created_at: '2026-11-01T10:00:00Z',
    },
    previous: null,
    versions_count: 1,
  };
}

const render = (epic: Epic) =>
  renderWithProviders(<ApproveDialog epic={epic} pending={false} error={null} onConfirm={vi.fn()} onClose={vi.fn()} />);

describe('ApproveDialog per repository (epic 1e9a218d, D10, D11, D20)', () => {
  it('lists the repositories to prepare and the project-level decisions', async () => {
    render(
      makeEpic({
        technical_revision: 2,
        feature_branch: 'epic/1a2b-auth',
        repositories: [
          makeEpicRepository({ label: 'api', action: 'update_adrs', adr_dir: 'docs/decisions', has_branch: true }),
          makeEpicRepository({ repository_id: 'r2', label: 'web', default_branch: 'develop' }),
        ],
        decisions: [
          decision('D1', 'Sessões no Redis', [{ id: 'r1', label: 'api', unlinked: false }]),
          decision('D2', 'Glossário do domínio', []),
        ],
      }),
    );
    const repositories = screen.getByRole('region', { name: 'Repositórios a preparar' });
    const items = within(repositories).getAllByRole('listitem').map((li) => li.textContent);
    expect(items).toEqual([
      'api atualiza as ADRs da branch existente (docs/decisions)',
      'web branch nova a partir de develop, ADRs em docs/adr e PR em rascunho',
    ]);
    expect(within(repositories).getByText('epic/1a2b-auth')).toBeInTheDocument();
    const project = screen.getByRole('region', { name: 'Decisões do projeto' });
    expect(within(project).getAllByRole('listitem').map((li) => li.textContent)).toEqual(['D2 Glossário do domínio']);
    await waitFor(() => expect(screen.getByRole('button', { name: /Aprovar épico/ })).toBeEnabled());
  });

  it('blocks the approval when no decision cites a repository', async () => {
    render(makeEpic({ technical_revision: 1, decisions: [decision('D1', 'Glossário', [])] }));
    expect(screen.getByRole('status')).toHaveTextContent(NO_AFFECTED_TEXT);
    expect(screen.queryByRole('region', { name: 'Repositórios a preparar' })).not.toBeInTheDocument();
    // Disabled for the missing repositories, not for a board still loading.
    await waitFor(() => expect(screen.getByLabelText('Quadro dos cards')).toHaveValue('b1'));
    expect(screen.getByRole('button', { name: /Aprovar épico/ })).toBeDisabled();
  });
});
