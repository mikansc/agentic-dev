import { screen } from '@testing-library/react';
import { makeProject, makeProjectRepository } from '../../test/factories';
import { renderWithProviders } from '../../test/utils';
import { ProjectCard } from './ProjectCard';

describe('ProjectCard', () => {
  it('links to the project board and shows its repository', () => {
    renderWithProviders(
      <ProjectCard
        project={makeProject({
          id: 'p9',
          name: 'Beta',
          repositories: [
            makeProjectRepository({ repo_url: 'https://github.com/acme/beta', repo_slug: 'acme/beta' }),
          ],
          description: 'Portal do cliente',
        })}
      />,
      { route: '/' },
    );
    const link = screen.getByRole('link');
    expect(link).toHaveAttribute('href', '/projects/p9/board');
    expect(screen.getByText('Beta')).toBeInTheDocument();
    expect(screen.getByText('https://github.com/acme/beta')).toBeInTheDocument();
    expect(screen.getByText('Portal do cliente')).toBeInTheDocument();
  });

  it('marks a recent project', () => {
    renderWithProviders(<ProjectCard project={makeProject()} recent />, { route: '/' });
    expect(screen.getByText('Recente')).toBeInTheDocument();
  });

  it('omits the recency tag when not recent', () => {
    renderWithProviders(<ProjectCard project={makeProject()} />, { route: '/' });
    expect(screen.queryByText('Recente')).not.toBeInTheDocument();
  });

  it('shows the project live status when provided', () => {
    renderWithProviders(
      <ProjectCard project={makeProject()} status={{ project_id: 'p1', running: 2, queued: 0, failed: 1 }} />,
      { route: '/' },
    );
    expect(screen.getByText('2 em execução')).toBeInTheDocument();
    expect(screen.getByText('1 com falha')).toBeInTheDocument();
  });

  it('omits the status chip when the status is unknown', () => {
    renderWithProviders(<ProjectCard project={makeProject()} />, { route: '/' });
    expect(screen.queryByText(/em execução/)).not.toBeInTheDocument();
  });
});
