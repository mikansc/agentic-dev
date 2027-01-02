import { defaultManifest } from '../components/agents/contextManifest';
import {
  DEFAULT_COLUMN_KEYS,
  DEFAULT_COLUMN_LABELS,
  type Agent,
  type AgentActionsCatalog,
  type AgentRun,
  type AgentUsage,
  type AppSettings,
  type Board,
  type BoardColumn,
  type BoardColumns,
  type CatalogModel,
  type CatalogModelUsage,
  type ProviderProfile,
  type EpicSummary,
  type TechDecision,
  type Epic,
  type EpicRepository,
  type GitHubOwnerList,
  type GitHubRepoOptions,
  type GitHubRepository,
  type GitHubRepositoryList,
  type HandoffRefs,
  type HarnessInfo,
  type Idea,
  type IdeaContext,
  type IdeaFile,
  type IdeaFileContent,
  type IdeaLink,
  type IdeaMessage,
  type IdeaTurn,
  type Me,
  type Note,
  type Pipeline,
  type Project,
  type ProjectRepository,
  type OperationsSummary,
  type RepoTemplate,
  type RunnerMachine,
  type RunnerProject,
  type TaskCard,
  TechRound,
} from '../types/api';

/**
 * Factories de dados de teste. Não importam providers nem dependências de UI, então um teste que só
 * precisa de um objeto pode carregar este módulo sem puxar styled-components, react-query e o layout.
 */

export function makeProjectRepository(overrides: Partial<ProjectRepository> = {}): ProjectRepository {
  const slug = overrides.repo_slug ?? 'acme/demo';
  return {
    id: 'repo-1',
    project_id: 'p1',
    repo_url: `https://github.com/${slug}`,
    repo_slug: slug,
    alias: null,
    label: slug,
    default_branch: 'main',
    worktree_setup_command: null,
    adr_dir: 'docs/adr',
    position: 0,
    unlinked_at: null,
    unlinked_by_id: null,
    created_at: '2026-10-25T00:00:00Z',
    updated_at: '2026-10-25T00:00:00Z',
    ...overrides,
  };
}

export function makeProject(overrides: Partial<Project> = {}): Project {
  return {
    id: 'p1',
    name: 'Demo',
    description: null,
    write_adrs: true,
    repositories: [makeProjectRepository()],
    created_at: '2026-10-25T00:00:00Z',
    updated_at: '2026-10-25T00:00:00Z',
    ...overrides,
  };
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
    type: 'task',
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
    github_issue_number: null,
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
      auto_merge: i === last,
      auto_archive: i === last,
      open_pr: key === 'review',
      active_cards: 0,
      ...(overrides[i] ?? {}),
    })),
  };
}

/** Catalog of MCP operations with the seven selectable groups of the contract and two blocked operations. */
export function makeAgentActionsCatalog(overrides: Partial<AgentActionsCatalog> = {}): AgentActionsCatalog {
  const group = (id: string, label: string, actions: string[]) => ({ id, label, actions });
  return {
    groups: [
      group('consulta', 'Consulta', ['get_card', 'list_epics']),
      group('cards', 'Cards', ['create_card', 'update_card']),
      group('movimentacao', 'Movimentação', ['move_card']),
      group('execucao', 'Execução', ['run_card', 'stop_card_agent']),
      group('epicos', 'Épicos', ['create_epic']),
      group('discover', 'Discover', ['create_idea']),
      group('notas', 'Notas', ['create_note']),
    ],
    blocked: [
      { name: 'delete_idea_file', reason: 'irreversivel' },
      { name: 'approve_epic', reason: 'aprovacao' },
    ],
    reasons: [
      { id: 'irreversivel', label: 'Irreversível' },
      { id: 'configuracao', label: 'Configuração' },
      { id: 'aprovacao', label: 'Aprovação ou fechamento que depende de pessoa' },
    ],
    reads: { get_card: ['card', 'handoff'], list_epics: ['epic'] },
    ...overrides,
  };
}

export function makeAgent(overrides: Partial<Agent> = {}): Agent {
  const model = overrides.model === undefined ? makeModel() : overrides.model;
  const fallbackModel = overrides.fallback_model === undefined ? null : overrides.fallback_model;
  return {
    id: 'agent-1',
    project_id: 'p1',
    is_global: false,
    name: 'Reviewer',
    description: '',
    model_id: model?.id ?? null,
    model,
    prompt: 'Review the diff',
    skills: ['review'],
    actions: [],
    declined_actions: [],
    command: null,
    can_write: false,
    effort: null,
    fallback_model_id: fallbackModel?.id ?? null,
    fallback_model: fallbackModel,
    fallback_effort: null,
    context_manifest: defaultManifest(),
    tags: [],
    version: 1,
    usage_count: 0,
    created_at: '2026-10-24T00:00:00Z',
    updated_at: '2026-10-24T00:00:00Z',
    ...overrides,
  };
}

