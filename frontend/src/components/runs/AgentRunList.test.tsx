import { act, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';
import { applyServerEvent } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeRun, renderWithProviders } from '../../test/utils';
import { AgentRunList, CardRuns } from './AgentRunList';

describe('AgentRunList', () => {
  it('groups steps by job, latest first, with answer, skills and warnings', async () => {
    const runs = [
      makeRun({ id: 'n2', job_id: 'new', step_index: 1, status: 'skipped', agent_snapshot: { ...makeRun().agent_snapshot, name: 'Docs' } }),
      makeRun({
        id: 'n1',
        job_id: 'new',
        step_index: 0,
        status: 'success',
        output: 'Found 2 issues',
        skills_called: ['review', 'git'],
        warnings: [{ code: 'write_attempt', detail: 'Reverted: notes.md' }],
        started_at: '2026-10-24T10:00:00Z',
      }),
      makeRun({ id: 'o1', job_id: 'old', step_index: 0, status: 'failed', error: 'exit 1' }),
    ];
    renderWithProviders(<AgentRunList runs={runs} />);

    const [latest, previous] = screen.getAllByRole('region');
    expect(latest).toHaveAccessibleName('Execução mais recente');
    const steps = within(latest!).getAllByRole('listitem');
    expect(steps.map((s) => s.querySelector('strong')?.textContent)).toEqual(['1. Reviewer', '2. Docs']);
    expect(within(steps[0]!).getByTestId('run-output')).toHaveTextContent('Found 2 issues');
    expect(within(steps[0]!).getByText('Skills chamadas: review, git')).toBeInTheDocument();
    expect(within(steps[0]!).getByRole('status')).toHaveTextContent(/alterações foram desfeitas.*Reverted: notes\.md/);
    expect(within(steps[1]!).getByText('Não executado')).toBeInTheDocument();
    expect(within(previous!).getByText('exit 1')).toBeInTheDocument();
  });

  it('labels jobs restarted from a later step', () => {
    renderWithProviders(
      <AgentRunList
        runs={[
          makeRun({ id: 'n1', job_id: 'new', step_index: 1, status: 'running' }),
          makeRun({ id: 'n2', job_id: 'new', step_index: 2 }),
          makeRun({ id: 'o1', job_id: 'old', step_index: 0, status: 'success' }),
          makeRun({ id: 'o2', job_id: 'old', step_index: 1, status: 'failed' }),
        ]}
      />,
    );
    const [latest, previous] = screen.getAllByRole('region');
    expect(latest).toHaveTextContent('Execução mais recente · retomada a partir do passo 2');
    expect(previous).not.toHaveTextContent('retomada');
  });

  it('explains denied permissions with the denied actions', () => {
    const warnings = [{ code: 'permission_denied', detail: 'Denied 1 action(s): Bash git push origin main' }];
    renderWithProviders(<AgentRunList runs={[makeRun({ status: 'failed', warnings })]} />);
    expect(screen.getByRole('status')).toHaveTextContent(
      /ações negadas por falta de permissão.*Denied 1 action\(s\): Bash git push origin main/,
    );
  });

  it('shows the chained input on demand', async () => {
    renderWithProviders(<AgentRunList runs={[makeRun({ status: 'success', output: 'ok', chained_input: 'from A' })]} />);
    expect(screen.queryByText(/from A/)).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole('button', { name: /entrada recebida do passo anterior/i }));
    expect(screen.getByText(/from A/)).toBeInTheDocument();
  });

  it('updates live from AGENT_RUN_UPDATED events', async () => {
    vi.spyOn(api, 'getCardRuns').mockResolvedValue([makeRun({ status: 'running' })]);
    const { client } = renderWithProviders(<CardRuns cardId="card-1" />);
    expect(await screen.findByText('Executando')).toBeInTheDocument();

    act(() =>
      applyServerEvent(client, 'p1', { type: 'AGENT_RUN_UPDATED', run: makeRun({ status: 'success', output: 'Done!' }) }),
    );
    expect(await screen.findByTestId('run-output')).toHaveTextContent('Done!');
    expect(screen.getByText('Concluído')).toBeInTheDocument();
  });
});
