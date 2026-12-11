import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import userEvent, { type Options } from '@testing-library/user-event';
import { AxiosError, AxiosHeaders } from 'axios';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { ThemeProvider } from 'styled-components';
import { ToastProvider } from '../components/common/Toast';
import { ProjectContext } from '../components/layout/ProjectContext';
import { theme } from '../styles/theme';
import {
  DEFAULT_COLUMN_KEYS,
  DEFAULT_COLUMN_LABELS,
  type Agent,
  type AgentRun,
  type AppSettings,
  type Board,
  type BoardColumn,
  type BoardColumns,
  type CatalogModel,
  type CatalogModelUsage,
  type ProviderProfile,
  type EpicSummary,
  type Epic,
  type Idea,
  type IdeaMessage,
  type IdeaTurn,
  type Me,
  type Pipeline,
  type Project,
  type OperationsSummary,
  type RunnerMachine,
  type RunnerProject,
  type TaskCard,
} from '../types/api';

/**
 * `userEvent.setup` with the inter-event delay removed: the default delay schedules a `setTimeout` per
 * event, which turns typing and clicking into real wall-clock time. Tests that depend on component
 * timers pass `advanceTimers` (e.g. `vi.advanceTimersByTime`) alongside fake timers.
 */
export function setupUser(options: Options = {}) {
  return userEvent.setup({ delay: null, ...options });
}

interface RenderOptions {
  client?: QueryClient;
  /** Wraps the tree in a MemoryRouter starting at this URL. */
  route?: string;
  /** Renders `ui` as the element of a route with this pattern (needs `route`). */
  path?: string;
}

/** Renders the current location as text (query string in `data-search`), so tests can assert where navigation ended up. */
export function LocationProbe() {
  const location = useLocation();
  return (
    <output data-testid="location" data-search={location.search}>
      {location.pathname}
    </output>
  );
}

export function renderWithProviders(ui: ReactElement, options: QueryClient | RenderOptions = {}) {
  const opts = options instanceof QueryClient ? { client: options } : options;
  const client = opts.client ?? new QueryClient({ defaultOptions: { queries: { retry: false } } });
  let tree = ui;
  if (opts.path) {
    tree = (
      <Routes>
        <Route path={opts.path} element={ui} />
        <Route path="*" element={null} />
      </Routes>
    );
  }
  if (opts.route) {
    tree = (
      <MemoryRouter initialEntries={[opts.route]}>
        {tree}
        <LocationProbe />
      </MemoryRouter>
    );
  }
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <ThemeProvider theme={theme}>
          <ToastProvider>{tree}</ToastProvider>
        </ThemeProvider>
      </QueryClientProvider>,
    ),
  };
}

export function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: 'p1',
    name: 'Demo',
    description: null,
    repo_url: 'https://github.com/acme/demo',
    default_branch: 'main',
    created_at: '2026-10-25T00:00:00Z',
    updated_at: '2026-10-25T00:00:00Z',
    worktree_setup_command: null,
    ...overrides,
  };
}

/** Provides the project layout context that pages read. */
export function withProject(ui: ReactElement, project: Project = makeProject(), openCard: (card: TaskCard) => void = () => {}) {
  return <ProjectContext.Provider value={{ project, connected: true, openCard }}>{ui}</ProjectContext.Provider>;
}

export function makeCard(overrides: Partial<TaskCard> = {}): TaskCard {
  return {
    id: 'card-1',
    project_id: 'p1',
    epic_id: 'e1',
    epic_title: 'Autenticação via GitHub',
    board_id: 'b1',
    number: 1,
    key: 'DE-1',
    title: 'Setup auth',
    description: '',
    column: 'backlog',
    position: 0,
    status: 'idle',
    agentic_execution: true,
    branch_name: null,
    commit_hash: null,
    last_summary: null,
    last_error: null,
    current_job_id: null,
    resume_step_index: null,
    requirement_refs: [],
    decision_keys: [],
    pr_url: null,
    pr_merged_at: null,
    merge_conflict_at: null,
    is_archived: false,
    archived_at: null,
    created_at: '2026-10-23T00:00:00Z',
    updated_at: '2026-10-23T00:00:00Z',
    ...overrides,
  };
}

export function emptyPipeline(): Pipeline {
  return { discover: [], technical: [], card_generation: [] };
}

