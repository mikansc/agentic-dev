import { act, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { epicLogKey, logStore } from '../../hooks/logStore';
import { applyServerEvent } from '../../hooks/useWebSocket';
import { api } from '../../services/api';
import { makeBoard, makeCard, makeEpic, makeEpicRepository, makeRun } from '../../test/factories';
import { renderWithProviders, setupUser } from '../../test/utils';
import type { AgentRunFallback, Epic } from '../../types/api';
import { TasksTab } from './TasksTab';

let user: ReturnType<typeof setupUser>;

beforeEach(() => {
  user = setupUser();
});

beforeEach(() => {
  vi.spyOn(api, 'getEpicProgress').mockResolvedValue({ total: 0, done: 0, by_column: [], by_repository: [] });
  vi.spyOn(api, 'listBoards').mockResolvedValue([makeBoard()]);
  vi.spyOn(api, 'getEpicCardGenerationRun').mockResolvedValue(null);
});

afterEach(() => {
  vi.restoreAllMocks();
  logStore.clear(epicLogKey('e1'));
});

const render = (epic: Epic) => renderWithProviders(<TasksTab epic={epic} />, { route: '/' });

describe('TasksTab preparation (feature 029, US4)', () => {
  it('shows the preparation steps and the live job log', async () => {
    render(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'running' }));
    const steps = screen.getAllByRole('listitem');
    expect(steps.map((s) => s.textContent?.trim())).toEqual(['Criando branch e ADRs', 'Gerando cards']);
    expect(steps[0]).toHaveAttribute('aria-current', 'step');
    act(() => logStore.append(epicLogKey('e1'), { stream: 'stdout', chunk: 'git push origin epic/1a2b' }));
    expect(await screen.findByText('git push origin epic/1a2b')).toBeInTheDocument();
  });

  it('moves to the card generation step', () => {
    render(makeEpic({ status: 'preparing', job_action: 'generate_cards', job_state: 'queued' }));
    expect(screen.getByText('Gerando cards').closest('li')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByText('Criando branch e ADRs').closest('li')).toHaveAttribute('data-state', 'done');
    expect(screen.getByText('Aguardando vaga ou o runner de quem aprovou o épico…')).toBeInTheDocument();
  });

  it('explains a preparation waiting for the clone (epic 3a00a718, RF-05)', () => {
    render(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'waiting_clone' }));
    expect(screen.getByText('Aguardando o clone do projeto…')).toBeInTheDocument();
    expect(screen.queryByText('Aguardando vaga ou o runner de quem aprovou o épico…')).not.toBeInTheDocument();
  });

  it('shows the ADR update of a re-approval', () => {
    render(makeEpic({ status: 'preparing', job_action: 'update_adrs', job_state: 'running' }));
    expect(screen.getByText('Atualizando ADRs')).toBeInTheDocument();
    expect(screen.queryByText('Gerando cards')).not.toBeInTheDocument();
  });

  it('explains a failed preparation and retries it', async () => {
    const retry = vi
      .spyOn(api, 'retryEpicPreparation')
      .mockResolvedValue(makeEpic({ status: 'preparing', job_action: 'prepare', job_state: 'queued' }));
    render(makeEpic({ status: 'prepare_failed', prepare_error: 'gh: permission denied' }));
    expect(screen.getByText('Falha na preparação')).toBeInTheDocument();
    expect(screen.getByRole('alert')).toHaveTextContent('gh: permission denied');
    await user.click(screen.getByRole('button', { name: /Tentar de novo/ }));
    expect(retry).toHaveBeenCalledWith('p1', 'e1');
  });

  it('offers cards for the changes of a re-approval', async () => {
    const generate = vi.spyOn(api, 'generateEpicCards').mockResolvedValue(makeEpic({ status: 'preparing' }));
    render(makeEpic({ status: 'executing', approved_revision: 3, cards_generated_revision: 2 }));
    await user.click(screen.getByRole('button', { name: /Gerar cards para as mudanças/ }));
    expect(generate).toHaveBeenCalledWith('p1', 'e1');
  });

  it.each([
    ['complement_open', 'rodada técnica complementar aberta'],
    ['pending_confirmation', 'aguardando confirmação'],
  ] as const)('disables the epic actions with the reason when %s', async (flag, reason) => {
    const retry = vi.spyOn(api, 'retryEpicPreparation');
    const generate = vi.spyOn(api, 'generateEpicCards');
    const failed = render(makeEpic({ status: 'prepare_failed', prepare_error: 'x', [flag]: true }));
    const retryButton = screen.getByRole('button', { name: /Tentar de novo/ });
    expect(retryButton).toBeDisabled();
    expect(retryButton).toHaveAttribute('title', expect.stringContaining(reason));
    expect(screen.getByTestId('complement-block-reason')).toHaveTextContent(reason);
    await user.click(retryButton);
    failed.unmount();

    render(makeEpic({ status: 'executing', approved_revision: 3, cards_generated_revision: 2, [flag]: true }));
    const generateButton = screen.getByRole('button', { name: /Gerar cards para as mudanças/ });
    expect(generateButton).toBeDisabled();
    expect(generateButton).toHaveAttribute('title', expect.stringContaining(reason));
    await user.click(generateButton);
    expect(retry).not.toHaveBeenCalled();
    expect(generate).not.toHaveBeenCalled();
  });

  it('shows nothing extra once the cards are up to date', () => {
    render(makeEpic({ status: 'executing', approved_revision: 2, cards_generated_revision: 2 }));
    expect(screen.queryByRole('button', { name: /Gerar cards/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Preparação do épico')).not.toBeInTheDocument();
  });
});

describe('TasksTab board resolution and child-only progress (D7)', () => {
  it('resolves the Kanban link in planning from the controller card while showing zero child progress', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b1', is_default: true, prefix: 'DEF', name: 'Principal' }),
      makeBoard({ id: 'b2', is_default: false, prefix: 'SPEC', name: 'Specs' }),
    ]);
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({ total: 0, done: 0, by_column: [], by_repository: [] });

    render(
      makeEpic({
        status: 'planning',
        target_board_id: 'b2',
        cards: [makeCard({ id: 'ctrl', type: 'epic', board_id: 'b2', column: 'backlog' })],
      }),
    );

    const link = await screen.findByRole('link', { name: /Abrir no Kanban/ });
    expect(link).toHaveAttribute('href', '/projects/p1/board?board=SPEC&epic=e1');
    expect(
      await screen.findByText('Os cards deste épico aparecem aqui assim que forem criados no Kanban, vinculados ao épico.'),
    ).toBeInTheDocument();
    expect(screen.queryByRole('table', { name: 'Cards por coluna' })).not.toBeInTheDocument();
  });

  it('displays only child progress counts and columns while keeping the controller card board link', async () => {
    vi.spyOn(api, 'listBoards').mockResolvedValue([
      makeBoard({ id: 'b2', is_default: false, prefix: 'SPEC', name: 'Specs' }),
    ]);
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({
      total: 2,
      done: 1,
      by_column: [{ board_id: 'b2', board_name: 'Specs', column: 'doing', column_name: 'Doing', count: 1 }],
      by_repository: [],
    });

    render(
      makeEpic({
        status: 'executing',
        target_board_id: 'b2',
        cards: [
          makeCard({ id: 'ctrl', type: 'epic', board_id: 'b2', column: 'backlog' }),
          makeCard({ id: 'c1', type: 'task', board_id: 'b2', column: 'doing' }),
        ],
      }),
    );

    expect(await screen.findByRole('progressbar', { name: '1 de 2 cards concluídos' })).toBeInTheDocument();
    expect(screen.getByRole('table', { name: 'Cards por coluna' })).toHaveTextContent('SpecsDoing1');
    expect(screen.getByRole('link', { name: /Abrir no Kanban/ })).toHaveAttribute('href', '/projects/p1/board?board=SPEC&epic=e1');
  });
});

