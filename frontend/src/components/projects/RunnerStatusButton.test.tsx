import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeProject, renderWithProviders } from '../../test/utils';
import type { Project } from '../../types/api';
import { RunnerStatusButton } from './RunnerStatusButton';

const renderButton = () =>
  renderWithProviders(<RunnerStatusButton projectId="p1" />, { route: '/projects/p1/board', path: '/projects/:projectId/*' });

describe('RunnerStatusButton', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows the online state', async () => {
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject({ runner_online: true }));
    renderButton();
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
  });

  it('shows the offline state and links to the runner page', async () => {
    vi.spyOn(api, 'getProject').mockResolvedValue(makeProject({ runner_online: false }));
    renderButton();
    const link = screen.getByTestId('runner-status');
    expect(await screen.findByText('Runner offline')).toBeInTheDocument();
    expect(link).toHaveAttribute('href', '/projects/p1/runner');
    await userEvent.click(link);
    expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/runner');
  });

  it('follows live updates of the project query', async () => {
    const project = makeProject({ runner_online: false });
    vi.spyOn(api, 'getProject').mockResolvedValue(project);
    const { client } = renderButton();
    expect(await screen.findByText('Runner offline')).toBeInTheDocument();
    act(() => client.setQueryData<Project>(queryKeys.project('p1'), { ...project, runner_online: true }));
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
  });
});
