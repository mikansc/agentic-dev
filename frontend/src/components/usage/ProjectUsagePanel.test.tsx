import { fireEvent, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { api } from '../../services/api';
import { renderWithProviders } from '../../test/utils';
import { makeUsageSummary } from '../../test/usage';
import { ProjectUsagePanel } from './ProjectUsagePanel';

vi.mock('./UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const render = (route = '/projects/p1/settings/usage') =>
  renderWithProviders(<ProjectUsagePanel projectId="p1" />, { route, path: '/projects/:projectId/settings/:tab' });
const lastQuery = () => vi.mocked(api.getUsageSummary).mock.lastCall?.[0];

describe('ProjectUsagePanel', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([
      { key: 'a1', name: 'Implementer', project_id: 'p1', project_name: 'Alpha', deleted: false },
      { key: 'deleted:p1:Old', name: 'Old', project_id: 'p1', project_name: 'Alpha', deleted: true },
    ]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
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
  });

  it('reads and writes the filters in the URL, always for the project', async () => {
    render('/projects/p1/settings/usage?source=discover&status=failed');
    await screen.findByRole('region', { name: 'Runs' });
    expect(lastQuery()).toMatchObject({ project_id: 'p1', source: 'discover', status: ['failed'] });
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Período' }), 'custom');
    // jsdom's date inputs ignore typing: set the value as the picker would.
    fireEvent.change(screen.getByLabelText('De'), { target: { value: '2026-09-01' } });
    await waitFor(() => expect(lastQuery()).toMatchObject({ from: '2026-09-01', project_id: 'p1' }));
    await userEvent.click(screen.getByRole('checkbox', { name: 'Sucesso' }));
    await waitFor(() => expect(lastQuery()?.status).toEqual(['failed', 'success']));
    await userEvent.selectOptions(screen.getByRole('combobox', { name: 'Origem' }), 'card');
    await waitFor(() => expect(lastQuery()).toMatchObject({ source: 'card', project_id: 'p1' }));
    await userEvent.selectOptions(await screen.findByRole('combobox', { name: 'Agente' }), 'a1');
    await waitFor(() => expect(lastQuery()).toMatchObject({ agent: 'a1', project_id: 'p1' }));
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
    expect(await screen.findByText(/3 execuções sem dados de uso/)).toBeInTheDocument();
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
    await userEvent.click(screen.getByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findByRole('region', { name: 'Runs' })).toBeInTheDocument();
  });

  it('shows the chart and the tables', async () => {
    render();
    expect(await screen.findByTestId('usage-chart')).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Consumo por agente' })).toBeInTheDocument();
    expect(screen.getByRole('region', { name: 'Consumo por modelo' })).toBeInTheDocument();
  });
});