/** A board of project p1 (feature 026); `b1` / DE is the default one. */
export function makeBoard(overrides: Partial<Board> = {}): Board {
  return {
    id: 'b1',
    project_id: 'p1',
    prefix: 'DE',
    name: 'Kanban - Demo',
    description: null,
    is_default: true,
    active_cards: 0,
    created_at: '2026-10-29T00:00:00Z',
    ...overrides,
  };
}

/** The six columns every board starts with (backend DEFAULT_COLUMNS); `overrides[i]` patches column i. */
export function makeBoardColumns(overrides: Partial<BoardColumn>[] = []): BoardColumns {
  const last = DEFAULT_COLUMN_KEYS.length - 1;
  return {
    columns_version: 0,
    columns: DEFAULT_COLUMN_KEYS.map((key, i) => ({
      key,
      name: DEFAULT_COLUMN_LABELS[key],
      description: null,
      role: i === 0 ? 'initial' : i === last ? 'final' : 'free',
      auto_advance: false,
      handoff_produces: false,
      handoff_consumes: false,
      active_cards: 0,
      ...(overrides[i] ?? {}),
    })),
  };
}

export function makeAgent(overrides: Partial<Agent> = {}): Agent {
  const model = overrides.model === undefined ? makeModel() : overrides.model;
  return {
    id: 'agent-1',
    project_id: 'p1',
    name: 'Reviewer',
    description: '',
    model_id: model?.id ?? null,
    model,
    prompt: 'Review the diff',
    skills: ['review'],
    command: null,
    can_write: false,
    version: 1,
    usage_count: 0,
    created_at: '2026-10-24T00:00:00Z',
    updated_at: '2026-10-24T00:00:00Z',
    ...overrides,
  };
}

export function makeRun(overrides: Partial<AgentRun> = {}): AgentRun {
  return {
    id: 'run-1',
    job_id: 'job-1',
    card_id: 'card-1',
    epic_id: null,
    board_id: null,
    board_prefix: null,
    board_name: null,
    scope: 'column',
    target: 'review',
    step_index: 0,
    agent_id: 'agent-1',
    agent_snapshot: {
      name: 'Reviewer',
      model: null,
      prompt: 'Review',
      skills: ['review'],
      command: null,
      can_write: false,
      version: 1,
    },
    chained_input: null,
    output: '',
    skills_called: [],
    warnings: [],
    status: 'pending',
    error: null,
    started_at: null,
    finished_at: null,
    ...overrides,
  };
}

export function makeEpicSummary(overrides: Partial<EpicSummary> = {}): EpicSummary {
  return {
    id: 'e1',
    project_id: 'p1',
    title: 'Autenticação via GitHub',
    objective: 'Login com GitHub',
    status: 'planning',
    cards_total: 0,
    cards_done: 0,
    archived_at: null,
    archived_by: null,
    archive_reason: null,
    created_at: '2026-10-20T10:00:00Z',
    updated_at: '2026-10-20T10:00:00Z',
    ...overrides,
  };
}

export function makeEpic(overrides: Partial<Epic> = {}): Epic {
  return {
    ...makeEpicSummary(),
    prd: '# PRD\n\n## Requisitos\n- RF-01 Login',
    prd_approved_at: '2026-10-20T10:00:00Z',
    prd_approved_by_id: 'u1',
    prd_approved_by: 'admin',
    product_in_review: false,
    technical_summary: null,
    technical_revision: 0,
    approved_by_id: null,
    approved_by: null,
    approved_revision: null,
    target_board_id: null,
    feature_branch: null,
    cards_generated_revision: null,
    prepare_error: null,
    completed_at: null,
    job_action: null,
    job_state: null,
    source_idea_id: null,
    technical_conversation_id: null,
    open_round: null,
    last_round: null,
    decisions: [],
    cards: [],
    ...overrides,
  };
}

export function makeModel(overrides: Partial<CatalogModel> = {}): CatalogModel {
  return {
    id: 'm1',
    title: 'Sonnet',
    identifier: 'claude-sonnet-5',
    harness: 'claude',
    instructor_mode: 'auto',
    provider_profile_id: null,
    provider_profile_name: null,
    input_price_per_mtok: null,
    output_price_per_mtok: null,
    usage_count: 0,
    used_in_settings: false,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
    ...overrides,
  };
}

