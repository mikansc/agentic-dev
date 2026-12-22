import { screen } from '@testing-library/react';
import { renderWithProviders } from '../../test/utils';
import { ProjectStatusChip } from './ProjectStatusChip';

// Issue #451: an aria-label on a generic container is ignored by assistive tech, so the labelled
// group must be exposed with a semantic role to be reachable by its accessible name.
describe('aria-label on generic containers (issue #451)', () => {
  it('ProjectStatusChip exposes "Estado do projeto" as a named group', () => {
    renderWithProviders(<ProjectStatusChip running={2} queued={0} failed={0} />);
    expect(screen.getByRole('group', { name: 'Estado do projeto' })).toBeInTheDocument();
  });
});
