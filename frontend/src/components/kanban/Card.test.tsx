import { QueryClient } from '@tanstack/react-query';
import { screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { queryKeys } from '../../hooks/useWebSocket';
import { makeCard, makeDelivery, renderWithProviders } from '../../test/utils';
import { CardContent } from './Card';

function client(): QueryClient {
  return new QueryClient({ defaultOptions: { queries: { retry: false, enabled: false } } });
}

describe('CardContent', () => {
  it('shows the delivery icon with its title as tooltip', () => {
    const qc = client();
    qc.setQueryData(queryKeys.deliveries('p1'), [makeDelivery({ id: 'd1', title: 'Auth' })]);
    renderWithProviders(<CardContent card={makeCard({ delivery_id: 'd1' })} />, qc);
    const icon = screen.getByLabelText('Entrega: Auth');
    expect(icon).toHaveAttribute('title', 'Entrega: Auth');
  });

  it('falls back to a generic label while deliveries are not loaded', () => {
    renderWithProviders(<CardContent card={makeCard({ delivery_id: 'd1' })} />, client());
    expect(screen.getByLabelText('Entrega')).toBeInTheDocument();
  });

  it('shows no delivery icon on standalone cards', () => {
    renderWithProviders(<CardContent card={makeCard({ delivery_id: null })} />, client());
    expect(screen.queryByLabelText(/^Entrega/)).not.toBeInTheDocument();
  });

  it('shows the readable key of the card above its title (feature 026)', () => {
    renderWithProviders(<CardContent card={makeCard({ key: 'SPEC-7', delivery_id: null })} />, client());
    expect(screen.getByText('SPEC-7')).toBeInTheDocument();
  });

  it('shows the project-wide queue position of a card waiting for a slot, with an explanation (feature 028)', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', delivery_id: null })} queuePosition={1} />, client());
    const badge = screen.getByText('Aguardando vaga (1º)');
    expect(badge).toHaveAttribute('data-status', 'waiting_slot');
    expect(badge).toHaveAttribute(
      'title',
      'Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.',
    );
  });

  it('shows "Aguardando vaga" without a position while the queue is unknown', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'waiting_slot', delivery_id: null })} />, client());
    expect(screen.getByText('Aguardando vaga')).toBeInTheDocument();
  });

  it('keeps "Aguardando runner" without a position for queued cards', () => {
    renderWithProviders(<CardContent card={makeCard({ status: 'queued', delivery_id: null })} queuePosition={2} />, client());
    const badge = screen.getByText('Aguardando runner');
    expect(badge).not.toHaveAttribute('title');
  });
});
