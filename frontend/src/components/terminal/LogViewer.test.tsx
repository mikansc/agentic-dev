import { act, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { logStore, taskLogKey } from '../../hooks/logStore';
import { api } from '../../services/api';
import { makeCard, makeRun, renderWithProviders } from '../../test/utils';
import { LogViewer } from './LogViewer';

describe('LogViewer', () => {
  it('shows persisted logs followed by live chunks, and retries failed cards', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([
      { job_id: 'j', column: 'doing', seq: 1, stream: 'stdout', chunk: 'old line\n', created_at: '' },
    ]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([]);
    const retry = vi.spyOn(api, 'retryCard').mockResolvedValue(makeCard({ status: 'running', column: 'doing' }));
    renderWithProviders(
      <LogViewer card={makeCard({ status: 'failed', column: 'doing', last_error: 'boom' })} onClose={() => {}} />,
    );

    await userEvent.click(screen.getByRole('tab', { name: 'Logs' }));
    expect(await screen.findByText('old line')).toBeInTheDocument();
    act(() => logStore.append(taskLogKey('card-1'), { stream: 'stderr', chunk: 'live line\n' }));
    expect(screen.getByTestId('terminal')).toHaveTextContent('old line live line');
    expect(screen.getByText('boom')).toBeInTheDocument();

    await userEvent.click(screen.getByRole('button', { name: /tentar novamente/i }));
    expect(retry).toHaveBeenCalledWith('card-1');
    expect(await screen.findByRole('button', { name: /interromper/i })).toBeInTheDocument();
  });

  it('opens on the agent answers of the card', async () => {
    vi.spyOn(api, 'getCardLogs').mockResolvedValue([]);
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([
      makeRun({ status: 'success', output: 'LGTM', skills_called: ['review'] }),
    ]);
    renderWithProviders(<LogViewer card={makeCard({ column: 'review' })} onClose={() => {}} />);
    expect(await screen.findByTestId('run-output')).toHaveTextContent('LGTM');
    expect(screen.getByText('Skills chamadas: review')).toBeInTheDocument();
  });
});
