import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeProjectRepository } from '../../test/factories';
import { makeAgentCallGroup, makeAgentCallPage, makeUsageSummary } from '../../test/usage';
import { renderWithProviders } from '../../test/utils';
import { ProjectUsagePanel } from './ProjectUsagePanel';

vi.mock('./UsageChart', () => ({ default: () => <div data-testid="usage-chart" /> }));

const render = (route = '/projects/p1/settings/usage') =>
  renderWithProviders(<ProjectUsagePanel projectId="p1" />, { route, path: '/projects/:projectId/settings/:tab' });

describe('UsageCandidates', () => {
  beforeEach(() => {
    vi.spyOn(api, 'listProjectRepositories').mockResolvedValue([makeProjectRepository()]);
    vi.spyOn(api, 'getUsageAgents').mockResolvedValue([]);
    vi.spyOn(api, 'getUsageSummary').mockResolvedValue(makeUsageSummary());
    vi.spyOn(api, 'getAgentCalls').mockResolvedValue(makeAgentCallPage({ items: [] }));
    vi.spyOn(api, 'listEpics').mockResolvedValue([]);
    vi.spyOn(api, 'listArchivedEpics').mockResolvedValue([]);
  });
  afterEach(() => vi.restoreAllMocks());

  it('shows the calls of one agent and stage as a single group with the common signatures (CA-08)', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup()] });
    render();
    const cards = await screen.findAllByTestId('candidate');
    expect(cards).toHaveLength(1);
    const region = screen.getByRole('region', { name: 'Candidatos à economia' });
    expect(within(region).getByRole('heading', { name: 'Candidatos à economia', level: 3 })).toBeInTheDocument();
    expect(cards[0]!.tagName).toBe('ARTICLE');
    expect(cards[0]).toHaveTextContent('Implementer');
    expect(cards[0]).toHaveTextContent('Doing');
    expect(cards[0]).toHaveTextContent('12');
    expect(within(cards[0]!).getByText('Bash×3')).toBeInTheDocument();
    expect(cards[0]).toHaveTextContent('Read×2 Edit');
    expect(cards[0]).toHaveTextContent('48 mil');
  });

  it('shows only the known cost and how many calls have none (CA-09)', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ cost_usd: 3.6, calls_without_cost: 3 })] });
    render();
    const card = await screen.findByTestId('candidate');
    expect(card).toHaveTextContent('US$ 3,60');
    expect(card).toHaveTextContent('US$ 0,40');
    expect(card).toHaveTextContent('3 chamadas sem custo');
  });

  it('omits the count when every call has a cost and shows a dash when none does', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
      items: [makeAgentCallGroup({ calls_without_cost: 0 }), makeAgentCallGroup({ agent_id: 'a2', agent_name: 'Reviewer', cost_usd: null, avg_cost_usd: null, calls: 2, calls_without_cost: 2 })],
    });
    render();
    const [full, none] = await screen.findAllByTestId('candidate');
    expect(full).not.toHaveTextContent('sem custo');
    expect(none).toHaveTextContent('2 chamadas sem custo');
    expect(none).not.toHaveTextContent('US$');
  });

  it('lists the active signals with their lever and leaves the inactive ones out', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup()] });
    render();
    const card = await screen.findByTestId('candidate');
    expect(within(card).getByRole('list', { name: 'Sinais de economia' })).toBeInTheDocument();
    expect(within(card).getByText('Passos mecânicos')).toBeInTheDocument();
    expect(card).toHaveTextContent('Trocar por um script');
    expect(card).not.toHaveTextContent('Contexto inflado');
  });

  it('says so when no signal is active', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ signals: [] })] });
    render();
    expect(await screen.findByText('Nenhum sinal de economia ativo.')).toBeInTheDocument();
  });

  it('links to the call list filtered by the group, keeping the period', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
      items: [makeAgentCallGroup(), makeAgentCallGroup({ agent_id: null, agent_name: 'Old', deleted: true })],
    });
    render('/projects/p1/settings/usage?period=7d&page=2');
    const [live, deleted] = await screen.findAllByRole('link', { name: 'Ver chamadas' });
    const liveQuery = new URLSearchParams(live!.getAttribute('href')!.split('?')[1]);
    expect(Object.fromEntries(liveQuery)).toEqual({ period: '7d', agent: 'a1', stage: 'column:doing' });
    expect(new URLSearchParams(deleted!.getAttribute('href')!.split('?')[1]).get('agent')).toBe('deleted:p1:Old');
  });

  it('asks for the groups of the selected period', async () => {
    const spy = vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [] });
    render('/projects/p1/settings/usage?period=custom&from=2026-10-01&to=2026-10-15');
    expect(await screen.findByText('Nenhuma chamada neste período.')).toBeInTheDocument();
    expect(spy.mock.lastCall?.[1]).toMatchObject({ from: '2026-10-01', to: '2026-10-15' });
  });
});
