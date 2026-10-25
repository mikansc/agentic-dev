import { screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it } from 'vitest';
import { makeDelivery, renderWithProviders } from '../../test/utils';
import type { DeliveryReport, RunResult } from '../../types/api';
import { COLLAPSE_LINES, ReportView } from './DeliveryReport';

function makeResult(overrides: Partial<RunResult> = {}): RunResult {
  return {
    agent_id: 'a1',
    agent_name: 'Analyst',
    scope: 'phase',
    target: 'discovery',
    target_name: 'Discovery',
    step_index: 0,
    status: 'success',
    output: 'Final scope',
    error: null,
    warnings: [],
    skills_called: [],
    started_at: '2026-10-24T10:00:00Z',
    finished_at: '2026-10-24T10:01:00Z',
    ...overrides,
  };
}

function makeReport(overrides: Partial<DeliveryReport> = {}): DeliveryReport {
  const delivery = makeDelivery({
    title: 'Autenticação',
    phase: 'execution',
    phase_name: 'Execução',
    archived_at: '2026-10-24T12:00:00Z',
    archived_by: 'michael',
    archive_reason: 'Substituída pela SSO',
  });
  return {
    delivery,
    project: { id: 'p1', name: 'agentic-dev' },
    archive: { action: 'archive', reason: 'Substituída pela SSO', actor: 'michael', phase: 'execution', phase_name: 'Execução', created_at: '2026-10-24T12:00:00Z' },
    archive_history: [
      { action: 'archive', reason: 'Substituída pela SSO', actor: 'michael', phase: 'execution', phase_name: 'Execução', created_at: '2026-10-24T12:00:00Z' },
    ],
    stages: [
      { phase: 'discovery', name: 'Discovery', position: 0, status: 'approved', content: 'Escopo aprovado', artifacts: {}, latest_runs: [makeResult()] },
      { phase: 'technical_studies', name: 'Estudos Técnicos', position: 1, status: 'not_started', content: '', artifacts: {}, latest_runs: [] },
    ],
    run_summary: [
      { scope: 'phase', target: 'discovery', target_name: 'Discovery', total: 3, success: 1, failed: 2, cancelled: 0, skipped: 0, duration_seconds: 150 },
    ],
    cards: [
      {
        id: 'c1',
        title: 'Tela de login',
        column: 'production',
        status: 'success',
        branch_name: 'feature/login',
        commit_hash: 'abcdef1234',
        archived_at: null,
        latest_runs: [makeResult({ agent_name: 'Dev', scope: 'column', target: 'doing', target_name: 'doing', output: 'PR aberto' })],
      },
    ],
    ...overrides,
  };
}

describe('ReportView', () => {
  it('shows header, stages, run summary, tasks and archive history', () => {
    renderWithProviders(<ReportView report={makeReport()} />);

    expect(screen.getByRole('heading', { name: 'Autenticação' })).toBeInTheDocument();
    expect(screen.getAllByText('Substituída pela SSO').length).toBeGreaterThan(0);
    expect(screen.getByText('agentic-dev')).toBeInTheDocument();

    const discovery = screen.getByRole('article', { name: 'Etapa Discovery' });
    expect(within(discovery).getByText('Aprovada')).toBeInTheDocument();
    expect(within(discovery).getByLabelText('Resposta de Analyst')).toHaveTextContent('Final scope');
    expect(within(screen.getByRole('article', { name: 'Etapa Estudos Técnicos' })).getByText('Não iniciada')).toBeInTheDocument();

    const summary = screen.getByRole('table', { name: 'Resumo de execuções' });
    expect(within(summary).getByText('Discovery')).toBeInTheDocument();
    expect(within(summary).getByText('2 min 30 s')).toBeInTheDocument();

    const card = screen.getByRole('article', { name: 'Tarefa Tela de login' });
    expect(within(card).getByText('PR aberto')).toBeInTheDocument();
    expect(within(card).getByText(/abcdef1/)).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Histórico de arquivamento' })).toBeInTheDocument();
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
    report.stages[0]!.latest_runs = [makeResult({ output })];
    renderWithProviders(<ReportView report={report} />);

    const pre = screen.getByLabelText('Resposta de Analyst');
    expect(output.split('\n').length).toBeGreaterThan(COLLAPSE_LINES);
    expect(pre).toHaveStyle({ maxHeight: '20em' });
    await userEvent.click(screen.getByRole('button', { name: 'Mostrar tudo' }));
    expect(pre).toHaveStyle({ maxHeight: 'none' });
    expect(screen.queryByRole('button', { name: 'Mostrar tudo' })).not.toBeInTheDocument();
  });
});
