import { screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpic, makeMe, makeProject } from '../../test/factories';
import { renderWithProviders, withProject } from '../../test/utils';
import type { Epic } from '../../types/api';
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

describe('EpicHeader feature PR (feature 029, US5)', () => {
  it.each([
    [{ status: 'executing', feature_pr_state: 'open' }, 'PR em rascunho'],
    [{ status: 'executing', feature_pr_state: 'closed' }, 'PR fechado sem merge'],
    [{ status: 'completed', feature_pr_state: 'open' }, 'PR pronto para merge'],
    [{ status: 'completed', feature_pr_state: 'merged' }, 'PR mergeado'],
  ] as const)('labels the PR for %o', (state, label) => {
    render(makeEpic({ ...state, feature_pr_url: PR, feature_branch: 'epic/1a2b3c4d-auth' }));
    expect(screen.getByRole('link', { name: label })).toHaveAttribute('href', PR);
    expect(screen.getByRole('link', { name: /epic\/1a2b3c4d-auth/ })).toHaveAttribute(
      'href',
      'https://github.com/acme/demo/tree/epic/1a2b3c4d-auth',
    );
  });

  it('shows the executing state and the completion date', () => {
    const { unmount } = render(makeEpic({ status: 'executing', feature_pr_url: PR, feature_pr_state: 'open' }));
    expect(screen.getByText('Em execução')).toBeInTheDocument();
    unmount();
    render(
      makeEpic({ status: 'completed', feature_pr_url: PR, feature_pr_state: 'merged', completed_at: '2026-11-03T12:00:00Z' }),
    );
    expect(screen.getByText('Concluído')).toBeInTheDocument();
    expect(screen.getByText(/^Concluído em /)).toBeInTheDocument();
  });

  it('shows no PR link before the preparation', () => {
    render(makeEpic());
    expect(screen.queryByRole('link', { name: /PR/ })).not.toBeInTheDocument();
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
