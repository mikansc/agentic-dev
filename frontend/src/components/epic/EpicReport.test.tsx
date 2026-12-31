import { screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { api } from '../../services/api';
import { makeEpicSummary, makeMe } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { EpicReport, RunResult } from '../../types/api';
import { COLLAPSE_LINES, ReportView } from './EpicReport';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
  vi.spyOn(api, 'getMe').mockResolvedValue(makeMe());
});
afterEach(() => vi.restoreAllMocks());

function makeResult(overrides: Partial<RunResult> = {}): RunResult {
  return {
    agent_id: 'a1',
    agent_name: 'Analyst',
    scope: 'column',
    target: 'doing',
    target_name: 'Doing',
    step_index: 0,
    status: 'success',
    output: 'Final scope',
    error: null,
    warnings: [],
    skills_called: [],
    started_at: '2026-10-24T10:00:00Z',
    finished_at: '2026-10-24T10:01:00Z',
    effort: null,
    ...overrides,
  };
}

function makeReport(overrides: Partial<EpicReport> = {}): EpicReport {
  const epic = makeEpicSummary({
    title: 'Autenticação',
    status: 'completed',
    cards_total: 1,
    cards_done: 1,
    archived_at: '2026-10-24T12:00:00Z',
    archived_by: 'michael',
    archive_reason: 'Substituído pela SSO',
  });
  const event = {
    action: 'archive' as const,
    reason: 'Substituído pela SSO',
    actor: 'michael',
    status: 'completed',
    created_at: '2026-10-24T12:00:00Z',
  };
  return {
    epic,
    project: { id: 'p1', name: 'agentic-dev' },
    prd: '# Login\n\n- RF-01 Entrar com GitHub',
    technical_summary: 'Sessões via cookie.',
    decisions: [{ key: 'D1', title: 'Sessão em cookie', requirement_refs: ['RF-01'], cross_cutting: false }],
    archive: event,
    archive_history: [event],
    run_summary: [
      { scope: 'column', target: 'doing', target_name: 'Doing', total: 3, success: 1, failed: 2, cancelled: 0, skipped: 0, duration_seconds: 150 },
    ],
    cards: [
      {
        id: 'c1',
        title: 'Tela de login',
        column: 'production',
        status: 'success',
        branch_name: 'feature/login',
        commit_hash: 'abcdef1234',
        requirement_refs: ['RF-01'],
        decision_keys: ['D1'],
        archived_at: null,
        latest_runs: [makeResult({ output: 'Final scope' })],
      },
    ],
    ...overrides,
  };
}

