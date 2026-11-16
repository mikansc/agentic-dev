import { QueryClient } from '@tanstack/react-query';
import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { makeCard, makeMe, renderWithProviders } from '../../test/utils';
import { CardContent } from './Card';

function client(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
}

describe('CardContent', () => {
  it('shows the epic icon with its title as tooltip', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: 'e1', epic_title: 'Auth' })} />, client());
    const icon = screen.getByLabelText('Épico: Auth');
    expect(icon).toHaveAttribute('title', 'Épico: Auth');
  });

  it('falls back to a generic label without the epic title', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: 'e1', epic_title: null })} />, client());
    expect(screen.getByLabelText('Épico')).toBeInTheDocument();
  });

  it('shows no epic icon on standalone cards', () => {
    renderWithProviders(<CardContent card={makeCard({ epic_id: null })} />, client());
    expect(screen.queryByLabelText(/^Épico/)).not.toBeInTheDocument();
  });

  it('shows the readable key of the card above its title (feature 026)', () => {
    renderWithProviders(<CardContent card={makeCard({ key: 'SPEC-7', epic_id: null })} />, client());
    expect(screen.getByText('SPEC-7')).toBeInTheDocument();
  });

  it('shows the project-wide queue position of a card waiting for a slot, with an explanation (feature 028)', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', epic_id: null })} queuePosition={1} />, client());
    const badge = screen.getByText('Aguardando vaga (posição 1)');
    expect(badge).toHaveAttribute('data-status', 'waiting_slot');
    expect(badge).toHaveAttribute(
      'title',
      'Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.',
    );
  });

  it('shows "Aguardando vaga" without a position while the queue is unknown', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', epic_id: null })} />, client());
    expect(screen.getByText('Aguardando vaga')).toBeInTheDocument();
  });

  it('keeps "Aguardando runner" without a position for queued cards', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'queued', epic_id: null })} queuePosition={2} />, client());
    const badge = screen.getByText('Aguardando runner');
    expect(badge).not.toHaveAttribute('title');
  });

  it('tells the signed-in user\'s queued card from a colleague\'s (D13)', () => {
    const queryClient = client();
    queryClient.setQueryData(queryKeys.me, makeMe({ id: 'me' }));
    renderWithProviders(
      <>
        <CardContent card={makeCard({ id: 'a', status: 'queued', requested_by: { id: 'me', name: 'Eu' } })} />
        <CardContent card={makeCard({ id: 'b', status: 'queued', requested_by: { id: 'u2', name: 'Bruno' } })} />
      </>,
      queryClient,
    );
    expect(screen.getByText('Aguardando seu runner')).toBeInTheDocument();
    expect(screen.getByText('Aguardando runner de Bruno')).toBeInTheDocument();
  });

  it('shows the card pull request and whether it was merged', () => {
    const open = renderWithProviders(
      <CardContent card={makeCard({ pr_url: 'https://github.com/acme/demo/pull/7' })} />,
      client(),
    );
    expect(screen.getByText('PR aberto').closest('[title]')).toHaveAttribute('title', 'https://github.com/acme/demo/pull/7');
    open.unmount();
    renderWithProviders(
      <CardContent card={makeCard({ pr_url: 'https://github.com/acme/demo/pull/7', pr_merged_at: '2026-11-02T10:00:00Z' })} />,
      client(),
    );
    expect(screen.getByText('PR mergeado')).toBeInTheDocument();
  });

  it('shows the merge conflict with the feature branch while the agent resolves it (US5)', () => {
    renderWithProviders(
      <CardContent card={makeCard({ epic_id: 'e1', pr_url: 'https://x/pull/3', merge_conflict_at: '2026-11-03T10:00:00Z' })} />,
      client(),
    );
    expect(screen.getByRole('status')).toHaveTextContent('Conflito com a feature branch: o agente está resolvendo');
    expect(screen.getByText('PR aberto')).toBeInTheDocument();
  });

  it('shows the merged PR without a conflict warning (US5)', () => {
    renderWithProviders(
      <CardContent card={makeCard({ epic_id: 'e1', pr_url: 'https://x/pull/3', pr_merged_at: '2026-11-03T11:00:00Z' })} />,
      client(),
    );
    expect(screen.getByText('PR mergeado')).toBeInTheDocument();
    expect(screen.queryByText(/Conflito com a feature branch/)).not.toBeInTheDocument();
  });
});
