import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeEpicSummary, makeProjectRepository } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import { makeAgentCallPage, makeHandoffMetrics, makeOriginTotals, makeUsageAgent, makeUsageSummary } from '../../test/usage';
import { ProjectUsagePanel } from './ProjectUsagePanel';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

vi.mock('./UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const render = (route = '/projects/p1/settings/usage') =>
  renderWithProviders(<ProjectUsagePanel projectId="p1" />, { route, path: '/projects/:projectId/settings/:tab' });
const EPIC_A = '11111111-1111-4111-8111-111111111111';
const EPIC_B = '22222222-2222-4222-8222-222222222222';
const lastQuery = () => vi.mocked(api.getUsageSummary).mock.lastCall?.[0];

describe('ProjectUsagePanel', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([
      { key: 'a1', name: 'Implementer', project_id: 'p1', project_name: 'Alpha', deleted: false },
      { key: 'deleted:p1:Old', name: 'Old', project_id: 'p1', project_name: 'Alpha', deleted: true },
    ]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [] });
    vi.spyOn(api, 'getAgentCalls').mockResolvedValue(makeAgentCallPage({ items: [] }));
    vi.spyOn(api, 'listEpics').mockResolvedValue([makeEpicSummary({ id: EPIC_A, title: 'Autenticação' })]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([
      makeEpicSummary({ id: EPIC_B, title: 'Legado', archived_at: '2026-10-01T10:00:00Z' }),
    ]);
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('shows the four cards for the last 30 days by default, in the browser time zone', async () => {
    render();
    expect(await screen.findByRole('region', { name: 'Custo estimado' })).toHaveTextContent('US$ 12,84');
    expect(screen.getByRole('region', { name: 'Tokens' })).toHaveTextContent('9,87 mi');
    expect(screen.getByRole('region', { name: 'Runs' })).toHaveTextContent('142');
    expect(screen.getByRole('region', { name: 'Custo médio por run' })).toHaveTextContent('US$ 0,09');
    expect(screen.getAllByText('custo estimado (preço de API)').length).toBeGreaterThan(0);
    expect(screen.getAllByRole('img', { name: /Em assinatura Pro\/Max/ }).length).toBeGreaterThan(0);
    expect(screen.getByText('Dados disponíveis desde 02/10/2026.')).toBeInTheDocument();
    const query = lastQuery();
    expect(query?.tz).toBe(Intl.DateTimeFormat().resolvedOptions().timeZone);
    expect(query?.project_id).toBe('p1');
    const days = (Date.parse(query!.to) - Date.parse(query!.from)) / 86_400_000;
    expect(days).toBe(29);
  });

  it('has no project filter and lists only the agents of the project', async () => {
    render();
    const agent = await screen.findByRole('combobox', { name: 'Agente' });
    expect(api.getUsageAgents).toHaveBeenCalledWith('p1');
    await waitFor(() => expect(within(agent).getByRole('option', { name: 'Old · Alpha (excluído)' })).toBeInTheDocument());
    expect(screen.queryByRole('combobox', { name: 'Projeto' })).not.toBeInTheDocument();
    expect(screen.queryByRole('combobox', { name: /ferramenta|harness/i })).not.toBeInTheDocument();
    expect(
      screen.getByText('Tokens e custo estimado das execuções de agentes disparadas pela plataforma neste projeto.'),
    ).toBeInTheDocument();
  });

  it('reads and writes the filters in the URL, always for the project', async () => {
    render('/projects/p1/settings/usage?source=discover&status=failed');
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()).toMatchObject({ project_id: 'p1', source: 'discover', status: ['failed'] });
    await user.selectOptions(screen.getByRole('combobox', { name: 'Período' }), 'custom');
    // jsdom's date inputs ignore typing: set the value as the picker would.
    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-09-01' } });
    await waitFor(() => expect(lastQuery()).toMatchObject({ from: '2026-09-01', project_id: 'p1' }));
    await user.click(screen.getByRole('checkbox', { name: 'Sucesso' }));
    await waitFor(() => expect(lastQuery()?.status).toEqual(['failed', 'success']));
    await user.selectOptions(screen.getByRole('combobox', { name: 'Origem' }), 'card');
    await waitFor(() => expect(lastQuery()).toMatchObject({ source: 'card', project_id: 'p1' }));
    await user.selectOptions(await screen.findByRole('combobox', { name: 'Agente' }), 'a1');
    await waitFor(() => expect(lastQuery()).toMatchObject({ agent: 'a1', project_id: 'p1' }));
  });

  it('offers Plataforma (source=backend) in the source filter and queries backend usage', async () => {
    render();
    await screen.findByRole('region', { name: 'Runs' });
    const sourceSelect = screen.getByRole('combobox', { name: 'Origem' });
    expect(within(sourceSelect).getByRole('option', { name: 'Plataforma' })).toHaveValue('backend');
    await user.selectOptions(sourceSelect, 'backend');
    await waitFor(() => expect(lastQuery()).toMatchObject({ source: 'backend', project_id: 'p1' }));
  });

  it('lists all epics, marks the archived ones and filters by epic or by none', async () => {
    render();
    const epic = await screen.findByRole('combobox', { name: 'Épico' });
    await waitFor(() => expect(within(epic).getByRole('option', { name: 'Legado (arquivado)' })).toBeInTheDocument());
    expect(within(epic).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Todos os épicos',
      'Sem épico',
      'Autenticação',
      'Legado (arquivado)',
    ]);
    expect(lastQuery()).not.toHaveProperty('epic_id');
    await user.selectOptions(epic, EPIC_A);
    await waitFor(() => expect(lastQuery()).toMatchObject({ epic_id: EPIC_A, project_id: 'p1' }));
    await user.selectOptions(epic, 'none');
    await waitFor(() => expect(lastQuery()?.epic_id).toBe('none'));
    await user.selectOptions(epic, '');
    await waitFor(() => expect(lastQuery()).not.toHaveProperty('epic_id'));
  });

  it('reads the epic from the URL', async () => {
    render(`/projects/p1/settings/usage?epic=${EPIC_B}`);
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()?.epic_id).toBe(EPIC_B);
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Épico' })).toHaveValue(EPIC_B));
  });

  it('tolerates an epic in the URL that is not in the list', async () => {
    const missing = '33333333-3333-4333-8333-333333333333';
    render(`/projects/p1/settings/usage?epic=${missing}`);
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()?.epic_id).toBe(missing);
    expect(within(screen.getByRole('combobox', { name: 'Épico' })).getByRole('option', { name: 'Épico não encontrado' })).toBeInTheDocument();
  });

  it('ignores an epic in the URL that is neither an id nor none', async () => {
    render('/projects/p1/settings/usage?epic=bogus');
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()).not.toHaveProperty('epic_id');
  });

  it('ignores a project in the URL', async () => {
    render('/projects/p1/settings/usage?project=other');
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()?.project_id).toBe('p1');
  });

  it('warns about runs without usage data', async () => {
    vi.mocked(api.getUsageSummary).mockResolvedValue(
      makeUsageSummary({ totals: { ...makeUsageSummary().totals, no_data_runs: 3 } }),
    );
    render();
    expect(await screen.findByText(/3 execuções sem dados de uso/)).toHaveAttribute('role', 'status');
  });

  it('says when the period has no runs, without chart or tables', async () => {
    const empty = makeUsageSummary();
    vi.mocked(api.getUsageSummary).mockResolvedValue({
      ...empty,
      totals: { ...empty.totals, cost_usd: null, runs: 0, runs_with_cost: 0, avg_cost_per_run: null },
      agents: [],
      models: [],
    });
    render();
    expect(await screen.findByText('Nenhuma execução neste período.')).toBeInTheDocument();
    expect(screen.queryByTestId('usage-chart')).not.toBeInTheDocument();
    expect(screen.queryByRole('region', { name: 'Consumo por agente' })).not.toBeInTheDocument();
  });

  it('explains that collection starts now when there was never any usage', async () => {
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeUsageSummary({ data_since: null }));
    render();
    expect(await screen.findByText(/começam a ser coletados/)).toBeInTheDocument();
  });

  it('offers to retry after an error', async () => {
    vi.mocked(api.getUsageSummary).mockRejectedValueOnce(new Error('boom'));
    render();
    expect(await screen.findByRole('alert')).toHaveTextContent('boom');
    await user.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('region', { name: 'Runs' })).toBeInTheDocument();
  });

  it('shows the chart and the tables', async () => {
    render();
    expect(await screen.findByTestId('usage-chart')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Consumo por agente' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Consumo por modelo' })).toBeInTheDocument();
  });

  it('keeps active and unlinked repositories in the filter even when summary.by_repository is filtered', async () => {
    const REPO_ACTIVE = '44444444-4444-4444-8444-444444444444';
    const REPO_UNLINKED = '55555555-5555-4555-8555-555555555555';
    const REPO_RETIRED = '66666666-6666-4666-8666-666666666666';
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([
      makeProjectRepository({ id: REPO_ACTIVE, label: 'api' }),
      makeProjectRepository({ id: REPO_UNLINKED, label: 'legacy', unlinked_at: '2026-10-01T10:00:00Z' }),
      makeProjectRepository({ id: REPO_RETIRED, label: 'retired', unlinked_at: '2026-09-15T10:00:00Z' }),
    ]);
    // Backend filters UsageRecord.repository_id before aggregating by_repository.
    vi.mocked(api.getUsageSummary).mockResolvedValue(
      makeUsageSummary({
        by_repository: [
          {
            repository_id: REPO_ACTIVE,
            label: 'api',
            project_id: 'p1',
            project_name: 'Alpha',
            unlinked: false,
            cost_usd: 1,
            tokens: { input: 10, output: 10, cache_read: 0, cache_write: 0, total: 20 },
            runs: 1,
            no_data_runs: 0,
          },
        ],
      }),
    );
    render(`/projects/p1/settings/usage?repository=${REPO_ACTIVE}`);
    const select = await screen.findByRole('combobox', { name: 'Repositório' });
    await waitFor(() =>
      expect(within(select).getByRole('option', { name: 'legacy (desvinculado)' })).toBeInTheDocument(),
    );
    expect(api.listProjectRepositories).toHaveBeenCalledWith('p1', { includeUnlinked: true });
    expect(select).toHaveValue(REPO_ACTIVE);
    expect(within(select).getAllByRole('option').map((o) => o.textContent)).toEqual([
      'Todos os repositórios',
      'Nível do projeto (planejamento)',
      'api',
      'legacy (desvinculado)',
      'retired (desvinculado)',
    ]);
  });

  it('keeps an unlinked repository selected without "not found" when the current window has no runs', async () => {
    const REPO_ACTIVE = '44444444-4444-4444-8444-444444444444';
    const REPO_UNLINKED = '55555555-5555-4555-8555-555555555555';
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([
      makeProjectRepository({ id: REPO_ACTIVE, label: 'api' }),
      makeProjectRepository({ id: REPO_UNLINKED, label: 'legacy', unlinked_at: '2026-10-01T10:00:00Z' }),
    ]);
    const empty = makeUsageSummary();
    vi.mocked(api.getUsageSummary).mockResolvedValue({
      ...empty,
      totals: { ...empty.totals, cost_usd: null, runs: 0, runs_with_cost: 0, avg_cost_per_run: null },
      agents: [],
      models: [],
      by_repository: [],
    });
    render(`/projects/p1/settings/usage?repository=${REPO_UNLINKED}`);
    const select = await screen.findByRole('combobox', { name: 'Repositório' });
    await waitFor(() =>
      expect(within(select).getByRole('option', { name: 'legacy (desvinculado)' })).toBeInTheDocument(),
    );
    expect(api.listProjectRepositories).toHaveBeenCalledWith('p1', { includeUnlinked: true });
    expect(select).toHaveValue(REPO_UNLINKED);
    expect(within(select).queryByRole('option', { name: 'Repositório não encontrado' })).not.toBeInTheDocument();
  });

  it('shows "Repositório não encontrado" for an unknown repository id in the URL', async () => {
    const REPO_ACTIVE = '44444444-4444-4444-8444-444444444444';
    const REPO_UNKNOWN = '77777777-7777-4777-8777-777777777777';
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([
      makeProjectRepository({ id: REPO_ACTIVE, label: 'api' }),
    ]);
    vi.mocked(api.getUsageSummary).mockResolvedValue(makeUsageSummary({ by_repository: [] }));
    render(`/projects/p1/settings/usage?repository=${REPO_UNKNOWN}`);
    const select = await screen.findByRole('combobox', { name: 'Repositório' });
    await waitFor(() => expect(within(select).getByRole('option', { name: 'api' })).toBeInTheDocument());
    expect(select).toHaveValue(REPO_UNKNOWN);
    expect(within(select).getByRole('option', { name: 'Repositório não encontrado' })).toBeInTheDocument();
  });

  describe('split by origin', () => {
    const zero = { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 };
    const withSplit = (origin_split: ReturnType<typeof makeOriginTotals> | null, origin_since: string | null = '2026-10-05T12:00:00Z') =>
      makeUsageSummary({ agents: [makeUsageAgent({ origin_split })], origin_since });
    const unidentified = makeOriginTotals({ unidentified: { ...zero, input: 10, total: 10 }, unidentified_calls: 3 });

    it('says since when the split exists when the period has unidentified calls', async () => {
      vi.spyOn(api, 'getUsageSummary').mockResolvedValue(withSplit(unidentified));
      render();
      expect(await screen.findByText('Divisão por origem disponível desde 05/10/2026.')).toBeInTheDocument();
    });

    it('says "ainda sem dados" when no call of the project has an origin yet', async () => {
      vi.spyOn(api, 'getUsageSummary').mockResolvedValue(
        withSplit(makeOriginTotals({ main: null, subagent: null, unidentified: { ...zero, input: 10, total: 10 }, unidentified_calls: 3 }), null),
      );
      render();
      expect(await screen.findByText('Divisão por origem: ainda sem dados.')).toBeInTheDocument();
      expect(screen.queryByText(/disponível desde/)).not.toBeInTheDocument();
    });

    it('says nothing about since when every call is identified or none can be split (platform, no usage data)', async () => {
      const summary = vi.spyOn(api, 'getUsageSummary').mockResolvedValue(withSplit(makeOriginTotals()));
      const { unmount } = render();
      await screen.findByRole('region', { name: 'Consumo por agente' });
      expect(screen.queryByText(/Divisão por origem/)).not.toBeInTheDocument();
      unmount();
      summary.mockResolvedValue(withSplit(null, null));
      render();
      await screen.findByRole('region', { name: 'Consumo por agente' });
      expect(screen.queryByText(/Divisão por origem/)).not.toBeInTheDocument();
    });

    it('explains that the unidentified line uses the totals of the call, only when there is a split to read', async () => {
      const summary = vi.spyOn(api, 'getUsageSummary').mockResolvedValue(withSplit(unidentified));
      const { unmount } = render();
      expect(await screen.findByText(/soma os totais das chamadas sem divisão por origem/)).toBeInTheDocument();
      unmount();
      summary.mockResolvedValue(withSplit(null, null));
      render();
      await screen.findByRole('region', { name: 'Consumo por agente' });
      expect(screen.queryByText(/soma os totais das chamadas/)).not.toBeInTheDocument();
    });

    it('keeps the cards, the model table and the call cost the same with and without the split (RF-18)', async () => {
      const read = async () => {
        const { unmount } = render();
        await screen.findByRole('region', { name: 'Consumo por modelo' });
        const names = ['Custo estimado', 'Tokens', 'Runs', 'Custo médio por run', 'Consumo por modelo'];
        const text = names.map((name) => screen.getByRole('region', { name }).textContent);
        const cost = within(screen.getByRole('region', { name: 'Consumo por agente' })).getByRole('row', { name: /Implementer/ });
        unmount();
        return { text, cost: /US\$ 7,10/.test(cost.textContent ?? '') };
      };
      const summary = vi.spyOn(api, 'getUsageSummary').mockResolvedValue(withSplit(null, null));
      const before = await read();
      summary.mockResolvedValue(withSplit(unidentified));
      const after = await read();
      expect(before.text.join('|')).toContain('US$ 12,84');
      expect(after).toEqual(before);
      expect(after.cost).toBe(true);
    });
  });
});
