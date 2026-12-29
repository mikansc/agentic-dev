import { act, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { applyServerEvent, queryKeys } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeRun } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { AgentRunFallback, FallbackStatus, RunContextSummary, RunUsage } from '../../types/api';
import { AgentRunList, CardRuns } from './AgentRunList';
import { PrimaryAttemptSection } from './FallbackPresentation';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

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
    expect(within(steps[0]!).queryByTestId('run-output')).not.toBeInTheDocument();
    await user.click(within(steps[0]!).getByRole('button', { name: 'Resposta' }));
    expect(within(steps[0]!).getByTestId('run-output')).toHaveTextContent('Found 2 issues');
    await user.click(within(steps[0]!).getByRole('button', { name: 'Resposta' }));
    expect(within(steps[0]!).queryByTestId('run-output')).not.toBeInTheDocument();
    expect(within(steps[0]!).getByText('Skills chamadas: review, git')).toBeInTheDocument();
    expect(within(steps[0]!).getByRole('status')).toHaveTextContent(/alterações foram desfeitas.*Reverted: notes\.md/);
    expect(within(steps[1]!).getByText('Não executado')).toBeInTheDocument();
    expect(within(previous!).getByText('exit 1')).toBeInTheDocument();
  });

  it('shows the effort from the snapshot next to the step agent, and nothing when absent (D13)', () => {
    const runs = [
      makeRun({
        id: 'n1',
        job_id: 'new',
        step_index: 0,
        agent_snapshot: { ...makeRun().agent_snapshot, effort: 'high' },
      }),
      makeRun({
        id: 'n2',
        job_id: 'new',
        step_index: 1,
        agent_snapshot: { ...makeRun().agent_snapshot, name: 'Docs' },
      }),
    ];
    renderWithProviders(<AgentRunList runs={runs} />);

    const [latest] = screen.getAllByRole('region');
    const steps = within(latest!).getAllByRole('listitem');
    expect(within(steps[0]!).getByText('high')).toBeInTheDocument();
    expect(within(steps[1]!).queryByText('high')).not.toBeInTheDocument();
    expect(screen.getAllByText('high')).toHaveLength(1);
  });

  it('shows the board each job ran in, origin and destination (D8)', () => {
    const runs = [
      makeRun({ id: 'n1', job_id: 'new', board_id: 'b2', board_prefix: 'SPEC', board_name: 'Speckit' }),
      makeRun({ id: 'o1', job_id: 'old', board_id: 'b1', board_prefix: 'AD', board_name: 'Kanban - agentic-dev' }),
    ];
    renderWithProviders(<AgentRunList runs={runs} />);
    const [latest, previous] = screen.getAllByRole('region');
    expect(latest).toHaveTextContent('Quadro: SPEC · Speckit');
    expect(previous).toHaveTextContent('Quadro: AD · Kanban - agentic-dev');
  });

  it('shows no board label when the board was removed (D14)', async () => {
    renderWithProviders(
      <AgentRunList
        runs={[makeRun({ id: 'o1', board_id: null, board_prefix: null, board_name: null, status: 'success', output: 'ok' })]}
      />,
    );
    const [only] = screen.getAllByRole('region');
    expect(only).not.toHaveTextContent('Quadro:');
    await user.click(within(only!).getByRole('button', { name: 'Resposta' }));
    expect(within(only!).getByTestId('run-output')).toHaveTextContent('ok');
  });

  it('labels jobs restarted from a later step', () => {    renderWithProviders(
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

  it('labels an isolated job on the first step as an isolated execution (D15)', () => {
    renderWithProviders(
      <AgentRunList runs={[makeRun({ id: 'i1', job_id: 'isolated', step_index: 0, status: 'success', isolated: true })]} />,
    );
    const [latest] = screen.getAllByRole('region');
    expect(latest).toHaveTextContent('Execução mais recente · execução isolada do passo 1');
    expect(latest).not.toHaveTextContent('retomada');
  });

  it('labels an isolated job on a later step as isolated instead of a resume (D15)', () => {
    renderWithProviders(
      <AgentRunList
        runs={[
          makeRun({ id: 'i1', job_id: 'isolated', step_index: 1, status: 'running', isolated: true }),
          makeRun({ id: 'r2', job_id: 'restart', step_index: 2, status: 'success' }),
          makeRun({ id: 'r1', job_id: 'restart', step_index: 1, status: 'success' }),
        ]}
      />,
    );
    const [latest, previous] = screen.getAllByRole('region');
    expect(latest).toHaveTextContent('Execução mais recente · execução isolada do passo 2');
    expect(latest).not.toHaveTextContent('retomada');
    expect(previous).toHaveTextContent('Execução anterior · retomada a partir do passo 2');
  });

  it('explains denied permissions with the denied actions', () => {
    const warnings = [{ code: 'permission_denied', detail: 'Denied 1 action(s): Bash git push origin main' }];
    renderWithProviders(<AgentRunList runs={[makeRun({ status: 'failed', warnings })]} />);
    expect(screen.getByRole('status')).toHaveTextContent(
      /ações negadas por falta de permissão.*Denied 1 action\(s\): Bash git push origin main/,
    );
  });

  it('links only the historical agent name to the current registry and keeps the version as text (D9)', () => {
    const run = makeRun({ agent_id: '0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f', agent_snapshot: { ...makeRun().agent_snapshot, name: 'Nome Antigo', version: 7 } });
    renderWithProviders(<AgentRunList runs={[run]} projectId="p1" />, { route: '/' });
    const link = screen.getByRole('link', { name: 'Editar agente Nome Antigo' });
    expect(link).toHaveAttribute('href', '/projects/p1/settings/agents?agent=0b6f1d2e-3c4a-4b5d-8e9f-1a2b3c4d5e6f');
    expect(link).toHaveTextContent('Nome Antigo');
    expect(link).not.toHaveTextContent('v7');
    expect(screen.getByText('v7')).toBeInTheDocument();
  });

  it('shows a deleted agent (null agent_id) as plain text', () => {
    const run = makeRun({ agent_id: null, agent_snapshot: { ...makeRun().agent_snapshot, name: 'Removido' } });
    renderWithProviders(<AgentRunList runs={[run]} projectId="p1" />, { route: '/' });
    expect(screen.getByText('Removido')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: /Editar agente/ })).not.toBeInTheDocument();
  });

  it('explains that an old runner ignored the step effort (D10/D14)', () => {
    const run = makeRun({ status: 'success', warnings: [{ code: 'effort_ignored', detail: '' }] });
    renderWithProviders(<AgentRunList runs={[run]} />);
    expect(screen.getByRole('status')).toHaveTextContent(
      'O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI.',
    );
  });

  it('explains skill and tool flags warnings in Portuguese instead of the raw code', () => {
    const warnings = [
      { code: 'skill_not_found', detail: 'ghost' },
      { code: 'tool_flags_missing', detail: '' },
    ];
    renderWithProviders(<AgentRunList runs={[makeRun({ status: 'success', warnings })]} />);
    const [skill, flags] = screen.getAllByRole('status');
    expect(skill).toHaveTextContent(/skill do cadastro do agente não foi encontrada.*\(ghost\)/);
    expect(skill).not.toHaveTextContent('skill_not_found');
    expect(flags).toHaveTextContent(/comando personalizado do agente não tem \{tool_flags\}/);
    expect(flags).not.toHaveTextContent('tool_flags_missing');
  });

  it('still explains the truncated handoff warning of the run', () => {
    const run = makeRun({
      warnings: [{ code: 'handoff_truncated', detail: 'Handoff truncated from 100010 to 100000 characters' }],
    });
    renderWithProviders(<AgentRunList runs={[run]} />);
    expect(screen.getByText(/O handoff recebido era longo demais/)).toBeInTheDocument();
  });

  it('displays clear Portuguese labels for structured output recovery warnings', () => {
    const run = makeRun({
      status: 'success',
      warnings: [
        { code: 'handoff_retried', detail: 'Missing risks field' },
        { code: 'handoff_unparsed', detail: 'No <handoff> block found' },
        { code: 'handoff_normalized', detail: 'Normalized via gpt-4o-mini' },
        { code: 'envelope_normalized', detail: 'Normalized CardsEnvelope' },
      ],
    });
    renderWithProviders(<AgentRunList runs={[run]} />);
    const statuses = screen.getAllByRole('status');
    expect(statuses).toHaveLength(4);
    expect(statuses[0]).toHaveTextContent(
      /O bloco de handoff precisou ser corrigido em uma retomada somente leitura no runner\..*Missing risks field/,
    );
    expect(statuses[1]).toHaveTextContent(
      /O bloco de handoff não pôde ser lido diretamente no runner e foi encaminhado à plataforma\..*No <handoff> block found/,
    );
    expect(statuses[2]).toHaveTextContent(
      /O handoff foi normalizado automaticamente pela plataforma\..*Normalized via gpt-4o-mini/,
    );
    expect(statuses[3]).toHaveTextContent(
      /A saída estruturada foi normalizada automaticamente pela plataforma\..*Normalized CardsEnvelope/,
    );
  });

  it('explains in Portuguese that the system references were not collected', () => {
    const run = makeRun({
      status: 'success',
      warnings: [{ code: 'handoff_system_refs_failed', detail: 'git merge-base falhou' }],
    });
    renderWithProviders(<AgentRunList runs={[run]} />);
    expect(screen.getByRole('status')).toHaveTextContent(
      /Não foi possível levantar arquivos, commits e PR do card.*git merge-base falhou/,
    );
  });

  it('explains in Portuguese that the agent references were discarded, with the item and the reason', () => {
    const detail = "Referências do agente descartadas (arquivo inexistente ou não versionado; o problema persistiu após a nova tentativa): files[0]: 'x.py' não é um arquivo versionado deste repositório";
    const run = makeRun({
      status: 'success',
      warnings: [{ code: 'handoff_refs_discarded', detail, reason: 'existence' }],
    });
    renderWithProviders(<AgentRunList runs={[run]} />);
    expect(screen.getByRole('status')).toHaveTextContent(
      /As referências informadas pelo agente foram descartadas.*files\[0\]: 'x\.py' não é um arquivo versionado/,
    );
  });

  it('explains in Portuguese that long reference notes were cut', () => {
    const run = makeRun({
      status: 'success',
      warnings: [{ code: 'handoff_note_truncated', detail: 'Notas das referências acima de 200 caracteres foram cortadas em 200.' }],
    });
    renderWithProviders(<AgentRunList runs={[run]} />);
    expect(screen.getByRole('status')).toHaveTextContent(/Notas das referências do agente acima de 200 caracteres foram cortadas\./);
  });

  describe('delivered context (epic 04edd5a0, D9)', () => {
    const context: RunContextSummary = {
      consumed: [
        { handoff_id: 'h1', agent_name: 'Planner', agent_version: 3, seq: 2, column_key: 'todo' },
        { handoff_id: 'h2', agent_name: 'Designer', agent_version: 1, seq: 1, column_key: 'todo' },
      ],
      fields_report: {
        received: ['summary', 'extras.notes'],
        missing: ['decisions'],
        missing_unexpected: ['pending'],
        truncated: true,
      },
      warnings: [{ code: 'context_truncated', detail: 'Contexto acima do teto: 2 itens cortados' }],
      total_chars: 1234,
      recorded_at: '2026-10-24T10:00:00Z',
    };

    it('shows origins with versions, fields, size and warnings, replacing the old chained input blocks', () => {
      const run = makeRun({
        status: 'success',
        output: 'ok',
        chained_input: 'from A',
        consumed_handoff: { id: 'h1', column_key: 'doing', version: 2 },
        context,
      });
      renderWithProviders(<AgentRunList runs={[run]} />);
      expect(screen.getByTestId('run-context-origins')).toHaveTextContent('Planner (v3), Designer (v1)');
      expect(screen.getByTestId('run-context-fields')).toHaveTextContent(
        'Campos recebidos: resumo, notes · ausentes esperados: decisões · ausentes não esperados: pendências · cortados: sim',
      );
      expect(screen.getByTestId('run-context-chars')).toHaveTextContent('Tamanho total: 1234 caracteres');
      expect(screen.getByText('Contexto acima do teto: 2 itens cortados')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: /entrada recebida do passo anterior/i })).not.toBeInTheDocument();
      expect(screen.queryByTestId('consumed-handoff')).not.toBeInTheDocument();
      expect(screen.queryByText(/from A/)).not.toBeInTheDocument();
    });

    it('loads the exact text only when expanded', async () => {
      const spy = vi.spyOn(api, 'getCardRunContext').mockResolvedValue({ ...context, context_text: '## Resumo\nTexto exato' });
      renderWithProviders(<AgentRunList runs={[makeRun({ id: 'r1', card_id: 'card-1', context })]} />);
      expect(spy).not.toHaveBeenCalled();
      await user.click(screen.getByRole('button', { name: 'Texto do contexto' }));
      expect(await screen.findByTestId('run-context-text')).toHaveTextContent(/## Resumo\s+Texto exato/);
      expect(spy).toHaveBeenCalledWith('card-1', 'r1');
    });

    it('says there is no record for a card run without context, and shows nothing for an epic run', () => {
      const runs = [
        makeRun({ id: 'old', job_id: 'a', card_id: 'card-1', context: null }),
        makeRun({ id: 'epic', job_id: 'b', card_id: null, epic_id: 'e1', scope: 'card_generation', context: null }),
      ];
      renderWithProviders(<AgentRunList runs={runs} />);
      expect(screen.getAllByTestId('run-context-missing')).toHaveLength(1);
      expect(screen.getByText('sem registro do contexto')).toBeInTheDocument();
    });
  });

  it('updates live from AGENT_RUN_UPDATED events', async () => {
    // The event also refetches (the run has no context yet), so the server answers with the finished run afterwards.
    vi.spyOn(api, 'getCardRuns')
      .mockResolvedValueOnce([makeRun({ status: 'running' })])
      .mockResolvedValue([makeRun({ status: 'success', output: 'Done!' })]);
    const { client } = renderWithProviders(<CardRuns cardId="card-1" />);
    expect(await screen.findByText('Executando')).toBeInTheDocument();

    act(() =>
      applyServerEvent(client, 'p1', { type: 'AGENT_RUN_UPDATED', run: makeRun({ status: 'success', output: 'Done!' }) }),
    );
    expect(await screen.findByText('Concluído')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Resposta' }));
    expect(screen.getByTestId('run-output')).toHaveTextContent('Done!');
    expect(screen.getByText('Concluído')).toBeInTheDocument();
  });

  describe('usage (feature 020)', () => {
    const usage = (overrides: Partial<RunUsage> = {}): RunUsage => ({
      state: 'complete',
      input_tokens: 1000,
      output_tokens: 2000,
      cache_read_tokens: 6000,
      cache_write_tokens: 800,
      cost_usd: 0.4213,
      duration_ms: 1000,
      num_turns: 3,
      models: [{ model: 'claude-opus-5-5', input_tokens: 1000, output_tokens: 2000, cache_read_tokens: 6000, cache_write_tokens: 800, cost_usd: 0.4213 }],
      ...overrides,
    });

    it("shows each run's usage and the card total, including earlier jobs", () => {
      const runs = [
        makeRun({ id: 'n1', job_id: 'new', status: 'success', usage: usage() }),
        makeRun({ id: 'n2', job_id: 'new', step_index: 1, status: 'cancelled', usage: usage({ state: 'partial', cost_usd: null }) }),
        makeRun({ id: 'n3', job_id: 'new', step_index: 2, status: 'success', usage: usage({ state: 'none', input_tokens: 0, output_tokens: 0, cache_read_tokens: 0, cache_write_tokens: 0, cost_usd: null }) }),
        makeRun({ id: 'o1', job_id: 'old', status: 'failed', usage: usage({ cost_usd: 0.1 }) }),
        makeRun({ id: 'o2', job_id: 'old', step_index: 1, status: 'skipped', usage: null }),
      ];
      renderWithProviders(<AgentRunList runs={runs} showUsage />);
      const first = screen.getAllByTestId('run-usage')[0]!;
      expect(first).toHaveTextContent('US$ 0,42 · 9,8 mil tokens');
      expect(first).toHaveAttribute('title', expect.stringContaining('cache read 6000'));
      expect(first).toHaveAttribute('title', expect.stringContaining('claude-opus-5-5'));
      expect(screen.getByText('consumo parcial')).toBeInTheDocument();
      expect(screen.getByText('sem dados de uso')).toBeInTheDocument();
      expect(screen.getAllByTestId('run-usage')).toHaveLength(4);
      const total = screen.getByTestId('card-usage-total');
      expect(total).toHaveTextContent('Total do card: US$ 0,52 · 29,4 mil tokens');
      expect(total).toHaveTextContent('inclui consumo parcial');
    });

    it('links each run with a recorded call to its detail, under the properties of the project (CA-07)', () => {
      const runs = [
        makeRun({ id: 'n1', job_id: 'new', status: 'success', usage: usage(), usage_record_id: 'call-1' }),
        makeRun({ id: 'n2', job_id: 'new', step_index: 1, status: 'success', usage: usage(), usage_record_id: 'call-2' }),
        makeRun({ id: 'n3', job_id: 'new', step_index: 2, status: 'pending', usage: null, usage_record_id: null }),
      ];
      renderWithProviders(<AgentRunList runs={runs} showUsage projectId="p1" />, { route: '/projects/p1/board' });
      const links = screen.getAllByRole('link', { name: 'Ver chamada em Consumo' });
      expect(links.map((l) => l.getAttribute('href'))).toEqual([
        '/projects/p1/settings/usage/calls/call-1',
        '/projects/p1/settings/usage/calls/call-2',
      ]);
    });

    it('opens the call detail of the run when the link is followed (CA-07)', async () => {
      const runs = [makeRun({ status: 'success', usage: usage(), usage_record_id: 'call-9' })];
      renderWithProviders(<AgentRunList runs={runs} showUsage projectId="p1" />, { route: '/projects/p1/board' });
      await user.click(screen.getByRole('link', { name: 'Ver chamada em Consumo' }));
      expect(screen.getByTestId('location')).toHaveTextContent('/projects/p1/settings/usage/calls/call-9');
    });

    it('has no link without a project or without usage shown', () => {
      const runs = [makeRun({ status: 'success', usage: usage(), usage_record_id: 'call-1' })];
      const { unmount } = renderWithProviders(<AgentRunList runs={runs} showUsage />, { route: '/' });
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
      unmount();
      renderWithProviders(<AgentRunList runs={runs} projectId="p1" />, { route: '/' });
      expect(screen.queryByRole('link')).not.toBeInTheDocument();
    });

    it('stays hidden unless asked', () => {
      renderWithProviders(<AgentRunList runs={[makeRun({ status: 'success', usage: usage() })]} />);
      expect(screen.queryByTestId('run-usage')).not.toBeInTheDocument();
      expect(screen.queryByTestId('card-usage-total')).not.toBeInTheDocument();
    });
  });

  describe('fallback (epic f80aaa16, D8/D10/D11/D12/D13)', () => {
    const sampleUsage = (costUsd: number, inputTokens: number): RunUsage => ({
      state: 'complete',
      input_tokens: inputTokens,
      output_tokens: 0,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      cost_usd: costUsd,
      duration_ms: 1000,
      num_turns: 1,
      models: [],
    });

    const baseFallback = (overrides: Partial<AgentRunFallback> = {}): AgentRunFallback => ({
      status: 'success',
      reason_code: 'quota_or_rate_limit',
      reason_summary: 'Cota diária atingida.',
      model: 'gpt-5',
      title: 'GPT-5',
      harness: 'codex',
      primary_model: 'claude-sonnet-4',
      primary_harness: 'claude',
      primary_error: 'rate limit exceeded',
      primary_logs_available: true,
      primary_logs_truncated: false,
      ...overrides,
    });

    it.each<{ status: FallbackStatus; role: 'status' | 'alert'; color: string; text: RegExp }>([
      {
        status: 'success',
        role: 'status',
        color: '#e3a940',
        text: /claude-sonnet-4.*Cota diária atingida.*Executado com fallback para GPT-5/,
      },
      {
        status: 'failed',
        role: 'alert',
        color: '#ef5f5f',
        text: /claude-sonnet-4.*Cota diária atingida.*fallback para GPT-5 também falhou/,
      },
      {
        status: 'cancelled',
        role: 'alert',
        color: '#ef5f5f',
        text: /claude-sonnet-4.*Cota diária atingida.*fallback para GPT-5 foi cancelada/,
      },
      {
        status: 'unavailable_harness',
        role: 'alert',
        color: '#ef5f5f',
        text: /claude-sonnet-4.*Cota diária atingida.*ferramenta não instalada/,
      },
      {
        status: 'profile_unavailable',
        role: 'alert',
        color: '#ef5f5f',
        text: /claude-sonnet-4.*Cota diária atingida.*perfil do provedor inacessível/,
      },
      {
        status: 'outdated_runner',
        role: 'alert',
        color: '#ef5f5f',
        text: /claude-sonnet-4.*Cota diária atingida.*runner está desatualizado/,
      },
    ])('renders the PT-BR notice with correct tone and role for status $status', ({ status, role, color, text }) => {
      renderWithProviders(
        <AgentRunList
          runs={[makeRun({ status: status === 'success' ? 'success' : 'failed', fallback: baseFallback({ status }) })]}
        />,
      );
      const notice = screen.getByTestId('fallback-notice');
      expect(notice).toHaveAttribute('data-fallback-status', status);
      expect(screen.getByRole(role)).toBe(notice);
      expect(notice).toHaveStyle({ color });
      expect(notice).toHaveTextContent(text);
      expect(notice).not.toHaveTextContent('.).');
    });

    it('strips trailing periods from backend reason_summary labels without duplicating punctuation', () => {
      renderWithProviders(
        <AgentRunList
          runs={[
            makeRun({
              status: 'success',
              fallback: baseFallback({
                reason_summary: 'Limite de uso ou cota esgotada no provedor.',
              }),
            }),
          ]}
        />,
      );
      expect(screen.getByTestId('fallback-notice')).toHaveTextContent(
        'Modelo principal (claude-sonnet-4) falhou (Limite de uso ou cota esgotada no provedor). Executado com fallback para GPT-5.',
      );
    });

    it('falls back to "modelo padrão da ferramenta" when primary_model is null', () => {
      renderWithProviders(
        <AgentRunList
          runs={[
            makeRun({
              status: 'success',
              fallback: baseFallback({ primary_model: null, reason_summary: null }),
            }),
          ]}
        />,
      );
      const notice = screen.getByTestId('fallback-notice');
      expect(notice).toHaveTextContent('modelo padrão da ferramenta');
      expect(notice).toHaveTextContent('Limite de uso ou cota esgotada no provedor');
    });

    it('loads primary logs lazily only when "Tentativa principal (falhou)" is expanded', async () => {
      const spy = vi
        .spyOn(api, 'getCardRunFallbackLogs')
        .mockResolvedValue({ logs: 'STDERR: 429 Too Many Requests', truncated: true });

      const run = makeRun({
        id: 'run-fb',
        card_id: 'card-fb',
        status: 'success',
        usage: sampleUsage(0.3, 1000),
        usage_record_id: 'call-fb',
        fallback: baseFallback({
          primary_usage: sampleUsage(0.2, 2000),
          primary_usage_record_id: 'call-primary',
          primary_logs_available: true,
        }),
      });
      renderWithProviders(<AgentRunList runs={[run]} showUsage projectId="p1" />, { route: '/projects/p1/board' });

      expect(spy).not.toHaveBeenCalled();
      expect(screen.queryByTestId('fallback-primary-details')).not.toBeInTheDocument();

      await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/i }));

      expect(spy).toHaveBeenCalledTimes(1);
      expect(spy).toHaveBeenCalledWith('card-fb', 'run-fb');
      expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('STDERR: 429 Too Many Requests');
      expect(screen.getByText('Logs truncados nos últimos 256 KB.')).toBeInTheDocument();

      const details = screen.getByTestId('fallback-primary-details');
      expect(within(details).getByTestId('run-usage')).toHaveTextContent('US$ 0,20 · 2 mil tokens');
      expect(within(details).getByRole('link', { name: 'Ver chamada em Consumo' })).toHaveAttribute(
        'href',
        '/projects/p1/settings/usage/calls/call-primary',
      );
    });

    it('does not fetch logs when primary_logs_available is false', async () => {
      const spy = vi.spyOn(api, 'getCardRunFallbackLogs');
      const run = makeRun({
        id: 'run-no-logs',
        card_id: 'card-1',
        status: 'success',
        fallback: baseFallback({ primary_logs_available: false }),
      });
      renderWithProviders(<AgentRunList runs={[run]} />);

      await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/i }));
      expect(spy).not.toHaveBeenCalled();
      expect(screen.getByText('Logs da tentativa principal não estão disponíveis.')).toBeInTheDocument();
    });

    it('shows an accessible alert with retry when loading fallback logs fails', async () => {
      let resolveRetry!: (value: { logs: string; truncated: boolean }) => void;
      const retryPromise = new Promise<{ logs: string; truncated: boolean }>((resolve) => {
        resolveRetry = resolve;
      });
      const spy = vi
        .spyOn(api, 'getCardRunFallbackLogs')
        .mockRejectedValueOnce(new Error('Falha ao ler logs'))
        .mockReturnValueOnce(retryPromise);
      const run = makeRun({
        id: 'run-err',
        card_id: 'card-1',
        status: 'success',
        fallback: baseFallback({ primary_logs_available: true }),
      });
      renderWithProviders(<AgentRunList runs={[run]} />);

      await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/i }));
      const alert = await screen.findByRole('alert');
      expect(alert).toHaveTextContent('Falha ao ler logs');

      const retry = within(alert).getByRole('button', { name: 'Tentar novamente' });
      await user.click(retry);
      expect(await screen.findByText('Carregando logs da tentativa principal…')).toBeInTheDocument();
      expect(screen.queryByRole('button', { name: 'Tentar novamente' })).not.toBeInTheDocument();
      expect(spy).toHaveBeenCalledTimes(2);
      expect(spy).toHaveBeenLastCalledWith('card-1', 'run-err');

      act(() => resolveRetry({ logs: 'STDERR: recovered', truncated: false }));
      expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('STDERR: recovered');
    });

    it('sums both attempts in CardUsageTotal when fallback ran its own distinct call', () => {
      const run = makeRun({
        id: 'run-both',
        status: 'success',
        usage: sampleUsage(0.3, 1000),
        usage_record_id: 'call-2',
        fallback: baseFallback({
          status: 'success',
          primary_usage: sampleUsage(0.2, 2000),
          primary_usage_record_id: 'call-1',
        }),
      });
      renderWithProviders(<AgentRunList runs={[run]} showUsage />);
      expect(screen.getByTestId('card-usage-total')).toHaveTextContent('Total do card: US$ 0,50 · 3 mil tokens');
    });

    it('deduplicates primary_usage when usage_record_id matches primary_usage_record_id', () => {
      const run = makeRun({
        id: 'run-dup',
        status: 'failed',
        usage: sampleUsage(0.25, 1500),
        usage_record_id: 'same-call',
        fallback: baseFallback({
          status: 'failed',
          primary_usage: sampleUsage(0.25, 1500),
          primary_usage_record_id: 'same-call',
        }),
      });
      renderWithProviders(<AgentRunList runs={[run]} showUsage />);
      expect(screen.getByTestId('card-usage-total')).toHaveTextContent('Total do card: US$ 0,25 · 1,5 mil tokens');
    });

    it.each<FallbackStatus>(['unavailable_harness', 'profile_unavailable', 'outdated_runner'])(
      'deduplicates primary_usage when status is %s (no second attempt ran)',
      (status) => {
        const run = makeRun({
          id: `run-${status}`,
          status: 'failed',
          usage: sampleUsage(0.25, 1500),
          usage_record_id: 'call-1',
          fallback: baseFallback({
            status,
            primary_usage: sampleUsage(0.25, 1500),
            primary_usage_record_id: 'call-other',
          }),
        });
        renderWithProviders(<AgentRunList runs={[run]} showUsage />);
        expect(screen.getByTestId('card-usage-total')).toHaveTextContent('Total do card: US$ 0,25 · 1,5 mil tokens');
      },
    );
  });
});

