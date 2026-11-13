import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RUNNER_OFFLINE_AFTER_MS } from '../../hooks/useMyRunners';
import { applyServerEvent } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeRunner, renderWithProviders } from '../../test/utils';
import { RunnerStatusButton, runnerStatusText } from './RunnerStatusButton';

const renderButton = () => renderWithProviders(<RunnerStatusButton />, { route: '/projects/p1/board' });

describe('RunnerStatusButton', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('shows the online state of the user\'s machines', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner()]);
    renderButton();
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
  });

  it('counts the machines online', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([
      makeRunner({ id: 'a' }),
      makeRunner({ id: 'b' }),
      makeRunner({ id: 'c', online: false }),
    ]);
    renderButton();
    expect(await screen.findByText('2 runners online')).toBeInTheDocument();
  });

  it('shows the offline state and links to /runner', async () => {
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ online: false })]);
    renderButton();
    const link = screen.getByTestId('runner-status');
    expect(await screen.findByText('Runner offline')).toBeInTheDocument();
    expect(link).toHaveAttribute('href', '/runner');
    await userEvent.click(link);
    expect(screen.getByTestId('location')).toHaveTextContent('/runner');
  });

  it('follows RUNNER_STATUS events', async () => {
    const list = vi.spyOn(api, 'getMyRunners').mockResolvedValue([]);
    const { client } = renderButton();
    expect(await screen.findByText('Runner offline')).toBeInTheDocument();
    list.mockResolvedValue([makeRunner()]);
    act(() => applyServerEvent(client, 'p1', { type: 'RUNNER_STATUS', project_id: 'p1', online: true, runners: ['laptop'] }));
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
  });

  it('turns offline after 30 s without a heartbeat', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.spyOn(api, 'getMyRunners').mockResolvedValue([makeRunner({ last_seen_at: new Date().toISOString() })]);
    renderButton();
    expect(await screen.findByText('Runner online')).toBeInTheDocument();
    await act(() => vi.advanceTimersByTimeAsync(RUNNER_OFFLINE_AFTER_MS + 5_000));
    expect(screen.getByText('Runner offline')).toBeInTheDocument();
  });
});

describe('runnerStatusText', () => {
  it('names the count of machines online', () => {
    expect([0, 1, 3].map(runnerStatusText)).toEqual(['Runner offline', 'Runner online', '3 runners online']);
  });
});
