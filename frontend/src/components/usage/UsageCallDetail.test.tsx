import { screen, within } from '@testing-library/react';
import { api } from '../../services/api';
import { makeAgentCallDetail, makeAgentCallStep } from '../../test/usage';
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

  it('shows every step of an old call as unidentified, whatever the provider', async () => {
    vi.spyOn(api, 'getAgentCall').mockResolvedValue(
      makeAgentCallDetail({
        steps: [makeAgentCallStep({ position: 0, origin: null }), makeAgentCallStep({ position: 1, origin: null })],
        origin_split: null,
      }),
    );
    render();
    const steps = await screen.findAllByTestId('call-step');
    steps.forEach((step) => expect(step).toHaveTextContent('origem não identificada'));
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
    expect(screen.getByText('4 mil', { exact: false })).toBeInTheDocument();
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
    expect(screen.getByText(/interrompida antes do resultado/)).toHaveAttribute('role', 'status');
    expect(screen.getByText('Cancelada')).toBeInTheDocument();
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
});
