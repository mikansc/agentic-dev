import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpic, makeEpicRepository, makeMe, makeProject } from '../../test/factories';
import { renderWithProviders, withProject } from '../../test/utils';
import type { Epic, FeaturePr, FeaturePrState } from '../../types/api';
import { EpicHeader } from './EpicHeader';

beforeEach(() => {
  vi.spyOn(api, 'getEpicUsage').mockReturnValue(new Promise(() => {}));
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
});
afterEach(() => vi.restoreAllMocks());

const PR = 'https://github.com/acme/demo/pull/7';

function render(epic: Epic) {
  return renderWithProviders(withProject(<EpicHeader epic={epic} />, makeProject()), {
    route: '/projects/p1/epics/e1',
  });
}

const prOf = (state: FeaturePrState, overrides: Partial<FeaturePr> = {}): FeaturePr => ({
  repository_id: 'r1',
  label: 'api',
  repo_url: 'https://github.com/acme/api',
  url: PR,
  state,
  ...overrides,
});

describe('EpicHeader feature PR (feature 029, US5)', () => {
  it.each([
    ['executing', 'open', 'PR em rascunho'],
    ['executing', 'closed', 'PR fechado sem merge'],
    ['completed', 'open', 'PR pronto para merge'],
    ['completed', 'merged', 'PR mergeado'],
  ] as const)('labels the PR of a %s epic with a %s PR', (status, state, label) => {
    render(
      makeEpic({
        status,
        feature_prs: [prOf(state)],
        feature_branch: 'epic/1a2b3c4d-auth',
        repositories: [makeEpicRepository({ status: 'done', has_branch: true, feature_pr_url: PR, feature_pr_state: state })],
      }),
    );
    expect(screen.getByRole('link', { name: label })).toHaveAttribute('href', PR);
    expect(screen.getByRole('link', { name: /epic\/1a2b3c4d-auth/ })).toHaveAttribute(
      'href',
      'https://github.com/acme/api/tree/epic/1a2b3c4d-auth',
    );
  });

  it('shows the executing state and the completion date', () => {
    const { unmount } = render(makeEpic({ status: 'executing', feature_prs: [prOf('open')] }));
    expect(screen.getByText('Em execução')).toBeInTheDocument();
    unmount();
    render(makeEpic({ status: 'completed', feature_prs: [prOf('merged')], completed_at: '2026-11-03T12:00:00Z' }));
    expect(screen.getByText('Concluído')).toBeInTheDocument();
    expect(screen.getByText(/^Concluído em /)).toBeInTheDocument();
  });

  it('shows no PR link before the preparation', () => {
    render(makeEpic());
    expect(screen.queryByRole('link', { name: /PR/ })).not.toBeInTheDocument();
  });
});

describe('EpicHeader per repository (epic 1e9a218d, D13)', () => {
  it('links the branch and the PR of each prepared repository, named', () => {
    const WEB_PR = 'https://github.com/acme/web/pull/3';
    render(
      makeEpic({
        status: 'executing',
        feature_branch: 'epic/1a2b3c4d-auth',
        repositories: [
          makeEpicRepository({ status: 'done', has_branch: true }),
          makeEpicRepository({
            repository_id: 'r2',
            label: 'web',
            repo_url: 'https://github.com/acme/web',
            status: 'done',
            has_branch: true,
          }),
          makeEpicRepository({ repository_id: 'r3', label: 'docs', status: 'failed' }),
        ],
        feature_prs: [prOf('open'), prOf('open', { repository_id: 'r2', label: 'web', url: WEB_PR })],
      }),
    );
    expect(screen.getByRole('link', { name: 'api: epic/1a2b3c4d-auth' })).toHaveAttribute(
      'href',
      'https://github.com/acme/api/tree/epic/1a2b3c4d-auth',
    );
    expect(screen.getByRole('link', { name: 'web: epic/1a2b3c4d-auth' })).toHaveAttribute(
      'href',
      'https://github.com/acme/web/tree/epic/1a2b3c4d-auth',
    );
    expect(screen.queryByRole('link', { name: /docs/ })).not.toBeInTheDocument();
    expect(screen.getByRole('link', { name: 'web: PR em rascunho' })).toHaveAttribute('href', WEB_PR);
    expect(screen.getByRole('link', { name: 'api: PR em rascunho' })).toHaveAttribute('href', PR);
  });

  it('keeps the branch of a repository that left the affected set while planning', () => {
    // The preview lists only web (a new branch); api, with the branch and the PR, left the set.
    render(
      makeEpic({
        status: 'planning',
        feature_branch: 'epic/1a2b3c4d-auth',
        repositories: [
          makeEpicRepository({ repository_id: 'r2', label: 'web', repo_url: 'https://github.com/acme/web', status: null }),
        ],
        feature_prs: [prOf('open')],
      }),
    );
    const [link] = screen.getAllByRole('link', { name: /epic\/1a2b3c4d-auth/ });
    expect(screen.getAllByRole('link', { name: /epic\/1a2b3c4d-auth/ })).toHaveLength(1);
    // Not the project's primary repository (acme/demo), where the branch may not exist.
    expect(link).toHaveAttribute('href', 'https://github.com/acme/api/tree/epic/1a2b3c4d-auth');
  });
});

describe('EpicHeader with the product in review (recomeçar conversas, D6)', () => {
  it('flags the epic and explains the block', () => {
    render(makeEpic({ product_in_review: true }));
    expect(screen.getByTestId('product-review-badge')).toHaveTextContent('Produto em revisão');
    expect(screen.getByTestId('product-review-badge')).toHaveAttribute('title', expect.stringMatching(/bloqueados/));
  });

  it('shows no flag otherwise', () => {
    render(makeEpic());
    expect(screen.queryByTestId('product-review-badge')).not.toBeInTheDocument();
  });
});