describe('ReportView', () => {
  it('shows header, PRD, technical epic, run summary, tasks and archive history', () => {
    renderWithProviders(<ReportView report={makeReport()} />);

    expect(screen.getByRole('heading', { name: 'Autenticação' })).toBeInTheDocument();
    expect(screen.getAllByText('Substituído pela SSO').length).toBeGreaterThan(0);
    expect(screen.getByText('agentic-dev')).toBeInTheDocument();
    expect(screen.getAllByText('Concluído').length).toBeGreaterThan(0);
    expect(screen.getByText('RF-01 Entrar com GitHub')).toBeInTheDocument();
    expect(screen.getByText('Sessões via cookie.')).toBeInTheDocument();
    expect(screen.getByText(/Sessão em cookie/)).toBeInTheDocument();

    const summary = screen.getByRole('table', { name: 'Resumo de execuções' });
    expect(within(summary).getByText('Doing')).toBeInTheDocument();
    expect(within(summary).getByText('2 min 30 s')).toBeInTheDocument();

    const card = screen.getByRole('article', { name: 'Tarefa Tela de login' });
    expect(within(card).getByLabelText('Resposta de Analyst')).toHaveTextContent('Final scope');
    expect(within(card).getByText(/abcdef1/)).toBeInTheDocument();
    expect(getComputedStyle(within(card).getByText('feature/login')).fontFamily).toContain('JetBrains Mono');
    expect(getComputedStyle(within(card).getByText('abcdef1')).fontFamily).toContain('JetBrains Mono');
    expect(within(card).getByText('Atende: RF-01, D1')).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Histórico de arquivamento' })).toBeInTheDocument();
  });

  it('marks removed decisions with the removida seal, in the decision list and in the tasks that cite them', () => {
    const report = makeReport({
      decisions: [
        { key: 'D1', title: 'Sessão em cookie', requirement_refs: ['RF-01'], cross_cutting: false },
        { key: 'D2', title: 'Token em header', requirement_refs: [], cross_cutting: true, removed: true },
      ],
    });
    report.cards[0]!.decision_keys = ['D1', 'D2'];
    renderWithProviders(<ReportView report={report} />);

    const technical = screen.getByRole('region', { name: 'Épico técnico' });
    expect(within(technical).getAllByText('removida')).toHaveLength(1);
    expect(within(technical).getByText(/Token em header/).textContent).toContain('removida');
    expect(within(technical).getByText(/Sessão em cookie/).textContent).not.toContain('removida');
    const card = screen.getByRole('article', { name: 'Tarefa Tela de login' });
    expect(within(card).getByText('Atende: RF-01, D1, D2 (removida)')).toBeInTheDocument();
  });

  it('shows the snapshot effort on the run line and omits it when absent (D13)', () => {
    const report = makeReport();
    report.cards[0]!.latest_runs = [
      makeResult({ agent_name: 'Analyst', effort: 'xhigh' }),
      makeResult({ agent_name: 'Reviewer', target: 'review', target_name: 'Review', output: 'ok' }),
    ];
    renderWithProviders(<ReportView report={report} />);

    const analyst = screen.getByRole('article', { name: 'Última execução de Analyst' });
    expect(within(analyst).getByText('xhigh')).toBeInTheDocument();

    const reviewer = screen.getByRole('article', { name: 'Última execução de Reviewer' });
    expect(within(reviewer).queryByText('xhigh')).not.toBeInTheDocument();
    expect(screen.getAllByText('xhigh')).toHaveLength(1);
  });

  it('explains a run warning in Portuguese and keeps an unknown code as is (#541)', () => {
    const report = makeReport();
    report.cards[0]!.latest_runs = [
      makeResult({
        warnings: [
          { code: 'agent_status_invalid', detail: 'status desconhecido' },
          { code: 'codigo_antigo', detail: '' },
        ],
      }),
    ];
    renderWithProviders(<ReportView report={report} />);

    const run = screen.getByRole('article', { name: 'Última execução de Analyst' });
    expect(run).toHaveTextContent(/O bloco de status informado pelo agente é inválido.*\(status desconhecido\)/);
    expect(run).not.toHaveTextContent('agent_status_invalid');
    expect(run).toHaveTextContent('codigo_antigo');
  });

  it('has no editing controls', () => {
    renderWithProviders(<ReportView report={makeReport()} />);
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument();
    for (const name of [/aprovar/i, /avançar/i, /executar/i, /^arquivar$/i]) {
      expect(screen.queryByRole('button', { name })).not.toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: /imprimir/i })).toBeInTheDocument();
  });

  it('collapses long outputs until asked', async () => {
    const output = Array.from({ length: 100 }, (_, i) => `line ${i}`).join('\n');
    const report = makeReport();
    report.cards[0]!.latest_runs = [makeResult({ output })];
    renderWithProviders(<ReportView report={report} />);

    const pre = screen.getByLabelText('Resposta de Analyst');
    expect(output.split('\n').length).toBeGreaterThan(COLLAPSE_LINES);
    expect(pre).toHaveStyle({ maxHeight: '20em' });
    await user.click(screen.getByRole('button', { name: 'Mostrar tudo' }));
    expect(pre).toHaveStyle({ maxHeight: 'none' });
    expect(screen.queryByRole('button', { name: 'Mostrar tudo' })).not.toBeInTheDocument();
  });

  describe('copy PRD markdown', () => {
    const original = Object.getOwnPropertyDescriptor(navigator, 'clipboard');

    afterEach(() => {
      if (original) Object.defineProperty(navigator, 'clipboard', original);
      else delete (navigator as { clipboard?: unknown }).clipboard;
    });

    it('copies the exact PRD from the PRD section and stays out of print', async () => {
      const user = setupUser();
      // user-event installs its own clipboard stub on setup, so the mock goes in afterwards.
      const writeText = vi.fn().mockResolvedValue(undefined);
      Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
      const report = makeReport();
      renderWithProviders(<ReportView report={report} />);

      const section = screen.getByRole('region', { name: 'PRD' });
      const button = within(section).getByRole('button', { name: 'Copiar markdown do PRD' });
      expect(button.closest('[data-no-print]')).not.toBeNull();

      await user.click(button);
      expect(writeText).toHaveBeenCalledWith(report.prd);
      expect(await within(section).findByRole('status')).toHaveTextContent('Copiado!');
    });

    it('hides the copy button when there is no PRD', () => {
      renderWithProviders(<ReportView report={makeReport({ prd: '' })} />);
      expect(screen.queryByRole('button', { name: 'Copiar markdown do PRD' })).not.toBeInTheDocument();
      expect(screen.getByText('Sem PRD.')).toBeInTheDocument();
    });
  });

  describe('repositories section (v3)', () => {
    it('renders the repositories section, project-level planning row and card badge', () => {
      const baseCard = makeReport().cards[0]!;
      const report = makeReport({
        repositories: [
          {
            repository_id: 'repo-1',
            label: 'api',
            repo_url: 'https://github.com/acme/api',
            unlinked: false,
            feature_pr_url: 'https://github.com/acme/api/pull/7',
            feature_pr_state: 'open',
            prepare_status: 'done',
            cards_total: 2,
            cards_done: 1,
            usage: {
              cost_usd: 2.5,
              tokens: { input: 100, output: 100, cache_read: 0, cache_write: 0, total: 200 },
              runs: 2,
              no_data_runs: 0,
            },
          },
        ],
        project_level_usage: {
          cost_usd: 0.5,
          tokens: { input: 50, output: 50, cache_read: 0, cache_write: 0, total: 100 },
          runs: 1,
          no_data_runs: 0,
        },
        cards: [
          {
            ...baseCard,
            repository: { id: 'repo-1', label: 'api', repo_url: 'https://github.com/acme/api' },
          },
        ],
      });
      renderWithProviders(<ReportView report={report} />);
      const section = screen.getByRole('region', { name: 'Repositórios' });
      expect(within(section).getByText('api')).toBeInTheDocument();
      expect(within(section).getByText('Preparado')).toBeInTheDocument();
      expect(within(section).getByText('Aberto')).toBeInTheDocument();
      expect(within(section).getByText('1/2')).toBeInTheDocument();
      expect(within(section).getByText('Nível do projeto (planejamento)')).toBeInTheDocument();
      const tasks = screen.getByRole('region', { name: 'Tarefas' });
      expect(within(tasks).getByText('api')).toBeInTheDocument();
    });

    it('renders the repositories section when only project_level_usage is present', () => {
      renderWithProviders(
        <ReportView
          report={makeReport({
            repositories: [],
            project_level_usage: {
              cost_usd: 0.5,
              tokens: { input: 50, output: 50, cache_read: 0, cache_write: 0, total: 100 },
              runs: 1,
              no_data_runs: 0,
            },
          })}
        />,
      );
      const section = screen.getByRole('region', { name: 'Repositórios' });
      expect(within(section).getByText('Nível do projeto (planejamento)')).toBeInTheDocument();
      expect(within(section).getByText('100')).toBeInTheDocument();
    });

    it('omits the repositories section for v1/v2 snapshots', () => {
      renderWithProviders(<ReportView report={makeReport({ repositories: [], project_level_usage: null })} />);
      expect(screen.queryByRole('region', { name: 'Repositórios' })).not.toBeInTheDocument();
    });
  });
});
