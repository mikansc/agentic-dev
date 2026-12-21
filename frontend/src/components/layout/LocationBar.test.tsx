import { screen, within } from '@testing-library/react';
import { makeProject } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { LocationBar } from './LocationBar';

describe('LocationBar', () => {
  it('shows the project and the current section as the h1, with the project name once', () => {
    renderWithProviders(<LocationBar project={makeProject({ id: 'p1', name: 'E2E' })} section="board" />, {
      route: '/projects/p1/board',
    });
    const nav = screen.getByRole('navigation', { name: 'Localização' });
    expect(within(nav).getByRole('link', { name: 'E2E' })).toHaveAttribute('href', '/projects/p1/board');
    const heading = within(nav).getByRole('heading', { level: 1, name: 'Kanban' });
    expect(heading).toHaveAttribute('aria-current', 'page');
    expect(within(nav).getAllByText('E2E')).toHaveLength(1);
  });

  it('shows Finalizados as the current section, keeping the project link to the board', () => {
    renderWithProviders(<LocationBar project={makeProject({ id: 'p1', name: 'E2E' })} section="finished" />, {
      route: '/projects/p1/finished',
    });
    const nav = screen.getByRole('navigation', { name: 'Localização' });
    expect(within(nav).getByRole('link', { name: 'E2E' })).toHaveAttribute('href', '/projects/p1/board');
    const heading = within(nav).getByRole('heading', { level: 1, name: 'Finalizados' });
    expect(heading).toHaveAttribute('aria-current', 'page');
    expect(within(nav).queryByRole('link', { name: 'Épicos' })).not.toBeInTheDocument();
  });

  it('ends the trail on the epic title when inside one', () => {
    renderWithProviders(
      <LocationBar project={makeProject({ id: 'p1', name: 'E2E' })} section="epics" epic={{ id: 'e1', title: 'Autenticação' }} />,
      { route: '/projects/p1/epics/e1' },
    );
    const nav = screen.getByRole('navigation', { name: 'Localização' });
    expect(within(nav).getByRole('heading', { level: 1, name: 'Autenticação' })).toBeInTheDocument();
    expect(within(nav).getByRole('link', { name: 'Épicos' })).toHaveAttribute('href', '/projects/p1/epics');
  });
});
