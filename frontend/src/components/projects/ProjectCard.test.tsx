import { screen } from '@testing-library/react';
import { makeProject, renderWithProviders } from '../../test/utils';
import { ProjectCard } from './ProjectCard';

describe('ProjectCard', () => {
  it('links to the project board and shows its repository', () => {
    renderWithProviders(
      <ProjectCard project={makeProject({ id: 'p9', name: 'Beta', repo_url: 'https://github.com/acme/beta' })} />,
      { route: '/' },
    );
    const link = screen.getByRole('link');
    expect(link).toHaveAttribute('href', '/projects/p9/board');
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.getByText('https://github.com/acme/beta')).toBeInTheDocument();
  });

  it('marks a recent project', () => {
    renderWithProviders(<ProjectCard project={makeProject()} recent />, { route: '/' });
    expect(screen.getByText('Recente')).toBeInTheDocument();
  });

  it('omits the recency tag when not recent', () => {
    renderWithProviders(<ProjectCard project={makeProject()} />, { route: '/' });
    expect(screen.queryByText('Recente')).not.toBeInTheDocument();
  });
});
