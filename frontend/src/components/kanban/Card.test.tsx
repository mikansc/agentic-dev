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
});
