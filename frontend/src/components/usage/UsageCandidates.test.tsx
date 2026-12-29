import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeProjectRepository } from '../../test/factories';
import { makeAgentCallGroup, makeAgentCallPage, makeHandoffMetrics, makeOriginTotals, makeUsageSummary } from '../../test/usage';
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
    vi.spyOn(api, 'getHandoffMetrics').mockResolvedValue(makeHandoffMetrics());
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

  it('links the agent name to its edit URL and keeps "Ver chamadas" as the row action', async () => {
    const agentId = '3f1c2a54-8d6e-4b7a-9c10-2e5f6a7b8c9d';
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ agent_id: agentId })] });
    render();
    const card = await screen.findByTestId('candidate');
    expect(within(card).getByRole('link', { name: 'Editar agente Implementer' })).toHaveAttribute(
      'href',
      `/projects/p1/settings/agents?agent=${agentId}`,
    );
    expect(within(card).getByRole('link', { name: 'Ver chamadas' })).toBeInTheDocument();
  });

  it('keeps deleted agents and platform calls as text', async () => {
    vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
      items: [
        makeAgentCallGroup({ agent_id: null, agent_name: 'Old', deleted: true }),
        makeAgentCallGroup({ agent_id: null, agent_name: 'Plataforma', stage_key: 'platform' }),
      ],
    });
    render();
    const cards = await screen.findAllByTestId('candidate');
    for (const card of cards) {
      expect(within(card).getAllByRole('link').map((l) => l.textContent)).toEqual(['Ver chamadas']);
    }
    expect(cards[0]).toHaveTextContent('Old (excluído)');
  });

  it('asks for the groups of the selected period', async () => {
    const spy = vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [] });
    render('/projects/p1/settings/usage?period=custom&from=2026-10-01&to=2026-10-15');
    expect(await screen.findByText('Nenhuma chamada neste período.')).toBeInTheDocument();
    expect(spy.mock.lastCall?.[1]).toMatchObject({ from: '2026-10-01', to: '2026-10-15' });
  });

  describe('tokens by origin', () => {
    const tokens = (total: number) => ({ input: total, output: 0, cache_read: 0, cache_write: 0, total });
    const region = () => screen.getByRole('region', { name: 'Candidatos à economia' });

    it('shows, in each group, the tokens of the main agent, of the subagents and the unidentified ones apart', async () => {
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
        items: [
          makeAgentCallGroup({
            origin_split: makeOriginTotals({ main: tokens(3000), subagent: tokens(1200), unidentified: tokens(450), unidentified_calls: 1 }),
          }),
          makeAgentCallGroup({ agent_id: 'a2', agent_name: 'Reviewer', origin_split: makeOriginTotals({ main: tokens(900), subagent: tokens(0) }) }),
        ],
        origin_since: '2026-10-05T12:00:00Z',
      });
      render();
      const [first, second] = await screen.findAllByTestId('candidate');
      const origin = (card: HTMLElement, name: string) => within(card).getByText(name).nextElementSibling?.textContent;
      expect(origin(first!, 'Agente principal')).toBe('3 mil');
      expect(origin(first!, 'Subagentes')).toBe('1,2 mil');
      expect(origin(first!, 'Origem não identificada')).toBe('450');
      // The group's own Tokens and cost stay the call's.
      expect(first).toHaveTextContent('48 mil');
      expect(first).toHaveTextContent('US$ 3,60');
      expect(origin(second!, 'Subagentes')).toBe('0');
    });

    it('shows a dash for main and subagents when the group has no identified call, and all tokens as unidentified', async () => {
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
        items: [makeAgentCallGroup({ origin_split: makeOriginTotals({ main: null, subagent: null, unidentified: tokens(48000), unidentified_calls: 12 }) })],
        origin_since: null,
      });
      render();
      const card = await screen.findByTestId('candidate');
      const origin = (name: string) => within(card).getByText(name).nextElementSibling?.textContent;
      expect([origin('Agente principal'), origin('Subagentes'), origin('Origem não identificada')]).toEqual(['—', '—', '48 mil']);
    });

    it('shows no origin items for a group of platform calls or calls without usage', async () => {
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({ items: [makeAgentCallGroup({ origin_split: null })], origin_since: null });
      render();
      const card = await screen.findByTestId('candidate');
      expect(card).not.toHaveTextContent('Agente principal');
      expect(card).not.toHaveTextContent('Origem não identificada');
      expect(region()).not.toHaveTextContent('Divisão por origem');
    });

    it('flags the split as partial only for the group with a call cut at the step cap', async () => {
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
        items: [
          makeAgentCallGroup({ origin_split: makeOriginTotals({ partial_calls: 2 }) }),
          makeAgentCallGroup({ agent_id: 'a2', agent_name: 'Reviewer', origin_split: makeOriginTotals() }),
        ],
        origin_since: '2026-10-05T12:00:00Z',
      });
      render();
      const [capped, whole] = await screen.findAllByTestId('candidate');
      expect(within(capped!).getByText('parcial')).toBeInTheDocument();
      expect(within(whole!).queryByText('parcial')).not.toBeInTheDocument();
    });

    it('says since when the split exists when the period has unidentified calls, and "ainda sem dados" when none has it', async () => {
      const unidentified = makeOriginTotals({ unidentified: tokens(10), unidentified_calls: 1 });
      const spy = vi
        .spyOn(api, 'getAgentCallGroups')
        .mockResolvedValue({ items: [makeAgentCallGroup({ origin_split: unidentified })], origin_since: '2026-10-05T12:00:00Z' });
      const { unmount } = render();
      expect(await screen.findByText('Divisão por origem disponível desde 05/10/2026.')).toBeInTheDocument();
      unmount();
      spy.mockResolvedValue({ items: [makeAgentCallGroup({ origin_split: unidentified })], origin_since: null });
      render();
      expect(await screen.findByText('Divisão por origem: ainda sem dados.')).toBeInTheDocument();
      expect(region()).not.toHaveTextContent('disponível desde');
    });

    it('says nothing about since when every call of the period is identified', async () => {
      vi.spyOn(api, 'getAgentCallGroups').mockResolvedValue({
        items: [makeAgentCallGroup({ origin_split: makeOriginTotals() })],
        origin_since: '2026-10-05T12:00:00Z',
      });
      render();
      await screen.findByTestId('candidate');
      expect(region()).not.toHaveTextContent('Divisão por origem');
    });
  });
});
