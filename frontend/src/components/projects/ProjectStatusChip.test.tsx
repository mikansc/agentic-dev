import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { ProjectStatusChip } from './ProjectStatusChip';

describe('ProjectStatusChip', () => {
  it('shows the active counts with their labels', () => {
    renderWithProviders(<ProjectStatusChip running={2} queued={1} failed={0} />);
    expect(screen.getByText('2 em execução')).toBeInTheDocument();
    expect(screen.getByText('1 na fila')).toBeInTheDocument();
    // Zero counts are omitted, never shown as a loud "0 com falha".
    expect(screen.queryByText(/com falha/)).not.toBeInTheDocument();
  });

  it('shows a quiet neutral marker when there is no activity', () => {
    renderWithProviders(<ProjectStatusChip running={0} queued={0} failed={0} />);
    expect(screen.getByText('Sem atividade')).toBeInTheDocument();
  });

  it('is never color-only: every value carries its label', () => {
    renderWithProviders(<ProjectStatusChip running={0} queued={0} failed={3} />);
    expect(screen.getByText('3 com falha')).toBeInTheDocument();
  });

  // Issue #451: an aria-label on a generic container is ignored by assistive tech, so the labelled
  // group must be exposed with a semantic role to be reachable by its accessible name.
  it('exposes "Estado do projeto" as a named group (issue #451)', () => {
    renderWithProviders(<ProjectStatusChip running={2} queued={0} failed={0} />);
    expect(screen.getByRole('group', { name: 'Estado do projeto' })).toBeInTheDocument();
  });
});
