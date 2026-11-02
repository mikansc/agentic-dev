import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render } from '@testing-library/react';
import { AxiosError, AxiosHeaders } from 'axios';
import type { ReactElement } from 'react';
import { MemoryRouter, Route, Routes, useLocation } from 'react-router';
import { ThemeProvider } from 'styled-components';
import { ProjectContext } from '../components/layout/ProjectLayout';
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
  type DeliverySummary,
  type Idea,
  type IdeaMessage,
  type IdeaTurn,
  type Me,
  type PhaseConfig,
  type Pipeline,
  type PipelineStep,
  type Project,
  type TaskCard,
} from '../types/api';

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
        <ThemeProvider theme={theme}>{tree}</ThemeProvider>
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
    runner_token_prefix: 'proj_tok_ab',
    runner_online: false,
    runners: [],
    max_parallel: 2,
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
    delivery_id: 'd1',
    board_id: 'b1',
    number: 1,
    key: 'DE-1',
    title: 'Setup auth',
    description: '',
    column: 'backlog',
    position: 0,
    status: 'idle',
    branch_name: null,
    commit_hash: null,
    last_summary: null,
    last_error: null,
    current_job_id: null,
    resume_step_index: null,
    is_archived: false,
    archived_at: null,
    created_at: '2026-10-23T00:00:00Z',
    updated_at: '2026-10-23T00:00:00Z',
    ...overrides,
  };
}

/** The default lifecycle every project starts with (backend DEFAULT_PHASES). */
export const DEFAULT_PHASES: [key: string, name: string, description: string][] = [
  ['discovery', 'Discovery', 'Requisitos, escopo e critérios de aceite'],
  ['technical_studies', 'Estudos Técnicos', 'Inspeção do código e provas de viabilidade'],
  ['technical_decisions', 'Decisões Técnicas', 'Decisões de arquitetura registradas em ADRs'],
  ['task_breakdown', 'Lista de Tarefas', 'Quebra em tarefas que viram cards no Kanban'],
  ['execution', 'Execução', 'Implementação das tarefas no Kanban'],
];

export function makePhaseConfig(overrides: Partial<PhaseConfig> = {}): PhaseConfig {
  return {
    version: 0,
    editable: true,
    active_deliveries: 0,
    phases: DEFAULT_PHASES.map(([key, name, description], position) => ({
      key,
      name,
      description,
      position,
      fixed: key === 'task_breakdown' || key === 'execution',
      agent_count: 0,
    })),
    ...overrides,
  };
}

/** Steps of one phase pipeline, for tests that read or seed them by key. */
export function phaseSteps(pipeline: Pipeline, key: string): PipelineStep[] {
  return pipeline.phases.find((p) => p.key === key)!.steps;
}

export function emptyPipeline(): Pipeline {
  return {
    phases: DEFAULT_PHASES.filter(([key]) => key !== 'execution').map(([key, name]) => ({ key, name, steps: [] })),
  };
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
  return {
    id: 'agent-1',
    project_id: 'p1',
    name: 'Reviewer',
    description: '',
    model: 'claude-sonnet-5-5',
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
    delivery_id: null,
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

export function makeDelivery(overrides: Partial<DeliverySummary> = {}): DeliverySummary {
  return {
    id: 'd1',
    project_id: 'p1',
    title: 'Autenticação via GitHub',
    objective: 'Login com GitHub',
    phase: 'discovery',
    phase_name: 'Discovery',
    archived_at: null,
    archived_by: null,
    archive_reason: null,
    created_at: '2026-10-20T10:00:00Z',
    updated_at: '2026-10-20T10:00:00Z',
    ...overrides,
  };
}

export function makeAppSettings(overrides: Partial<AppSettings> = {}): AppSettings {
  return {
    instance_name: 'Agentic Dev Control Plane',
    new_project_auto_advance: { backlog: false, todo: false, doing: false, review: false, staging: false },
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
    delivery_id: null,
    has_active_turn: false,
    initial_text: 'Quero exportar relatórios em PDF',
    messages: [makeIdeaMessage()],
    active_turn: null,
    draft: null,
    closed_at: null,
    discarded_at: null,
    ...overrides,
  };
}