describe('TasksTab per repository (epic 1e9a218d, D12, D20)', () => {
  const api_ = makeEpicRepository({ label: 'api' });
  const web = makeEpicRepository({ repository_id: 'r2', label: 'web', repo_url: 'https://github.com/acme/web' });

  it('shows one step per repository, then the card generation', () => {
    render(
      makeEpic({
        status: 'preparing',
        job_action: 'prepare',
        job_state: 'running',
        job_repository_id: 'r2',
        repositories: [
          { ...api_, status: 'done', has_branch: true },
          { ...web, status: 'running' },
        ],
      }),
    );
    const steps = screen.getAllByRole('listitem');
    expect(steps.map((s) => s.textContent?.trim())).toEqual([
      'api: criando branch e ADRs',
      'web: criando branch e ADRs',
      'Gerando cards',
    ]);
    expect(steps.map((s) => s.getAttribute('data-state'))).toEqual(['done', 'current', 'todo']);
  });

  it('names the repository whose clone the job waits for', () => {
    render(
      makeEpic({
        status: 'preparing',
        job_action: 'update_adrs',
        job_state: 'waiting_clone',
        job_repository_id: 'r2',
        cards_generated_revision: 1,
        repositories: [
          { ...api_, status: 'done', action: 'update_adrs', has_branch: true },
          { ...web, status: 'pending', action: 'update_adrs', has_branch: true },
        ],
      }),
    );
    expect(screen.getByText('Aguardando o clone de web…')).toBeInTheDocument();
    expect(screen.getByText('web: atualizando ADRs').closest('li')).toHaveAttribute('aria-current', 'step');
    expect(screen.queryByText('Gerando cards')).not.toBeInTheDocument();
  });

  it('names the failed repository, keeps the done ones and retries', async () => {
    const retry = vi.spyOn(api, 'retryEpicPreparation').mockResolvedValue(makeEpic({ status: 'preparing' }));
    render(
      makeEpic({
        status: 'prepare_failed',
        job_action: 'prepare',
        job_repository_id: 'r2',
        prepare_error: 'Falha ao preparar web: git push recusado',
        repositories: [
          { ...api_, status: 'done', has_branch: true },
          { ...web, status: 'failed', error: 'git push recusado', failures: 1 },
        ],
      }),
    );
    expect(screen.getByRole('alert')).toHaveTextContent('Falha ao preparar web: git push recusado');
    expect(screen.getByText('web: criando branch e ADRs').closest('li')).toHaveAttribute('data-state', 'failed');
    expect(screen.getByText('api: criando branch e ADRs').closest('li')).toHaveAttribute('data-state', 'done');
    expect(screen.getByText('Os repositórios concluídos não são preparados de novo.')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: /Tentar de novo/ }));
    expect(retry).toHaveBeenCalledWith('p1', 'e1');
  });

  it('lists the feature PRs and the cards per repository', async () => {
    vi.spyOn(api, 'getEpicProgress').mockResolvedValue({
      total: 3,
      done: 1,
      by_column: [],
      by_repository: [
        { repository_id: 'r1', label: 'api', total: 2, done: 1 },
        { repository_id: 'r2', label: 'web', total: 1, done: 0 },
      ],
    });
    render(
      makeEpic({
        status: 'executing',
        repositories: [
          { ...api_, status: 'done', has_branch: true, feature_pr_url: 'https://github.com/acme/api/pull/1', feature_pr_state: 'open' },
          { ...web, status: 'done', has_branch: true, feature_pr_url: 'https://github.com/acme/web/pull/2', feature_pr_state: 'merged' },
        ],
      }),
    );
    const prs = screen.getByRole('region', { name: 'PRs de feature' });
    expect(within(prs).getByRole('link', { name: 'api: PR em rascunho' })).toHaveAttribute(
      'href',
      'https://github.com/acme/api/pull/1',
    );
    expect(within(prs).getByRole('link', { name: 'web: PR mergeado' })).toBeInTheDocument();
    const table = await screen.findByRole('table', { name: 'Cards por repositório' });
    expect(within(table).getAllByRole('row').map((row) => row.textContent)).toEqual([
      'RepositórioConcluídosCards',
      'api12',
      'web01',
    ]);
  });
});