export function makeAgentUsage(overrides: Partial<AgentUsage> = {}): AgentUsage {
  return {
    project_id: 'p1',
    project_name: 'Demo',
    scope: 'column',
    target: 'review',
    target_name: 'Review',
    position: 0,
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
      effort: null,
      version: 1,
    },
    chained_input: null,
    output: '',
    skills_called: [],
    warnings: [],
    status: 'pending',
    isolated: false,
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
    product_in_review: false,
    archived_at: null,
    archived_by: null,
    archive_reason: null,
    created_at: '2026-10-20T10:00:00Z',
    updated_at: '2026-10-20T10:00:00Z',
    ...overrides,
  };
}

export function makeEpicRepository(overrides: Partial<EpicRepository> = {}): EpicRepository {
  return {
    repository_id: 'r1',
    label: 'api',
    repo_url: 'https://github.com/acme/api',
    default_branch: 'main',
    adr_dir: 'docs/adr',
    position: 0,
    status: null,
    action: 'prepare',
    error: null,
    has_branch: false,
    feature_pr_url: null,
    feature_pr_state: null,
    attempts: 0,
    failures: 0,
    cards_total: 0,
    cards_done: 0,
    adr_count: 1,
    adr_comment_status: null,
    adr_comment_error: null,
    adr_comment_url: null,
    ...overrides,
  };
}

export function makeTechRound(overrides: Partial<TechRound> = {}): TechRound {
  return {
    id: 'r1',
    kind: 'initial',
    seq: 1,
    scope: [],
    changed_outside_scope: [],
    started_at: '2026-11-01T10:00:00Z',
    closed_at: null,
    objective: null,
    cancelled_at: null,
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
    write_adrs: true,
    target_board_id: null,
    feature_branch: null,
    cards_generated_revision: null,
    prepare_error: null,
    completed_at: null,
    job_action: null,
    job_state: null,
    job_repository_id: null,
    repositories: [],
    source_idea_id: null,
    technical_conversation_id: null,
    open_round: null,
    complement_open: false,
    pending_confirmation: false,
    last_round: null,
    decisions: [],
    requirement_ids: ['RF-01'],
    removed_decision_keys: [],
    pending_decision_keys: [],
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
    available_efforts: [],
    instructor_mode: 'auto',
    provider_profile_id: null,
    provider_profile_name: null,
    input_price_per_mtok: null,
    output_price_per_mtok: null,
    usage_count: 0,
    used_in_settings: false,
    adjusted_agents: 0,
    created_at: '2026-11-01T00:00:00Z',
    updated_at: '2026-11-01T00:00:00Z',
    ...overrides,
  };
}

/** Harness metadata as served by `GET /harnesses` (epic f075e931, D1); defaults to the `claude` harness. */
export function makeHarness(overrides: Partial<HarnessInfo> = {}): HarnessInfo {
  return {
    id: 'claude',
    label: 'CLI Claude + Plataforma',
    description: 'Harness de teste',
    kind: 'cli',
    profile_policy: 'optional',
    allowed_providers: ['anthropic'],
    supports_structured_output: true,
    effort_levels: ['low', 'medium', 'high', 'xhigh', 'max'],
    ...overrides,
  };
}

