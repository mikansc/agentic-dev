import { screen, waitFor, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeProjectRepository } from '../../test/factories';
import { makeAgentCallGroup, makeAgentCallPage, makeHandoffMetrics, makeUsageSummary } from '../../test/usage';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { AgentCallTriage } from '../../types/api';
import { ProjectUsagePanel } from './ProjectUsagePanel';

vi.mock('./UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const triage = (overrides: Partial<AgentCallTriage> = {}): AgentCallTriage => ({
  decision: 'cache',
  note: 'prompt repetido',
  decided_by: { id: 'u1', email: 'ana@x.dev', github_login: 'ana' },
  decided_at: '2026-10-21T15:00:00Z',
  agent_version: 3,
  ...overrides,
});

const render = () =>
  renderWithProviders(<ProjectUsagePanel projectId="p1" />, { route: '/projects/p1/settings/usage', path: '/projects/:projectId/settings/:tab' });

describe('UsageTriage', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());
    vi.spyOn(api, 'getAgentCalls').mockResolvedValue(makeAgentCallPage({ items: [] }));
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('saves the decision with its note for the group and shows the one the API returns, replacing the previous (CA-12)', async () => {
    const groups = vi.spyOn(api, 'getAgentCallGroups').mockResolvedValueOnce({ items: [makeAgentCallGroup({ triage: triage() })] });
    const save = vi.spyOn(api, 'saveAgentCallTriage').mockResolvedValue(triage({ decision: 'script', note: 'vira script' }));
    render();
    expect(await screen.findByTestId('current-triage')).toHaveTextContent('Decisão atual: Usar cache');
    expect(screen.getByTestId('current-triage')).toHaveTextContent('ana');

    groups.mockResolvedValue({
      items: [makeAgentCallGroup({ triage: triage({ decision: 'script', note: 'vira script', decided_by: { id: 'u2', email: 'bia@x.dev', github_login: null } }) })],
    });
    const user = setupUser();
    await user.selectOptions(screen.getByLabelText('Decisão'), 'script');
    const note = screen.getByLabelText('Nota');
    await user.clear(note);
    await user.type(note, 'vira script');
    await user.click(screen.getByRole('button', { name: 'Salvar triagem' }));

    expect(save).toHaveBeenCalledWith('p1', {
      stage_kind: 'column',
      stage_key: 'doing',
      agent_id: 'a1',
      agent_name: 'Implementer',
      decision: 'script',
      note: 'vira script',
    });
    await waitFor(() => expect(screen.getByTestId('current-triage')).toHaveTextContent('Decisão atual: Virar script'));
    expect(screen.getByTestId('current-triage')).toHaveTextContent('bia@x.dev');
    expect(screen.getByTestId('current-triage')).toHaveTextContent('vira script');
    expect(screen.getByTestId('current-triage')).not.toHaveTextContent('Usar cache');
  });

  it('shows no current decision for an untriaged group and keeps save off until something changes', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup()] });
    render();
    const form = await screen.findByRole('form', { name: 'Triagem do grupo' });
    expect(screen.queryByTestId('current-triage')).not.toBeInTheDocument();
    expect(within(form).getByRole('button', { name: 'Salvar triagem' })).toBeDisabled();
  });

  it('clears the decision with "Sem decisão"', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ triage: triage() })] });
    const save = vi.spyOn(api, 'saveAgentCallTriage').mockResolvedValue(null);
    render();
    const user = setupUser();
    await user.selectOptions(await screen.findByLabelText('Decisão'), 'none');
    await user.click(screen.getByRole('button', { name: 'Salvar triagem' }));
    expect(save).toHaveBeenCalledWith('p1', expect.objectContaining({ decision: 'none', note: null }));
  });

  it('shows the decision and a warning when the agent changed version since it (CA-13)', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ triage: triage({ agent_version: 2 }), agent_changed: true })] });
    render();
    expect(await screen.findByTestId('current-triage')).toHaveTextContent('Usar cache');
    const warning = screen.getByText(/O agente mudou de versão desde esta decisão \(decidida na v2\)/);
    expect(warning).toHaveAttribute('role', 'status');
    expect(warning.tagName).toBe('P');
    expect(warning).toHaveStyle({ color: '#e3a940' });
  });

  it('shows no warning when the agent did not change', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ triage: triage() })] });
    render();
    await screen.findByTestId('current-triage');
    expect(screen.queryByText(/mudou de versão/)).not.toBeInTheDocument();
  });

  it('shows the error when saving fails and keeps the form', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup()] });
    vi.spyOn(api, 'saveAgentCallTriage').mockRejectedValue(new Error('falhou'));
    render();
    const user = setupUser();
    await user.selectOptions(await screen.findByLabelText('Decisão'), 'keep');
    await user.click(screen.getByRole('button', { name: 'Salvar triagem' }));
    expect(await screen.findByRole('alert')).toBeInTheDocument();
    expect(screen.getByLabelText('Decisão')).toHaveValue('keep');
  });

  it('does not offer triage to calls without a stage', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ stage_kind: null, stage_key: null, stage_label: null })] });
    render();
    expect(await screen.findByText('Chamadas sem etapa não podem ser triadas.')).toBeInTheDocument();
  });
});