export function makeProviderProfile(overrides: Partial<ProviderProfile> = {}): ProviderProfile {
  return {
    id: 'pp1',
    name: 'GLM',
    provider: 'anthropic',
    base_url: 'https://api.z.ai/api/anthropic',
    token_configured: true,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
    ...overrides,
  };
}

export function makeModelUsage(overrides: Partial<CatalogModelUsage> = {}): CatalogModelUsage {
  return { project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'Dev', ...overrides };
}

/** A project served by a machine, with its clone measured on demand (epic 2866c246, D7). */
export function makeRunnerProject(overrides: Partial<RunnerProject> = {}): RunnerProject {
  return {
    id: 'p1',
    name: 'Alpha',
    repo_name: 'alpha',
    path: '/code/alpha',
    size_bytes: 1024,
    worktrees_size_bytes: 0,
    measured_at: '2026-12-02T12:00:00Z',
    last_activity_at: null,
    dirty: false,
    branch: 'main',
    off_default_branch: false,
    can_delete: true,
    ...overrides,
  };
}

/** A machine of the current user, online and heard from just now unless overridden. */
export function makeRunner(overrides: Partial<RunnerMachine> = {}): RunnerMachine {
  return {
    id: 'r1',
    name: 'laptop',
    online: true,
    version: '0.1.0',
    protocol_version: 11,
    last_seen_at: new Date().toISOString(),
    projects: [makeRunnerProject()],
    total_size_bytes: 1024,
    removed_projects: [],
    max_parallel: 2,
    active_jobs: 0,
    harnesses: ['claude'],
    ...overrides,
  };
}

export function makeOperationsSummary(overrides: Partial<OperationsSummary> = {}): OperationsSummary {
  return {
    counts: { running: 0, queued: 0, failed: 0 },
    tokens_today: { total: 0, cost_usd: 0 },
    recent: [],
    projects: [],
    ...overrides,
  };
}

export function makeAppSettings(overrides: Partial<AppSettings> = {}): AppSettings {
  return {
    instance_name: 'Agentic Dev Control Plane',
    new_project_auto_advance: { backlog: false, todo: false, doing: false, review: false, staging: false },
    structured_output_model_id: null,
    structured_output_model: null,
    ...overrides,
  };
}

export function makeMe(overrides: Partial<Me> = {}): Me {
  const login = overrides.github_login ?? overrides.username ?? 'alice';
  const permissions = overrides.permissions ?? [];
  return {
    id: 'u1',
    username: login,
    github_login: login,
    name: null,
    email: `${login}@example.com`,
    avatar_url: null,
    role: permissions.length > 0 ? 'admin' : 'member',
    is_root: false,
    is_admin: permissions.length > 0,
    permissions,
    auth_method: 'session',
    token_scope: null,
    ...overrides,
  };
}

/** The error axios raises for a 401 (no session). */
export function unauthorized() {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('401', 'ERR_BAD_REQUEST', config, null, {
    status: 401,
    statusText: 'Unauthorized',
    headers: {},
    config,
    data: { detail: 'Authentication required', code: 'unauthenticated' },
  });
}

export function makeIdeaMessage(overrides: Partial<IdeaMessage> = {}): IdeaMessage {
  return {
    id: 'm1',
    seq: 1,
    author: 'user',
    kind: 'text',
    body: 'Quero exportar relatórios em PDF',
    payload: null,
    state: 'normal',
    turn_id: 't1',
    created_at: '2026-10-28T10:00:00Z',
    ...overrides,
  };
}

export function makeIdeaTurn(overrides: Partial<IdeaTurn> = {}): IdeaTurn {
  return {
    id: 't1',
    kind: 'chat',
    status: 'running',
    agent_name: 'Discover',
    started_at: '2026-10-28T10:00:00Z',
    finished_at: null,
    ...overrides,
  };
}

export function makeIdea(overrides: Partial<Idea> = {}): Idea {
  return {
    id: 'i1',
    project_id: 'p1',
    title: 'Exportar relatórios em PDF',
    status: 'refining',
    created_at: '2026-10-28T10:00:00Z',
    updated_at: '2026-10-28T10:00:00Z',
    epic_id: null,
    has_active_turn: false,
    initial_text: 'Quero exportar relatórios em PDF',
    messages: [makeIdeaMessage()],
    active_turn: null,
    draft: null,
    closed_at: null,
    discarded_at: null,
    retry_turn_id: null,
    ...overrides,
  };
}
