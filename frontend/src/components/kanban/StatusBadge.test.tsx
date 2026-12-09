import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { StatusBadge } from './StatusBadge';

describe('StatusBadge', () => {
  it('labels the idle status in pt-BR (FR-012)', () => {
    renderWithProviders(<StatusBadge status="idle" />);
    expect(screen.getByText('Ocioso')).toBeInTheDocument();
    expect(screen.queryByText('Idle')).not.toBeInTheDocument();
  });

  it('keeps the other labels in pt-BR', () => {
    renderWithProviders(<StatusBadge status="running" />);
    expect(screen.getByText('Executando')).toBeInTheDocument();
  });
});