describe('TasksTab fallback of the card generation (epic 3d2a411e, D7)', () => {
  const fallback: AgentRunFallback = {
    status: 'success',
    reason_summary: 'Cota diária atingida.',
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
  const generation = (overrides = {}) =>
    makeRun({ id: 'run-gen', card_id: null, epic_id: 'e1', scope: 'card_generation', status: 'success', ...overrides });
  const executing = () => makeEpic({ status: 'executing' });

  it('keeps the notice of the latest generation after a reload, with the primary attempt on demand', async () => {
    vi.spyOn(api, 'getEpicCardGenerationRun').mockResolvedValue(generation({ fallback }));
    const logs = vi
      .spyOn(api, 'getEpicRunFallbackLogs')
      .mockResolvedValue({ logs: 'STDERR: 429 Too Many Requests', truncated: false });
    render(executing());

    expect(await screen.findByTestId('fallback-notice')).toHaveTextContent(
      'Modelo principal (claude-sonnet-4) falhou (Cota diária atingida). Executado com fallback para GPT-5.',
    );
    expect(logs).not.toHaveBeenCalled();
    await user.click(screen.getByRole('button', { name: /Tentativa principal \(falhou\)/ }));

    const details = screen.getByTestId('fallback-primary-details');
    expect(within(details).getByText('rate limit exceeded')).toBeInTheDocument();
    expect(within(details).getByTestId('run-usage')).toHaveTextContent('US$ 0,20 · 2 mil tokens');
    expect(within(details).getByRole('link', { name: 'Ver chamada em Consumo' })).toHaveAttribute(
      'href',
      '/projects/p1/settings/usage/calls/call-primary',
    );
    expect(await screen.findByTestId('fallback-primary-logs')).toHaveTextContent('STDERR: 429 Too Many Requests');
    expect(logs).toHaveBeenCalledWith('p1', 'e1', 'run-gen');
    // The restrictions notice of non-default providers is not repeated here (RF-12).
    expect(screen.queryByText(/restri/i)).not.toBeInTheDocument();
  });

  it.each([
    ['there was no generation yet', null],
    ['the latest generation did not use the fallback', generation()],
  ])('shows nothing when %s', async (_name, run) => {
    const spy = vi.spyOn(api, 'getEpicCardGenerationRun').mockResolvedValue(run);
    render(executing());
    await vi.waitFor(() => expect(spy).toHaveBeenCalled());
    await screen.findByText('Progresso');
    expect(screen.queryByTestId('fallback-notice')).not.toBeInTheDocument();
  });

  it('drops the notice when a newer generation without fallback arrives', async () => {
    const spy = vi.spyOn(api, 'getEpicCardGenerationRun').mockResolvedValue(generation({ fallback }));
    const { client } = render(executing());
    expect(await screen.findByTestId('fallback-notice')).toBeInTheDocument();

    spy.mockResolvedValue(generation({ id: 'run-new', job_id: 'job-new', status: 'pending', fallback: null }));
    act(() => {
      applyServerEvent(client, 'p1', { type: 'AGENT_RUN_UPDATED', run: generation({ id: 'run-new', job_id: 'job-new' }) });
    });
    await vi.waitFor(() => expect(screen.queryByTestId('fallback-notice')).not.toBeInTheDocument());
    expect(spy).toHaveBeenCalledTimes(2);
  });
});

describe('TasksTab ADR PR comment mode (epic 3d2480e6, D6, D19, D20)', () => {
  const api_ = makeEpicRepository({ label: 'api' });
  const web = makeEpicRepository({ repository_id: 'r2', label: 'web', repo_url: 'https://github.com/acme/web' });

  it('adapts preparation step labels when write_adrs is off', () => {
    render(
      makeEpic({
        status: 'preparing',
        write_adrs: false,
        job_action: 'prepare',
        job_state: 'running',
        job_repository_id: 'r2',
        repositories: [
          { ...api_, status: 'done', has_branch: true, action: 'update_adrs' },
          { ...web, status: 'running', action: 'prepare' },
        ],
      }),
    );
    const steps = screen.getAllByRole('listitem');
    expect(steps.map((s) => s.textContent?.trim())).toEqual([
      'api: atualizando comentário de ADRs no PR',
      'web: criando branch e comentário de ADRs no PR',
      'Gerando cards',
    ]);
  });

  it('shows warning notice with reason, Ver ADR note and Publicar de novo button on comment failure', async () => {
    const publish = vi.spyOn(api, 'publishEpicAdrComment').mockResolvedValue(
      makeEpic({
        status: 'executing',
        write_adrs: false,
        job_action: 'comment_adrs',
        job_state: 'queued',
        job_repository_id: 'r1',
        repositories: [{ ...api_, status: 'done', has_branch: true, adr_comment_status: 'pending' }],
      }),
    );
    render(
      makeEpic({
        status: 'executing',
        write_adrs: false,
        repositories: [
          {
            ...api_,
            status: 'done',
            has_branch: true,
            feature_pr_url: 'https://github.com/acme/api/pull/1',
            adr_comment_status: 'failed',
            adr_comment_error: 'gh api retornou 403 Forbidden',
          },
        ],
      }),
    );

    const panel = screen.getByRole('region', { name: 'Comentário de ADRs no PR' });
    expect(within(panel).getByText(/Não foi possível publicar o comentário de ADRs em api/)).toBeInTheDocument();
    expect(within(panel).getByText('gh api retornou 403 Forbidden')).toBeInTheDocument();
    expect(within(panel).getByText(/Ver ADR/)).toBeInTheDocument();
    await user.click(within(panel).getByRole('button', { name: /Publicar de novo/ }));
    expect(publish).toHaveBeenCalledWith('p1', 'e1', 'r1');
  });

  it('disables Publicar de novo with the reason while a complement is pending', () => {
    const repo = {
      ...api_,
      status: 'done' as const,
      has_branch: true,
      feature_pr_url: 'https://github.com/acme/api/pull/1',
      adr_comment_status: 'failed' as const,
      adr_comment_error: 'erro',
    };
    render(makeEpic({ status: 'executing', write_adrs: false, repositories: [repo], complement_open: true }));
    const button = screen.getByRole('button', { name: /Publicar de novo/ });
    expect(button).toBeDisabled();
    expect(button).toHaveAttribute('title', expect.stringContaining('rodada técnica complementar aberta'));
  });

  it('disables Publicar de novo when epic is archived, not in executing/prepare_failed, has a job in flight, or repo lacks prerequisites', () => {
    const failedRepo = {
      ...api_,
      status: 'done' as const,
      has_branch: true,
      feature_pr_url: 'https://github.com/acme/api/pull/1',
      adr_comment_status: 'failed' as const,
      adr_comment_error: 'erro',
    };

    const prepareFailed = render(makeEpic({ status: 'prepare_failed', write_adrs: false, repositories: [failedRepo] }));
    expect(screen.getByRole('button', { name: /Publicar de novo/ })).not.toBeDisabled();
    prepareFailed.unmount();

    const archived = render(
      makeEpic({ status: 'executing', write_adrs: false, archived_at: '2026-12-01T00:00:00Z', repositories: [failedRepo] }),
    );
    expect(screen.getByRole('button', { name: /Publicar de novo/ })).toBeDisabled();
    archived.unmount();

    for (const status of ['planning', 'preparing', 'completed'] as const) {
      const view = render(makeEpic({ status, write_adrs: false, repositories: [failedRepo] }));
      expect(screen.getByRole('button', { name: /Publicar de novo/ })).toBeDisabled();
      view.unmount();
    }

    const busy = render(
      makeEpic({
        status: 'executing',
        write_adrs: false,
        job_action: 'generate_cards',
        job_state: 'queued',
        repositories: [failedRepo],
      }),
    );
    expect(screen.getByRole('button', { name: /Publicar de novo/ })).toBeDisabled();
    busy.unmount();

    for (const repo of [
      { ...failedRepo, has_branch: false },
      { ...failedRepo, feature_pr_url: null },
      { ...failedRepo, adr_count: 0 },
    ]) {
      const view = render(makeEpic({ status: 'executing', write_adrs: false, repositories: [repo] }));
      expect(screen.getByRole('button', { name: /Publicar de novo/ })).toBeDisabled();
      view.unmount();
    }
  });

  it('shows progress and live job log during comment_adrs without treating the epic as blocked', async () => {
    render(
      makeEpic({
        status: 'executing',
        write_adrs: false,
        job_action: 'comment_adrs',
        job_state: 'waiting_clone',
        job_repository_id: 'r2',
        repositories: [
          { ...api_, status: 'done', has_branch: true },
          { ...web, status: 'done', has_branch: true, adr_comment_status: 'running' },
        ],
      }),
    );
    const panel = screen.getByRole('region', { name: 'Comentário de ADRs no PR' });
    expect(within(panel).getByText('Publicando comentário de ADRs em web')).toBeInTheDocument();
    expect(within(panel).getByText('Aguardando o clone de web…')).toBeInTheDocument();
    expect(screen.queryByText('Falha na preparação')).not.toBeInTheDocument();
    act(() => logStore.append(epicLogKey('e1'), { stream: 'stdout', chunk: 'POST /repos/acme/web/issues/2/comments' }));
    expect(await within(panel).findByText('POST /repos/acme/web/issues/2/comments')).toBeInTheDocument();
  });

  it('does not render failed comment notices when write_adrs is on', () => {
    render(
      makeEpic({
        status: 'executing',
        write_adrs: true,
        repositories: [
          { ...api_, status: 'done', has_branch: true, adr_comment_status: 'failed', adr_comment_error: 'erro antigo' },
        ],
      }),
    );
    expect(screen.queryByRole('region', { name: 'Comentário de ADRs no PR' })).not.toBeInTheDocument();
  });
});