describe('PrimaryAttemptSection (shared fallback presentation, epic 3d2a411e, D7)', () => {
  const fallback: AgentRunFallback = {
    status: 'success',
    model: 'gpt-5',
    title: 'GPT-5',
    primary_model: 'claude-sonnet-4',
    primary_error: 'rate limit exceeded',
    primary_logs_available: true,
    primary_usage_record_id: 'call-primary',
    primary_usage: {
      state: 'complete',
      input_tokens: 2000,
      output_tokens: 0,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
      cost_usd: 0.2,
      duration_ms: 1000,
      num_turns: 1,
      models: [],
    },
  };

  it('reads the logs only after expanding, through the loader the caller injects', async () => {
    const user = setupUser();
    const load = vi.fn().mockResolvedValue({ logs: 'epic primary log', truncated: false });
    renderWithProviders(
      <PrimaryAttemptSection
        fallback={fallback}
        showUsage
        projectId="p1"
        logs={{ queryKey: queryKeys.epicRunFallbackLogs('p1', 'e1', 'run-1'), load }}
      />,
      { route: '/projects/p1/epics/e1' },
    );
    expect(load).not.toHaveBeenCalled();

    await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/i }));

    expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('epic primary log');
    expect(load).toHaveBeenCalledTimes(1);
    const details = screen.getByTestId('fallback-primary-details');
    expect(within(details).getByText('rate limit exceeded')).toBeInTheDocument();
    expect(within(details).getByRole('link', { name: 'Ver chamada em Consumo' })).toHaveAttribute(
      'href',
      '/projects/p1/settings/usage/calls/call-primary',
    );
  });

  it('says the logs are unavailable when the caller has no loader', async () => {
    const user = setupUser();
    renderWithProviders(<PrimaryAttemptSection fallback={fallback} showUsage={false} />);
    await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/i }));
    expect(screen.getByText('Logs da tentativa principal não estão disponíveis.')).toBeInTheDocument();
  });
});