export function makeProviderProfile(overrides: Partial<ProviderProfile> = {}): ProviderProfile {  return {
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
  return { project_id: 'p1', project_name: 'Alpha', agent_id: 'a1', agent_name: 'Dev', role: 'primary', ...overrides };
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

export function makeRepoTemplate(overrides: Partial<RepoTemplate> = {}): RepoTemplate {
  return {
    id: 't-blank',
    name: 'em branco',
    description: 'Template inicial em branco com estrutura base do repositório.',
    is_builtin: true,
    definition: {
      parameters: [],
      files: {},
      project_defaults: { default_branch: 'main', worktree_setup_command: null, adr_dir: 'docs/adr' },
    },
    created_at: '2026-12-15T00:00:00Z',
    updated_at: '2026-12-15T00:00:00Z',
    ...overrides,
  };
}

/** One repository listed by GitHub for the project creation form. */
export function makeGitHubRepository(overrides: Partial<GitHubRepository> = {}): GitHubRepository {
  return {
    full_name: 'acme/demo',
    html_url: 'https://github.com/acme/demo',
    default_branch: 'trunk',
    private: true,
    owner: 'acme',
    ...overrides,
  };
}

/** The repositories and installation link served by `GET /github/repositories`. */
export function makeGitHubRepositoryList(overrides: Partial<GitHubRepositoryList> = {}): GitHubRepositoryList {
  return {
    repositories: [makeGitHubRepository()],
    install_url: 'https://github.com/apps/agentic-dev/installations/new',
    truncated: false,
    ...overrides,
  };
}

export function makeGitHubOwnerList(overrides: Partial<GitHubOwnerList> = {}): GitHubOwnerList {
  return {
    personal: { login: 'alice', pat_configured: true, pat_updated_at: '2026-12-15T12:00:00Z' },
    organizations: [
      { login: 'acme', avatar_url: null, repository_selection: 'all', can_create_repositories: true },
    ],
    install_url: 'https://github.com/apps/agentic-dev/installations/new',
    github_authorization_required: false,
    ...overrides,
  };
}

export function makeRepoOptions(overrides: Partial<GitHubRepoOptions> = {}): GitHubRepoOptions {
  return {
    gitignore_templates: ['Node', 'Python'],
    licenses: [{ key: 'mit', name: 'MIT License', spdx_id: 'MIT', url: null }],
    source: 'github',
    fetched_at: '2026-12-15T12:00:00Z',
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
    effort: null,
    started_at: '2026-10-28T10:00:00Z',
    finished_at: null,
    ...overrides,
  };
}

export function makeIdeaFile(overrides: Partial<IdeaFile> = {}): IdeaFile {
  return {
    id: 'f1',
    name: 'notas.md',
    char_count: 120,
    byte_size: 130,
    created_by: { id: 'u1', email: 'ana@example.com', github_login: 'ana' },
    created_at: '2026-10-28T10:00:00Z',
    ...overrides,
  };
}

export function makeIdeaFileContent(overrides: Partial<IdeaFileContent> = {}): IdeaFileContent {
  return { ...makeIdeaFile(), content: '# Notas\n\nTexto do arquivo', ...overrides };
}

export function makeIdeaLink(overrides: Partial<IdeaLink> = {}): IdeaLink {
  return {
    id: 'l1',
    url: 'https://exemplo.com/docs',
    title: 'Documentação',
    description: null,
    created_by: { id: 'u1', email: 'ana@example.com', github_login: 'ana' },
    created_at: '2026-10-28T10:00:00Z',
    ...overrides,
  };
}

/** The context of `files` and `links`, with the limits of the backend (5 files, 200 000 characters, 10 links). */
export function makeIdeaContext(files: IdeaFile[] = [], links: IdeaLink[] = []): IdeaContext {
  return {
    files,
    links,
    limits: {
      files: { used: files.length, max: 5 },
      chars: { used: files.reduce((sum, file) => sum + file.char_count, 0), max: 200_000 },
      links: { used: links.length, max: 10 },
    },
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
    started_at: '2026-10-28T10:00:00Z',
    context_revision: 0,
    context: makeIdeaContext(),
    retry_turn_id: null,
    ...overrides,
  };
}

export function makeNote(overrides: Partial<Note> = {}): Note {
  return {
    id: 'n1',
    user_id: 'u1',
    project_id: null,
    text: 'Anotação de teste',
    status: 'active',
    created_at: '2026-10-28T10:00:00Z',
    updated_at: '2026-10-28T10:00:00Z',
    archived_at: null,
    ...overrides,
  };
}

/** Handoff references; `files` is generated when `fileCount` is given (alternating changed and read). */
export function makeHandoffRefs(overrides: Partial<HandoffRefs> & { fileCount?: number } = {}): HandoffRefs {
  const { fileCount, ...rest } = overrides;
  const files =
    fileCount === undefined
      ? []
      : Array.from({ length: fileCount }, (_, i) => ({
          path: `src/modulo/arquivo-${i}.ts`,
          access: i % 2 === 0 ? ('changed' as const) : ('read' as const),
          change: i % 2 === 0 ? ('modified' as const) : null,
          previous_path: null,
          note: null,
        }));
  return { files, commits: [], pr_url: null, checks: [], ...rest };
}

export function makeTechDecision(key: string, title: string, overrides: Partial<TechDecision> = {}): TechDecision {
  return {
    key,
    position: Number(key.replace(/\D/g, '')),
    review_state: 'approved',
    review_comment: null,
    changed_in_round_seq: null,
    current: {
      version: 1,
      round_id: 'r1',
      title,
      description: 'd',
      requirement_refs: [],
      repositories: [],
      cross_cutting: true,
      tradeoffs: 't',
      impacts: 'i',
      adr: null,
      created_at: '2026-11-01T10:00:00Z',
    },
    previous: null,
    versions_count: 1,
    pending: false,
    ...overrides,
  };
}
