import { screen, waitFor, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeProjectRepository } from '../../test/factories';
import { makeAgentCall, makeAgentCallGroup, makeAgentCallPage, makeHandoffMetrics, makeUsageSummary } from '../../test/usage';
import { renderWithProviders, setupUser } from '../../test/utils';
import { ProjectUsagePanel } from './ProjectUsagePanel';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
  user = setupUser();
});

vi.mock('./UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const render = (route = '/projects/p1/settings/usage') =>
  renderWithProviders(<ProjectUsagePanel projectId="p1" />, { route, path: '/projects/:projectId/settings/:tab' });
const lastQuery = () => vi.mocked(api.getAgentCalls).mock.lastCall?.[1];

describe('UsageCallList', () => {
  beforeEach(() => {
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
      items: [
        makeAgentCallGroup(),
        makeAgentCallGroup({ agent_id: 'a2', agent_name: 'Reviewer' }),
        makeAgentCallGroup({ stage_kind: 'discover', stage_key: 'discover', stage_label: 'Discover' }),
      ],
    });
    vi.spyOn(api, 'getAgentCalls').mockResolvedValue(
      makeAgentCallPage({
        items: [
          makeAgentCall({ id: 'c1', cost_usd: 0.42, tool_signature: 'Bash×3' }),
          makeAgentCall({ id: 'c2', cost_usd: null, state: 'none', steps_reported: false, steps_count: null, tool_signature: null }),
        ],
      }),
    );
  });
  afterEach(() => vi.restoreAllMocks());

  it('asks for the calls ordered by cost, descending, and lists them in the order the API sent (CA-01)', async () => {
    render();
    const rows = await screen.findAllByTestId('call-row');
    expect(rows).toHaveLength(2);
    const region = screen.getByRole('region', { name: 'Chamadas' });
    expect(within(region).getByRole('heading', { name: 'Chamadas', level: 3 })).toBeInTheDocument();
    expect(within(region).getByRole('search', { name: 'Filtros das chamadas' })).toBeInTheDocument();
    expect(lastQuery()).toMatchObject({ sort: 'cost', order: 'desc', limit: 50, offset: 0 });
    expect(within(rows[0]!).getByText('US$ 0,42')).toBeInTheDocument();
    // A call without cost keeps an empty cost cell; the API already put it last.
    expect(within(rows[1]!).getAllByRole('cell')[6]).toHaveTextContent('—');
  });

  it('shows stage, agent and version, status, consumption state, token breakdown, duration, steps and signature', async () => {
    render();
    const row = (await screen.findAllByTestId('call-row'))[0]!;
    expect(row).toHaveTextContent('Doing');
    expect(row).toHaveTextContent('Implementer v3');
    expect(row).toHaveTextContent('Sucesso');
    expect(row).toHaveTextContent('completo');
    expect(row).toHaveTextContent('4 mil');
    expect(row).toHaveTextContent('in 1 mil · out 1 mil · cache r 1 mil · cache w 1 mil');
    expect(row).toHaveTextContent('1 min 1 s');
    expect(row).toHaveTextContent('Bash×3');
    expect(within(row).getByRole('link')).toHaveAttribute('href', '/projects/p1/settings/usage/calls/c1');
  });

  it('links the agent to its edit URL beside the date link that opens the call', async () => {
    const agentId = '3f1c2a54-8d6e-4b7a-9c10-2e5f6a7b8c9d';
    vi.mocked(api.getAgentCalls).mockResolvedValue(
      makeAgentCallPage({ items: [makeAgentCall({ id: 'c1', agent_id: agentId })] }),
    );
    render();
    const row = (await screen.findAllByTestId('call-row'))[0]!;
    const links = within(row).getAllByRole('link');
    expect(links).toHaveLength(2);
    expect(links[0]).toHaveAttribute('href', '/projects/p1/settings/usage/calls/c1');
    expect(within(row).getByRole('link', { name: 'Editar agente Implementer' })).toHaveAttribute(
      'href',
      `/projects/p1/settings/agents?agent=${agentId}`,
    );
    expect(row).toHaveTextContent('Implementer v3');
  });

  it('keeps the agent as text for platform calls (no agent id)', async () => {
    vi.mocked(api.getAgentCalls).mockResolvedValue(
      makeAgentCallPage({ items: [makeAgentCall({ id: 'c1', agent_id: null, agent_name: 'Plataforma' })] }),
    );
    render();
    const row = (await screen.findAllByTestId('call-row'))[0]!;
    expect(within(row).getAllByRole('link')).toHaveLength(1);
    expect(within(row).getByRole('link')).toHaveAttribute('href', '/projects/p1/settings/usage/calls/c1');
    expect(row).toHaveTextContent('Plataforma');
  });

  it('keeps a call with zero tokens as "0": "não informado pelo provedor" belongs to the steps of the detail', async () => {
    const zero = { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 };
    vi.mocked(api.getAgentCalls).mockResolvedValue(
      makeAgentCallPage({ items: [makeAgentCall({ id: 'c3', tokens: zero, cost_usd: 0.42 })] }),
    );
    render();
    const row = (await screen.findAllByTestId('call-row'))[0]!;
    expect(row).toHaveTextContent('in 0 · out 0 · cache r 0 · cache w 0');
    expect(row).toHaveTextContent('US$ 0,42');
    expect(row).not.toHaveTextContent('não informado pelo provedor');
    expect(row).not.toHaveTextContent('origem não identificada');
  });

  it('marks a call without steps and shows the date since which steps are recorded (CA-06)', async () => {
    render();
    const rows = await screen.findAllByTestId('call-row');
    expect(rows[1]).toHaveTextContent('sem detalhe por passo');
    expect(screen.getByText('Detalhe por passo disponível desde 02/10/2026.')).toBeInTheDocument();
  });

  it('tells when no call has per-step detail yet', async () => {
    vi.mocked(api.getAgentCalls).mockResolvedValue(makeAgentCallPage({ items: [makeAgentCall()], steps_since: null }));
    render();
    expect(await screen.findByText('Ainda não há chamadas com detalhe por passo.')).toBeInTheDocument();
  });

  it('combines the stage and state filters with the shared agent and status filters (CA-02)', async () => {
    render('/projects/p1/settings/usage?agent=a1&status=failed');
    await screen.findAllByTestId('call-row');
    const stage = screen.getByRole('combobox', { name: 'Etapa' });
    await waitFor(() => expect(within(stage).getAllByRole('option')).toHaveLength(3));
    await user.selectOptions(stage, 'column:doing');
    await user.click(within(screen.getByRole('group', { name: 'Estado do consumo' })).getByRole('checkbox', { name: 'Parcial' }));
    await waitFor(() =>
      expect(lastQuery()).toMatchObject({
        agent: 'a1',
        status: ['failed'],
        stage_kind: 'column',
        stage_key: 'doing',
        state: ['partial'],
        offset: 0,
      }),
    );
  });

  it('sorts by a column and flips the order on a second click', async () => {
    render();
    await screen.findAllByTestId('call-row');
    await user.click(within(screen.getByRole('region', { name: 'Chamadas' })).getByRole('button', { name: 'Tokens' }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ sort: 'tokens', order: 'desc' }));
    await user.click(within(screen.getByRole('region', { name: 'Chamadas' })).getByRole('button', { name: 'Tokens' }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ sort: 'tokens', order: 'asc' }));
    expect(within(screen.getByRole('region', { name: 'Chamadas' })).getByRole('columnheader', { name: /Tokens/ })).toHaveAttribute('aria-sort', 'ascending');
  });

  it('pages through the calls', async () => {
    vi.mocked(api.getAgentCalls).mockResolvedValue(makeAgentCallPage({ items: [makeAgentCall()], total: 120 }));
    render();
    expect(await screen.findByText('Página 1 de 3 · 120 chamadas')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Anterior' })).toBeDisabled();
    await user.click(screen.getByRole('button', { name: 'Próxima' }));
    await waitFor(() => expect(lastQuery()).toMatchObject({ offset: 50 }));
  });

  it('says so when no call matches', async () => {
    vi.mocked(api.getAgentCalls).mockResolvedValue(makeAgentCallPage({ items: [], total: 0 }));
    render();
    expect(await screen.findByText('Nenhuma chamada com esses filtros.')).toBeInTheDocument();
  });

  it('shows the error and retries', async () => {
    vi.mocked(api.getAgentCalls).mockRejectedValueOnce(new Error('falhou'));
    render();
    await user.click(await screen.findByRole('button', { name: 'Tentar de novo' }));
    expect(await screen.findAllByTestId('call-row')).toHaveLength(2);
  });
});
