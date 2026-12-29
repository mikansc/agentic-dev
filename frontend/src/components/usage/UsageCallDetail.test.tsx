import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeAgentCallDetail, makeAgentCallStep, makeOriginBucket, makeOriginSplit } from '../../test/usage';
import { renderWithProviders } from '../../test/utils';
import { UsageCallDetail } from './UsageCallDetail';

const render = () =>
  renderWithProviders(<UsageCallDetail projectId="p1" callId="c1" />, {
    route: '/projects/p1/settings/usage/calls/c1',
    path: '/projects/:projectId/settings/usage/calls/:callId',
  });

describe('UsageCallDetail', () => {
  afterEach(() => vi.restoreAllMocks());

  it('shows the steps in order with model, tokens, text_chars and tools (CA-03)', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({
        steps: [
          makeAgentCallStep({ position: 1, text_chars: 77, tools: [{ name: 'Read', target: 'src/app.ts' }] }),
          makeAgentCallStep({ position: 0, text_chars: 320, model: 'claude-sonnet-5-5' }),
        ],
      }),
    );
    render();
    const steps = await screen.findAllByTestId('call-step');
    expect(steps).toHaveLength(2);
    expect(steps[0]).toHaveTextContent('Passo 1');
    expect(steps[0]).toHaveTextContent('claude-sonnet-5-5');
    expect(steps[0]).toHaveTextContent('1 mil tokens');
    expect(steps[0]).toHaveTextContent('text_chars: 320');
    expect(steps[0]).toHaveTextContent('Bash git commit');
    expect(steps[1]).toHaveTextContent('Passo 2');
    expect(steps[1]).toHaveTextContent('text_chars: 77');
    expect(steps[1]).toHaveTextContent('Read src/app.ts');
    expect(api.getAgentCall).toHaveBeenCalledWith('p1', 'c1');
  });

  it('links the agent name in the title to its edit URL', async () => {
    const agentId = '3f1c2a54-8d6e-4b7a-9c10-2e5f6a7b8c9d';
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(makeAgentCallDetail({ agent_id: agentId }));
    render();
    const title = await screen.findByRole('heading', { level: 2 });
    expect(within(title).getByRole('link', { name: 'Editar agente Implementer' })).toHaveAttribute(
      'href',
      `/projects/p1/settings/agents?agent=${agentId}`,
    );
    expect(title).toHaveTextContent('Implementer v3');
  });

  it('keeps the agent name as text for platform calls', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(makeAgentCallDetail({ agent_id: null, agent_name: 'Plataforma' }));
    render();
    const title = await screen.findByRole('heading', { level: 2 });
    expect(title).toHaveTextContent('Plataforma');
    expect(within(title).queryByRole('link')).not.toBeInTheDocument();
  });

  it('labels each step with who made it, and an unknown origin as unidentified', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({
        steps: [
          makeAgentCallStep({ position: 0, origin: 'main' }),
          makeAgentCallStep({ position: 1, origin: 'subagent' }),
          makeAgentCallStep({ position: 2, origin: null }),
        ],
      }),
    );
    render();
    const steps = await screen.findAllByTestId('call-step');
    expect(within(steps[0]!).getByText('agente principal')).toBeInTheDocument();
    expect(within(steps[1]!).getByText('subagente')).toBeInTheDocument();
    expect(within(steps[2]!).getByText('origem não identificada')).toBeInTheDocument();
    expect(steps[2]).not.toHaveTextContent('agente principal');
  });

  it('shows an old call as unidentified and its zeroed step as "não informado pelo provedor", whatever the provider', async () => {
    const zero = { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 };
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({
        steps: [
          makeAgentCallStep({ position: 0, origin: null, model: 'gpt-5.1', tokens: zero, tokens_reported: false }),
          makeAgentCallStep({ position: 1, origin: null, model: 'gpt-5.1' }),
        ],
        // What the backend returns for an old call with steps: one unidentified bucket.
        origin_split: makeOriginSplit({
          reported: false,
          main: null,
          subagent: null,
          unidentified: makeOriginBucket(2, 1000),
        }),
      }),
    );
    render();
    const steps = await screen.findAllByTestId('call-step');
    steps.forEach((step) => expect(step).toHaveTextContent('origem não identificada'));
    expect(steps[0]).toHaveTextContent('gpt-5.1');
    expect(steps[0]).toHaveTextContent('não informado pelo provedor');
    expect(steps[0]).not.toHaveTextContent('0 tokens');
    expect(steps[1]).toHaveTextContent('1 mil tokens');
    expect(steps[1]).not.toHaveTextContent('não informado pelo provedor');
    const summary = screen.getByLabelText('Passos por origem');
    expect(within(summary).getAllByTestId('origin-line').map((line) => line.textContent)).toEqual([
      '2 passos de origem não identificada · 1 mil tokens',
    ]);
    expect(within(summary).getByText('1 passo sem tokens informados pelo provedor')).toBeInTheDocument();
  });

  it('marks only the steps with no counters as "não informado pelo provedor" and keeps the call total and cost', async () => {
    const zero = { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 };
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({
        steps: [
          makeAgentCallStep({ position: 0 }),
          makeAgentCallStep({ position: 1, tokens: zero, tokens_reported: false }),
        ],
      }),
    );
    render();
    const steps = await screen.findAllByTestId('call-step');
    expect(steps[0]).toHaveTextContent('1 mil tokens');
    expect(steps[0]).not.toHaveTextContent('não informado pelo provedor');
    expect(steps[1]).toHaveTextContent('não informado pelo provedor');
    expect(steps[1]).not.toHaveTextContent('0 tokens');
    expect(screen.getByTestId('call-cost')).toHaveTextContent('US$ 0,42');
    expect(screen.getByTestId('call-tokens')).toHaveTextContent(
      '4 mil (in 1 mil · out 1 mil · cache r 1 mil · cache w 1 mil)',
    );
  });

  it('shows only the summarized target of a command, never its arguments (CA-04)', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ steps: [makeAgentCallStep({ tools: [{ name: 'Bash', target: 'git commit' }] })] }),
    );
    render();
    const step = await screen.findByTestId('call-step');
    expect(within(step).getByText('Bash git commit')).toBeInTheDocument();
    expect(step).not.toHaveTextContent('-m');
  });

  it('shows the name of a tool with no target on its own', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ steps: [makeAgentCallStep({ tools: [{ name: 'Task', target: null }] })] }),
    );
    render();
    expect(await screen.findByText('Task')).toBeInTheDocument();
  });

  it('shows a call cancelled before the result with its steps, partial consumption and empty cost (CA-05)', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ state: 'partial', cost_usd: null, run_status: 'cancelled' }),
    );
    render();
    expect(await screen.findAllByTestId('call-step')).toHaveLength(2);
    expect(screen.getByText('consumo parcial')).toBeInTheDocument();
    expect(screen.getByTestId('call-cost')).toHaveTextContent('—');
    expect(screen.getByText(/interrompida antes do resultado final ou não há preço cadastrado/)).toHaveAttribute('role', 'status');
    expect(screen.getByText('Cancelada')).toBeInTheDocument();
  });

  it('shows a completed call without catalog pricing as partial consumption with tokens and empty cost (D11)', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ state: 'partial', cost_usd: null, run_status: 'success' }),
    );
    render();
    expect(await screen.findByText('consumo parcial')).toBeInTheDocument();
    expect(screen.getByTestId('call-cost')).toHaveTextContent('—');
    expect(screen.getByTestId('call-tokens')).toHaveTextContent('4 mil');
    expect(screen.getByText(/não há preço cadastrado para calcular o custo/)).toHaveAttribute('role', 'status');
    expect(screen.getByText('Sucesso')).toBeInTheDocument();
  });

  it('shows the totals and "sem detalhe por passo" for a call without steps (CA-06)', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ steps_reported: false, steps_count: null, steps: [] }),
    );
    render();
    expect(await screen.findByText('sem detalhe por passo')).toBeInTheDocument();
    expect(screen.getByTestId('call-cost')).toHaveTextContent('US$ 0,42');
    expect(screen.queryByTestId('call-step')).not.toBeInTheDocument();
  });

  it('marks a call with no consumption data', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({ state: 'none', cost_usd: null, steps_reported: false, steps: [], models: [] }),
    );
    render();
    expect(await screen.findByText('consumo sem dados')).toBeInTheDocument();
    expect(screen.getByText('Esta chamada não tem dados de consumo.')).toHaveAttribute('role', 'status');
  });

  it('shows the error when the call is not found', async () => {
    vi.spyOn(api, 'getAgentCall').mockRejectedValue(new Error('Chamada não encontrada'));
    render();
    expect(await screen.findByRole('alert')).toHaveTextContent('Chamada não encontrada');
    expect(screen.getByRole('link', { name: /Voltar para Consumo/ })).toHaveAttribute('href', '/projects/p1/settings/usage');
  });

  describe('summary by origin', () => {
    const lines = () => screen.getAllByTestId('origin-line').map((line) => line.textContent);

    it('shows the steps and tokens of each origin', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({
          origin_split: makeOriginSplit({ main: makeOriginBucket(7, 12000), subagent: makeOriginBucket(3, 4000) }),
        }),
      );
      render();
      await screen.findByLabelText('Passos por origem');
      expect(lines()).toEqual(['7 passos do agente principal · 12 mil tokens', '3 passos de subagentes · 4 mil tokens']);
    });

    it('shows "0 passos de subagentes" as real data for an updated runner without subagents', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(makeAgentCallDetail());
      render();
      await screen.findByLabelText('Passos por origem');
      expect(lines()[1]).toContain('0 passos de subagentes');
      expect(screen.queryByText(/origem não identificada/)).not.toBeInTheDocument();
    });

    it('shows one unidentified bucket, and no main or subagent line, when the origin is not known', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({
          origin_split: makeOriginSplit({
            reported: false,
            main: null,
            subagent: null,
            unidentified: makeOriginBucket(2, 8000),
          }),
        }),
      );
      render();
      await screen.findByLabelText('Passos por origem');
      expect(lines()).toEqual(['2 passos de origem não identificada · 8 mil tokens']);
      expect(screen.getByText(/podem não fechar com o total da chamada/)).toBeInTheDocument();
    });

    it('flags a split of a call that hit the step cap as partial, and only then', async () => {
      const spy = vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({ origin_split: makeOriginSplit({ partial: true }) }),
      );
      const view = render();
      expect(await screen.findByText(/Divisão parcial/)).toHaveAttribute('role', 'status');
      view.unmount();
      spy.mockResolvedValue(makeAgentCallDetail());
      render();
      await screen.findByLabelText('Passos por origem');
      expect(screen.queryByText(/Divisão parcial/)).not.toBeInTheDocument();
    });

    it('shows "não informado pelo provedor" for an origin whose steps have no counters', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({ origin_split: makeOriginSplit({ main: makeOriginBucket(2, 0) }) }),
      );
      render();
      await screen.findByLabelText('Passos por origem');
      expect(lines()[0]).toBe('2 passos do agente principal · não informado pelo provedor');
    });

    it('counts the steps without tokens, and says nothing when there is none', async () => {
      const zero = { input: 0, output: 0, cache_read: 0, cache_write: 0, total: 0 };
      const spy = vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({
          steps: [
            makeAgentCallStep({ position: 0, tokens: zero, tokens_reported: false }),
            makeAgentCallStep({ position: 1, tokens: zero, tokens_reported: false }),
            makeAgentCallStep({ position: 2 }),
          ],
        }),
      );
      const view = render();
      expect(await screen.findByText('2 passos sem tokens informados pelo provedor')).toBeInTheDocument();
      view.unmount();
      spy.mockResolvedValue(makeAgentCallDetail());
      render();
      await screen.findByLabelText('Passos por origem');
      expect(screen.queryByText(/sem tokens informados/)).not.toBeInTheDocument();
    });

    it('has no summary for a call without per-step detail', async () => {
      vi.spyOn(api, 'getAgentCall').mockResolvedValue(
        makeAgentCallDetail({ steps_reported: false, steps: [], origin_split: null }),
      );
      render();
      await screen.findByText('sem detalhe por passo');
      expect(screen.queryByLabelText('Passos por origem')).not.toBeInTheDocument();
    });
  });
});
