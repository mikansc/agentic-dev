import axios, { AxiosError } from 'axios';
import type {
  Agent,
  AgentActionsCatalog,
  AgentDetail,
  AgentInput,
  AgentRun,
  AgentRunLog,
  AgentUsage,
  AppSettings,
  AppSettingsUpdate,
  ArchivedCardFilters,
  ColumnRole,
  ArchivedCardPage,
  ArchivedCardQuery,
  Board,
  BoardColumns,
  BoardPipeline,
  CardChain,
  CardHandoff,
  CardHandoffs,
  HandoffContent,
  CardInput,
  CatalogModel,
  CloneConfirmation,
  CloneRequestInfo,
  AgentCallDetail,
  AgentCallGroupList,
  AgentCallTriage,
  AgentCallTriageWrite,
  AgentCallPage,
  AgentCallQuery,
  CatalogModelUsage,
  Epic,
  EpicInput,
  EpicProgress,
  EpicUsage,
  EpicReport,
  EpicSummary,
  FallbackLogs,
  RunContextDetail,
  GitHubIssueFilters,
  GitHubIssuePage,
  GitHubLabelList,
  GitHubOwnerList,
  GitHubPatStatus,
  GitHubPatWrite,
  GitHubRepositoryList,
  GitHubRepoOptions,
  HandoffMetricsQuery,
  HandoffMetricsRead,
  HarnessInfo,
  Idea,
  IdeaConfirm,
  IdeaConfirmed,
  IdeaFileContent,
  IdeaFileInput,
  IdeaFilesAdded,
  IdeaLinkInput,
  IdeaPage,
  IdeaQuery,
  IdeaTurnFallback,
  DiscoverAnswer,
  ColumnKey,
  AuditEventPage,
  Me,
  ModelInput,
  Note,
  NoteCreate,
  NoteListParams,
  NotePage,
  NoteUpdate,
  ProviderProfile,
  ProviderProfileCreate,
  ProviderProfileUpdate,
  PersonalToken,
  PersonalTokenCreate,
  PersonalTokenIssued,
  Pipeline,
  PipelineKey,
  MachineClone,
  Project,
  ProjectClones,
  ProjectCreate,
  ProjectRepository,
  ProjectRepositoryInput,
  ProjectRepositoryUpdate,
  ProjectFromTemplateCreate,
  ProjectFromTemplateResult,
  ProjectRepositoryFromTemplateCreate,
  ProjectRepositoryFromTemplateResult,
  AgentTag,
  AgentTagCreate,
  AgentTagUpdate,
  RepoTemplate,
  RepoTemplateCreate,
  RepoTemplateUpdate,
  RunnerMachine,
  RunnersMe,
  RunnerUpdate,
  PipelineStep,
  ProjectUpdate,
  RepositoryAccessResult,
  RestartPreview,
  SlotQueue,
  StructuredOutputTestResult,
  ReviewItem,
  TaskCard,
  TechDecisionVersion,
  UsageAgentOption,
  UsageQuery,
  UsageSummary,
  OperationsSummary,
  User,
  UserCreate,
  UserUpdate,
} from '../types/api';
import { LOGIN_PATH } from '../routes/paths';

// Same origin as the API: the backend serves production builds, and in dev Vite proxies /api and /ws to it,
// so the session cookie lives on one origin (feature 012, research R10).
export const API_BASE_URL: string = import.meta.env.VITE_API_URL || window.location.origin;

export const http = axios.create({ baseURL: `${API_BASE_URL}/api/v1` });

/** Where "Entrar com GitHub" (and "Reautorize o GitHub") sends the browser; it comes back to `next`. */
export function githubLoginUrl(next: string): string {
  return `${API_BASE_URL}/api/v1/auth/github/login?next=${encodeURIComponent(next)}`;
}

/** The /login URL that brings the user back to the current page after signing in. */
export function loginRedirect(location: Pick<Location, 'pathname' | 'search'> = window.location): string {
  const next = `${location.pathname}${location.search}`;
  return next === '/' || next.startsWith(LOGIN_PATH) ? LOGIN_PATH : `${LOGIN_PATH}?next=${encodeURIComponent(next)}`;
}

// A session that ends mid-use (expired, signed out elsewhere, user disabled) sends the user to /login.
// GET /me is left to RequireAuth, which decides before anything renders.
http.interceptors.response.use(undefined, (error: unknown) => {
  if (
    error instanceof AxiosError &&
    error.response?.status === 401 &&
    error.config?.url !== '/me' &&
    !window.location.pathname.startsWith(LOGIN_PATH)
  ) {
    window.location.assign(loginRedirect());
  }
  return Promise.reject(error);
});

export function wsUrl(path: string): string {
  return API_BASE_URL.replace(/^http/, 'ws') + path;
}

export interface ApiErrorBody {
  /** Domain errors may also nest the code: `{detail: {code, message}}`. */
  detail: string | { msg: string }[] | { code?: string; message?: string };
  code?: string;
  [extra: string]: unknown;
}

/** Extra JSON field of an error response (e.g. `usages` of an agent that is still in use). */
export function errorField<T>(error: unknown, field: string): T | undefined {
  return error instanceof AxiosError ? ((error.response?.data as ApiErrorBody | undefined)?.[field] as T) : undefined;
}

export type StepWrite = Pick<PipelineStep, 'agent_id'>;
/** Project-level pipelines (features 019 and 029): omitted = unchanged, [] = unlinked, at most one item each. */
export type PipelineUpdate = Partial<Record<PipelineKey, { agent_id: string }[]>>;

/** Body of PUT /boards/{id}/columns: the whole ordered list; items without `key` are new columns. */
export interface BoardColumnsUpdate {
  expected_version: number;
  columns: {
    key: ColumnKey | null;
    name: string;
    description: string | null;
    auto_advance: boolean;
    role: ColumnRole;
    auto_merge: boolean;
    auto_archive: boolean;
    open_pr?: boolean;
  }[];
}

export interface BoardCreate {
  name: string;
  prefix: string;
  description: string | null;
  default_repository_id?: string | null;
}

/** PATCH /boards/{id}: only what changes; `is_default` only accepts true. */
export interface BoardUpdate {
  name?: string;
  description?: string | null;
  is_default?: true;
  default_repository_id?: string | null;
}

/** The user has no usable GitHub authorization: they must sign in with GitHub again (409). */
export function isGitHubAuthorizationRequired(error: unknown): boolean {
  return errorCode(error) === 'github_authorization_required';
}

export function errorCode(error: unknown): string | undefined {
  if (!(error instanceof AxiosError)) return undefined;
  const body = error.response?.data as ApiErrorBody | undefined;
  if (body?.code) return body.code;
  const detail = body?.detail;
  return detail && typeof detail === 'object' && !Array.isArray(detail) ? detail.code : undefined;
}

export function errorMessage(error: unknown): string {
  if (error instanceof AxiosError) {
    const detail = (error.response?.data as ApiErrorBody | undefined)?.detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) return detail.map((d) => d.msg).join('; ');
    if (detail && typeof detail === 'object' && detail.message) return detail.message;
    return error.message;
  }
  return error instanceof Error ? error.message : String(error);
}

/**
 * Message of a manifest validation failure (epic 04edd5a0, D12/D13): `chain_invalid` lists each offending step;
 * `manifest_breaks_chain` lists project, board and column of every chain the edit would break. Other errors keep
 * `errorMessage`.
 */
export function manifestErrorMessage(error: unknown): string {
  const code = errorCode(error);
  if (code === 'chain_invalid') {
    const errors = errorField<{ msg: string }[]>(error, 'errors') ?? [];
    if (errors.length > 0) return errors.map((e) => e.msg).join(' ');
  }
  if (code === 'manifest_breaks_chain') {
    const usages = errorField<AgentUsage[]>(error, 'usages') ?? [];
    const where = usages
      .map((u) => `${u.project_name} › ${u.board_name ?? u.board_prefix ?? 'quadro'} › ${u.target_name}`)
      .join('; ');
    return where ? `${errorMessage(error)} Cadeias afetadas: ${where}.` : errorMessage(error);
  }
  return errorMessage(error);
}

const data = <T>(p: Promise<{ data: T }>): Promise<T> => p.then((r) => r.data);

export const api = {
  getMe: () => data<Me>(http.get('/me')),
  logout: () => http.post('/auth/logout').then(() => undefined),
  listGitHubRepositories: () => data<GitHubRepositoryList>(http.get('/github/repositories')),
  /** Unified owner selector: the personal account with its PAT status and the installed organizations (D3). */
  listGitHubOwners: () => data<GitHubOwnerList>(http.get('/github/owners')),
  /** `.gitignore` templates and licenses accepted by GitHub, with a curated fallback (D5). */
  getGitHubRepoOptions: () => data<GitHubRepoOptions>(http.get('/github/repo-options')),
  /** Global agent tag catalog, alphabetical, with the usage counts (epic b88e5fc2, D3). */
  listAgentTags: () => data<AgentTag[]>(http.get('/agent-tags')),
  createAgentTag: (body: AgentTagCreate) => data<AgentTag>(http.post('/agent-tags', body)),
  /** Renames or recolors a tag; an equivalent name answers 409 tag_name_conflict. */
  updateAgentTag: (id: string, body: AgentTagUpdate) => data<AgentTag>(http.patch(`/agent-tags/${id}`, body)),
  /** A tag in use answers 409 tag_in_use with its counts unless `confirm` is true, which unlinks the agents. */
  deleteAgentTag: (id: string, confirm = false) =>
    http.delete(`/agent-tags/${id}`, { params: { confirm } }).then(() => undefined),
  /** Global repository template catalog (RF-01, D5). */
  listRepoTemplates: () => data<RepoTemplate[]>(http.get('/repo-templates')),
  /** Adds a custom template to the global catalog (RF-03, D6). */
  createRepoTemplate: (body: RepoTemplateCreate) => data<RepoTemplate>(http.post('/repo-templates', body)),
  /** Updates a template; built-in name changes answer 409 template_protected (D12). */
  updateRepoTemplate: (id: string, body: RepoTemplateUpdate) =>
    data<RepoTemplate>(http.put(`/repo-templates/${id}`, body)),
  /** Deletes a custom template; the built-in blank answers 409 template_protected (RF-03, D12). */
  deleteRepoTemplate: (id: string) => http.delete(`/repo-templates/${id}`).then(() => undefined),
  /** Creates a repository from a template and registers its project in one request (RF-06, D5). */
  createProjectFromTemplate: (body: ProjectFromTemplateCreate) =>
    data<ProjectFromTemplateResult>(http.post('/projects/from-template', body)),
  /** Creates a repository from a template and links it to an existing project (RF-03, D16). */
  createProjectRepositoryFromTemplate: (projectId: string, body: ProjectRepositoryFromTemplateCreate) =>
    data<ProjectRepositoryFromTemplateResult>(http.post(`/projects/${projectId}/repositories/from-template`, body)),
  getRepositoryAccess: (projectId: string) =>
    data<RepositoryAccessResult>(http.get(`/projects/${projectId}/repository-access`)),
  listGitHubLabels: (projectId: string, repositoryId?: string, signal?: AbortSignal) =>
    data<GitHubLabelList>(
      http.get(`/projects/${projectId}/github/labels`, {
        params: repositoryId ? { repository_id: repositoryId } : undefined,
        signal,
      }),
    ),
  // Repeated `labels` params, as FastAPI reads lists.
  listGitHubIssues: (
    projectId: string,
    page: number,
    filters: GitHubIssueFilters,
    repositoryId?: string,
    signal?: AbortSignal,
  ) =>
    data<GitHubIssuePage>(
      http.get(`/projects/${projectId}/github/issues`, {
        params: { page, ...(repositoryId ? { repository_id: repositoryId } : {}), ...filters },
        paramsSerializer: { indexes: null },
        signal,
      }),
    ),
  listUsers: () => data<User[]>(http.get('/users', { params: { limit: 500 } })),
  createUser: (body: UserCreate) => data<User>(http.post('/users', body)),
  updateUser: (id: string, body: UserUpdate) => data<User>(http.patch(`/users/${id}`, body)),
  deactivateUser: (id: string) => data<User>(http.post(`/users/${id}/deactivate`)),
  reactivateUser: (id: string) => data<User>(http.post(`/users/${id}/reactivate`)),
  listAuditEvents: (offset = 0, limit = 50) =>
    data<AuditEventPage>(http.get('/audit-events', { params: { offset, limit } })),
  getSettings: () => data<AppSettings>(http.get('/settings')),
  updateSettings: (body: AppSettingsUpdate) => data<AppSettings>(http.put('/settings', body)),
  resetSettings: () => data<AppSettings>(http.post('/settings/reset')),
  testStructuredOutput: (modelId: string) =>
    data<StructuredOutputTestResult>(http.post('/settings/structured-output/test', { model_id: modelId })),
  getAgentActions: () => data<AgentActionsCatalog>(http.get('/agent-actions')),
  listHarnesses: () => data<HarnessInfo[]>(http.get('/harnesses')),
  listModels: () => data<CatalogModel[]>(http.get('/models')),
  createModel: (body: ModelInput) => data<CatalogModel>(http.post('/models', body)),
  updateModel: (id: string, body: Omit<Partial<ModelInput>, 'harness'>) =>
    data<CatalogModel>(http.patch(`/models/${id}`, body)),
  // Needs `settings.manage`; readers of the catalog get the profile name from the model itself.
  listProviderProfiles: () => data<ProviderProfile[]>(http.get('/provider-profiles')),
  createProviderProfile: (body: ProviderProfileCreate) => data<ProviderProfile>(http.post('/provider-profiles', body)),
  updateProviderProfile: (id: string, body: ProviderProfileUpdate) =>
    data<ProviderProfile>(http.patch(`/provider-profiles/${id}`, body)),
  // 409 `provider_profile_in_use` carries `models`, the catalog models that still use the profile.
  deleteProviderProfile: (id: string) => http.delete(`/provider-profiles/${id}`).then(() => undefined),
  getModelUsage: (id: string) => data<CatalogModelUsage[]>(http.get(`/models/${id}/usage`)),
  // Unlike deleteEpic, `confirm_title` goes in the query; left out, a model in use answers 409 `model_in_use`.
  deleteModel: (id: string, confirmTitle?: string) =>
    http.delete(`/models/${id}`, { params: { confirm_title: confirmTitle } }).then(() => undefined),
  listTokens: () => data<PersonalToken[]>(http.get('/tokens')),
  createToken: (body: PersonalTokenCreate) => data<PersonalTokenIssued>(http.post('/tokens', body)),
  revokeToken: (id: string) => http.delete(`/tokens/${id}`).then(() => undefined),
  /** The user's personal GitHub token metadata; session only and never the value (D2). */
  getGitHubPat: () => data<GitHubPatStatus>(http.get('/me/github-pat')),
  saveGitHubPat: (body: GitHubPatWrite) => data<GitHubPatStatus>(http.put('/me/github-pat', body)),
  deleteGitHubPat: () => http.delete('/me/github-pat').then(() => undefined),
  /** The current user's runner machines (D12); never another user's. */
  getMyRunners: () => data<RunnersMe>(http.get('/runners/me')).then((r) => r.runners),
  updateRunner: (id: string, body: RunnerUpdate) => data<RunnerMachine>(http.patch(`/runners/${id}`, body)),
  /** "Verificar agora" on the machine: it scans its root and measures every project on demand (D5). */
  rescanRunner: (id: string) => data<RunnerMachine>(http.post(`/runners/${id}/rescan`)),
  listProjects: () => data<Project[]>(http.get('/projects')),
  getProject: (id: string) => data<Project>(http.get(`/projects/${id}`)),
  createProject: (body: ProjectCreate) => data<Project>(http.post('/projects', body)),
  updateProject: (id: string, body: ProjectUpdate) => data<Project>(http.patch(`/projects/${id}`, body)),
  listProjectRepositories: (projectId: string, options?: { includeUnlinked?: boolean }) =>
    data<ProjectRepository[]>(
      http.get(`/projects/${projectId}/repositories`, {
        params: options?.includeUnlinked ? { include_unlinked: true } : undefined,
      }),
    ),
  addProjectRepository: (projectId: string, body: ProjectRepositoryInput) =>
    data<ProjectRepository>(http.post(`/projects/${projectId}/repositories`, body)),
  updateProjectRepository: (projectId: string, repositoryId: string, body: ProjectRepositoryUpdate) =>
    data<ProjectRepository>(http.patch(`/projects/${projectId}/repositories/${repositoryId}`, body)),
  unlinkProjectRepository: (projectId: string, repositoryId: string) =>
    http.delete(`/projects/${projectId}/repositories/${repositoryId}`).then(() => undefined),

  getSlotQueue: (id: string) => data<SlotQueue>(http.get(`/projects/${id}/slot-queue`)),
  /** The project's clone on each of the current user's machines (epic 3a00a718, D12). */
  getProjectClones: (id: string) =>
    data<ProjectClones>(http.get(`/projects/${id}/clones`)).then((r) => r.machines),
  /** Project clones grouped by repository link, with fallback `machines` (D5, D13). */
  getProjectClonesGrouped: (id: string) => data<ProjectClones>(http.get(`/projects/${id}/clones`)),
  /** "Clonar": starts the clone on the machine right away; a second click returns the same request. */
  cloneProject: (id: string, runnerId: string) => data<MachineClone>(http.post(`/projects/${id}/clones/${runnerId}`)),
  /** "Clonar" for a specific repository link (D13). */
  cloneRepository: (projectId: string, repositoryId: string, runnerId: string) =>
    data<MachineClone>(http.post(`/projects/${projectId}/repositories/${repositoryId}/clones/${runnerId}`)),
  /** "Verificar agora": the machine scans its root now, so a clone made by hand is recognized (RF-26). */
  rescanMachine: (id: string, runnerId: string) =>
    data<MachineClone>(http.post(`/projects/${id}/clones/${runnerId}/rescan`)),
  /** "Verificar agora" for a specific repository link (D13). */
  rescanRepositoryMachine: (projectId: string, repositoryId: string, runnerId: string) =>
    data<MachineClone>(http.post(`/projects/${projectId}/repositories/${repositoryId}/clones/${runnerId}/rescan`)),
  /** Deletes the project's clone on the machine; `force` is confirmed with the repository name (D2, D3). */
  deleteClone: (projectId: string, runnerId: string, force = false, confirmName?: string) =>
    data<MachineClone>(
      http.delete(`/projects/${projectId}/clones/${runnerId}`, {
        data: force ? { force: true, confirm_name: confirmName } : undefined,
      }),
    ),
  /** Deletes a specific repository link's clone on the machine (D13). */
  deleteRepositoryClone: (
    projectId: string,
    repositoryId: string,
    runnerId: string,
    force = false,
    confirmName?: string,
  ) =>
    data<MachineClone>(
      http.delete(`/projects/${projectId}/repositories/${repositoryId}/clones/${runnerId}`, {
        data: force ? { force: true, confirm_name: confirmName } : undefined,
      }),
    ),
  /** The clone a card asked for, waiting for the current user's confirmation; null when there is none (D9). */
  getPendingClone: (id: string) =>
    data<{ request: CloneConfirmation | null }>(http.get(`/projects/${id}/clone-requests/pending`)).then((r) => r.request),
  /** Confirms the clone on the chosen machine (the pre-selected one without `runnerId`): only then it starts (RF-09). */
  confirmClone: (id: string, requestId: string, runnerId?: string | null) =>
    data<CloneRequestInfo>(
      http.post(`/projects/${id}/clone-requests/${requestId}/confirm`, runnerId ? { runner_id: runnerId } : undefined),
    ),
  /** Refuses the clone: the cards waiting for it fail with "Clone recusado pelo usuário" (RF-08). */
  refuseClone: (id: string, requestId: string) =>
    data<CloneRequestInfo>(http.post(`/projects/${id}/clone-requests/${requestId}/refuse`)),
  getPipeline: (id: string) => data<Pipeline>(http.get(`/projects/${id}/pipeline`)),
  updatePipeline: (id: string, body: PipelineUpdate) => data<Pipeline>(http.put(`/projects/${id}/pipeline`, body)),

  // Kanban boards (feature 026).
  listBoards: (projectId: string) => data<Board[]>(http.get(`/projects/${projectId}/boards`)),
  createBoard: (projectId: string, body: BoardCreate) => data<Board>(http.post(`/projects/${projectId}/boards`, body)),
  updateBoard: (boardId: string, body: BoardUpdate) => data<Board>(http.patch(`/boards/${boardId}`, body)),
  deleteBoard: (boardId: string) => http.delete(`/boards/${boardId}`).then(() => undefined),
  getBoardColumns: (boardId: string) => data<BoardColumns>(http.get(`/boards/${boardId}/columns`)),
  putBoardColumns: (boardId: string, body: BoardColumnsUpdate) =>
    data<BoardColumns>(http.put(`/boards/${boardId}/columns`, body)),
  getBoardPipeline: (boardId: string) => data<BoardPipeline>(http.get(`/boards/${boardId}/pipeline`)),
  putBoardPipeline: (boardId: string, columns: Record<ColumnKey, StepWrite[]>) =>
    data<BoardPipeline>(http.put(`/boards/${boardId}/pipeline`, { columns })),

  listAgents: (projectId: string) => data<Agent[]>(http.get(`/projects/${projectId}/agents`)),
  getAgent: (projectId: string, agentId: string) =>
    data<AgentDetail>(http.get(`/projects/${projectId}/agents/${agentId}`)),
  createAgent: (projectId: string, body: AgentInput) =>
    data<AgentDetail>(http.post(`/projects/${projectId}/agents`, body)),
  updateAgent: (projectId: string, agentId: string, body: Partial<AgentInput>) =>
    data<AgentDetail>(http.patch(`/projects/${projectId}/agents/${agentId}`, body)),
  deleteAgent: (projectId: string, agentId: string) =>
    http.delete(`/projects/${projectId}/agents/${agentId}`).then(() => undefined),

  listEpics: (projectId: string) => data<EpicSummary[]>(http.get(`/projects/${projectId}/epics`)),
  listArchivedEpics: (projectId: string) => data<EpicSummary[]>(http.get(`/projects/${projectId}/epics/archived`)),
  getEpic: (projectId: string, epicId: string) => data<Epic>(http.get(`/projects/${projectId}/epics/${epicId}`)),
  createEpic: (projectId: string, body: EpicInput) => data<Epic>(http.post(`/projects/${projectId}/epics`, body)),
  updateEpic: (projectId: string, epicId: string, body: Partial<EpicInput>) =>
    data<Epic>(http.patch(`/projects/${projectId}/epics/${epicId}`, body)),
  getEpicProgress: (projectId: string, epicId: string) =>
    data<EpicProgress>(http.get(`/projects/${projectId}/epics/${epicId}/progress`)),
  /** The epic's most recent card generation run, or null before the first one (epic 3d2a411e, D6). */
  getEpicCardGenerationRun: (projectId: string, epicId: string) =>
    data<AgentRun | null>(http.get(`/projects/${projectId}/epics/${epicId}/card-generation-run`)),
  /** Redacted tail of the failed primary attempt of a card generation run, on demand. */
  getEpicRunFallbackLogs: (projectId: string, epicId: string, runId: string) =>
    data<FallbackLogs>(http.get(`/projects/${projectId}/epics/${epicId}/runs/${runId}/fallback-logs`)),
  getEpicUsage: (projectId: string, epicId: string) =>
    data<EpicUsage>(http.get(`/projects/${projectId}/epics/${epicId}/usage`)),
  /** Starts the technical refinement: the conversation (a technical idea) and its initial round (feature 029). */
  startTechnical: (projectId: string, epicId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/start`)),
  /** Asks the technical agent for the summary and decisions of the open round. */
  closeTechnical: (projectId: string, epicId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/close`)),
  /** Sends decisions back to the technical agent: a review round on them (stale `revision` → technical_changed). */
  reviewTechnical: (projectId: string, epicId: string, revision: number, items: ReviewItem[]) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/review`, { revision, items })),
  /** Opens a complement round with a mandatory objective (1 to 2000 characters, AD-506). */
  complementTechnical: (projectId: string, epicId: string, objective: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/complement`, { objective })),
  /** Cancels the open complement round and its active turn; decisions and approval stay (AD-508). */
  cancelComplement: (projectId: string, epicId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/complement/cancel`)),
  /** Confirms the additive novelties as a re-approval at `revision` (stale → technical_changed, AD-509). */
  confirmTechnicalChanges: (projectId: string, epicId: string, revision: number) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/technical/confirm`, { revision })),
  /** Approves the technical epic at `revision`; its cards will go to `boardId`. */
  approveEpic: (projectId: string, epicId: string, revision: number, boardId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/approve`, { revision, board_id: boardId })),
  /** Prepares a `prepare_failed` epic again (feature 029, US4). */
  retryEpicPreparation: (projectId: string, epicId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/prepare/retry`)),
  /** Generates cards for the decisions changed since the last generation. */
  generateEpicCards: (projectId: string, epicId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/cards/generate`)),
  /** "Publicar de novo": queues the job that republishes the repository's single ADR comment on its feature PR. */
  publishEpicAdrComment: (projectId: string, epicId: string, repositoryId: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/repositories/${repositoryId}/adr-comment/publish`)),
  getDecisionVersions: (projectId: string, epicId: string, key: string) =>
    data<TechDecisionVersion[]>(http.get(`/projects/${projectId}/epics/${epicId}/decisions/${key}/versions`)),
  getEpicReport: (projectId: string, epicId: string) =>
    data<EpicReport>(http.get(`/projects/${projectId}/epics/${epicId}/report`)),
  archiveEpic: (projectId: string, epicId: string, reason: string) =>
    data<Epic>(http.post(`/projects/${projectId}/epics/${epicId}/archive`, { reason })),
  deleteEpic: (projectId: string, epicId: string, confirmTitle: string) =>
    http
      .delete(`/projects/${projectId}/epics/${epicId}`, { data: { confirm_title: confirmTitle } })
      .then(() => undefined),

  /** Cards of one board (`boardId` omitted = the default board), optionally of one epic. */
  getBoard: (projectId: string, boardId?: string, epicId?: string) =>
    data<TaskCard[]>(
      http.get(`/projects/${projectId}/board`, {
        params: { ...(boardId ? { board_id: boardId } : {}), ...(epicId ? { epic_id: epicId } : {}) },
      }),
    ),
  listEpicCards: (epicId: string) => data<TaskCard[]>(http.get(`/epics/${epicId}/cards`)),
  /** Finalized cards of the project, across boards and epics, newest archive first (UC041). */
  listArchivedCards: (projectId: string, params: ArchivedCardQuery = {}) =>
    data<ArchivedCardPage>(http.get(`/projects/${projectId}/cards/archived`, { params })),
  /** Epics and requesters that have finalized cards in the project, plus `has_unrequested` (D4). */
  getArchivedCardFilters: (projectId: string) =>
    data<ArchivedCardFilters>(http.get(`/projects/${projectId}/cards/archived/filters`)),
  /** Resolves a card of the project by its readable key (e.g. `SPEC-7`), including archived cards (D10, D11). */
  getCardByKey: (projectId: string, key: string) =>
    data<TaskCard>(http.get(`/projects/${projectId}/cards/by-key/${encodeURIComponent(key)}`)),
  createProjectCard: (projectId: string, body: CardInput) =>
    data<TaskCard>(http.post(`/projects/${projectId}/cards`, body)),
  createEpicCard: (epicId: string, body: { title: string; description: string }) =>
    data<TaskCard>(http.post(`/epics/${epicId}/cards`, body)),
  /** `boardId` of another board moves the card there (D7); without it the move stays within its board. */
  moveCard: (cardId: string, column: ColumnKey, opts: { position?: number; force?: boolean; boardId?: string } = {}) => {
    const { boardId, ...body } = opts;
    return data<TaskCard>(
      http.post(`/cards/${cardId}/move`, { column, ...body, ...(boardId ? { board_id: boardId } : {}) }),
    );
  },
  updateCard: (cardId: string, body: Partial<CardInput>) => data<TaskCard>(http.patch(`/cards/${cardId}`, body)),
  deleteCard: (cardId: string) => http.delete(`/cards/${cardId}`).then(() => undefined),
  /** Turns the card's automatic agent dispatch on or off from any non-archived column (D5). */
  setAgenticExecution: (cardId: string, agenticExecution: boolean) =>
    data<TaskCard>(http.patch(`/cards/${cardId}/agentic-execution`, { agentic_execution: agenticExecution })),
  retryCard: (cardId: string) => data<TaskCard>(http.post(`/cards/${cardId}/retry`)),
  /** Runs the whole chain of the card's current column on demand, even with the agentic flag off (RF-16, D6). */
  runCard: (cardId: string) => data<TaskCard>(http.post(`/cards/${cardId}/run`)),
  cancelCard: (cardId: string) => data<TaskCard>(http.post(`/cards/${cardId}/cancel`)),
  archiveCard: (cardId: string) => data<TaskCard>(http.post(`/cards/${cardId}/archive`)),
  getCardLogs: (cardId: string) => data<AgentRunLog[]>(http.get(`/cards/${cardId}/logs`)),
  getCardRuns: (cardId: string) => data<AgentRun[]>(http.get(`/cards/${cardId}/runs`)),
  getCardRunFallbackLogs: (cardId: string, runId: string) =>
    data<FallbackLogs>(http.get(`/cards/${cardId}/runs/${runId}/fallback-logs`)),
  getCardRunContext: (cardId: string, runId: string) =>
    data<RunContextDetail>(http.get(`/cards/${cardId}/runs/${runId}/context`)),
  getCardChain: (cardId: string) => data<CardChain>(http.get(`/cards/${cardId}/chain`)),
  getCardHandoffs: (cardId: string) => data<CardHandoffs>(http.get(`/cards/${cardId}/handoffs`)),
  getCardHandoffVersion: (cardId: string, seq: number) =>
    data<CardHandoff>(http.get(`/cards/${cardId}/handoff-versions/${seq}`)),
  /** A new human version: `agent_id` of the producer (preferred) and/or the `column_key` of an unattributed one. */
  createCardHandoff: (
    cardId: string,
    target: { agent_id?: string | null; column_key?: ColumnKey | null },
    content: HandoffContent,
  ) => data<CardHandoff>(http.post(`/cards/${cardId}/handoffs`, { ...target, content })),

  // Usage dashboard (feature 020): repeated `status` params, as FastAPI reads lists.
  getUsageSummary: (query: UsageQuery) =>
    data<UsageSummary>(http.get('/usage/summary', { params: query, paramsSerializer: { indexes: null } })),
  getHandoffMetrics: (query: HandoffMetricsQuery) =>
    data<HandoffMetricsRead>(http.get('/usage/handoff-metrics', { params: query })),
  getUsageAgents: (projectId?: string) =>
    data<UsageAgentOption[]>(http.get('/usage/agents', { params: projectId ? { project_id: projectId } : {} })),
  // Shell operating picture (feature 037): job counts, tokens today, recent activity.
  getOperationsSummary: (projectId?: string, tz?: string) =>
    data<OperationsSummary>(
      http.get('/operations/summary', { params: { ...(projectId ? { project_id: projectId } : {}), ...(tz ? { tz } : {}) } }),
    ),
  // Agent calls of a project (registro de chamadas, D7).
  getAgentCalls: (projectId: string, query: AgentCallQuery) =>
    data<AgentCallPage>(
      http.get(`/projects/${projectId}/agent-calls`, { params: query, paramsSerializer: { indexes: null } }),
    ),
  getAgentCall: (projectId: string, callId: string) =>
    data<AgentCallDetail>(http.get(`/projects/${projectId}/agent-calls/${callId}`)),
  getAgentCallGroups: (projectId: string, query: Pick<AgentCallQuery, 'from' | 'to' | 'tz'>) =>
    data<AgentCallGroupList>(http.get(`/projects/${projectId}/agent-call-groups`, { params: query })),
  // Saves the current decision of a group (D9); `none` clears it, and the API answers null.
  saveAgentCallTriage: (projectId: string, body: AgentCallTriageWrite) =>
    data<AgentCallTriage | null>(http.put(`/projects/${projectId}/agent-call-groups/triage`, body)),
  /** Runs only this step of the chain (Play, epic 76be5000, D2). */
  runCardStep: (cardId: string, stepIndex: number, agentId: string) =>
    data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/run`, { agent_id: agentId })),
  restartCardStep: (cardId: string, stepIndex: number, agentId: string) =>
    data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/restart`, { agent_id: agentId })),
  stopCardStep: (cardId: string, stepIndex: number, agentId: string) =>
    data<TaskCard>(http.post(`/cards/${cardId}/steps/${stepIndex}/stop`, { agent_id: agentId })),

  // Discover (feature 019, contracts/discover-api.md).
  /** `status` goes as a repeated parameter (`status=a&status=b`), as the API expects. */
  listIdeas: (projectId: string, params: IdeaQuery & { limit?: number; offset?: number } = {}) =>
    data<IdeaPage>(http.get(`/projects/${projectId}/ideas`, { params, paramsSerializer: { indexes: null } })),
  getIdea: (ideaId: string) => data<Idea>(http.get(`/ideas/${ideaId}`)),
  /** Fallback metadata of the idea's turns that triggered fallback, omitting usage, cost and logs (D6). */
  getIdeaTurnFallbacks: (ideaId: string) => data<IdeaTurnFallback[]>(http.get(`/ideas/${ideaId}/turn-fallbacks`)),
  /** On-demand redacted tail logs (up to 256 KB) of a turn's failed primary attempt (D6). */
  getIdeaTurnFallbackLogs: (ideaId: string, turnId: string) =>
    data<FallbackLogs>(http.get(`/ideas/${ideaId}/turns/${turnId}/fallback-logs`)),
  createIdea: (projectId: string, text: string) => data<Idea>(http.post(`/projects/${projectId}/ideas`, { text })),
  /** Edits the text of an `awaiting` idea; `expectedRevision` is the `context_revision` the editor read. */
  updateIdeaText: (ideaId: string, text: string, expectedRevision: number) =>
    data<Idea>(http.patch(`/ideas/${ideaId}`, { text, expected_revision: expectedRevision })),
  /**
   * Renames an idea that is `awaiting` or `refining`; `expectedTitle` is the title the editor read (409
   * `idea_title_changed` with `current_title` when it moved, 409 `idea_not_refining` when the idea is over).
   */
  updateIdeaTitle: (ideaId: string, title: string, expectedTitle: string) =>
    data<Idea>(http.put(`/ideas/${ideaId}/title`, { title, expected_title: expectedTitle })),
  /**
   * Starts the refinement of an `awaiting` idea (202): the only trigger of the agent. `expectedRevision` is the
   * `context_revision` the confirmation summarized; 409 `idea_changed` when the text or context moved since.
   */
  startIdeaRefinement: (ideaId: string, expectedRevision: number) =>
    data<Idea>(http.post(`/ideas/${ideaId}/start`, { expected_revision: expectedRevision })),
  /** Attaches Markdown files to an `awaiting` idea in one request; the ones refused come back in `rejected`. */
  addIdeaFiles: (ideaId: string, files: IdeaFileInput[]) =>
    data<IdeaFilesAdded>(http.post(`/ideas/${ideaId}/files`, { files })),
  /** Attaches a reference link to an `awaiting` idea (201); the address is only stored, never opened. */
  addIdeaLink: (ideaId: string, link: IdeaLinkInput) => data<Idea>(http.post(`/ideas/${ideaId}/links`, link)),
  /** Removes a link of an `awaiting` idea; answers with the idea. */
  removeIdeaLink: (ideaId: string, linkId: string) => data<Idea>(http.delete(`/ideas/${ideaId}/links/${linkId}`)),
  /** A file of the idea's context with its content, at any stage of the idea. */
  getIdeaFile: (ideaId: string, fileId: string) => data<IdeaFileContent>(http.get(`/ideas/${ideaId}/files/${fileId}`)),
  /** Takes a file out of the context of an `awaiting` idea: 404 when it is already gone, 409 once the idea started. */
  deleteIdeaFile: (ideaId: string, fileId: string) => data<Idea>(http.delete(`/ideas/${ideaId}/files/${fileId}`)),
  sendIdeaMessage: (ideaId: string, text: string) => data<Idea>(http.post(`/ideas/${ideaId}/messages`, { text })),
  answerIdeaQuestions: (ideaId: string, questionMessageId: string, answers: DiscoverAnswer[]) =>
    data<Idea>(http.post(`/ideas/${ideaId}/answers`, { question_message_id: questionMessageId, answers })),
  retryIdeaMessage: (ideaId: string, messageId: string) =>
    data<Idea>(http.post(`/ideas/${ideaId}/messages/${messageId}/retry`)),
  retryIdeaTurn: (ideaId: string, turnId: string) => data<Idea>(http.post(`/ideas/${ideaId}/turns/${turnId}/retry`)),
  restartPreview: (ideaId: string, messageId: string) =>
    data<RestartPreview>(http.get(`/ideas/${ideaId}/messages/${messageId}/restart-preview`)),
  restartIdea: (ideaId: string, messageId: string) =>
    data<Idea>(http.post(`/ideas/${ideaId}/messages/${messageId}/restart`)),
  cancelIdeaTurn: (ideaId: string, turnId: string) => data<Idea>(http.post(`/ideas/${ideaId}/turns/${turnId}/cancel`)),
  closeIdea: (ideaId: string) => data<Idea>(http.post(`/ideas/${ideaId}/close`)),
  confirmIdea: (ideaId: string, body: IdeaConfirm) => data<IdeaConfirmed>(http.post(`/ideas/${ideaId}/confirm`, body)),
  discardIdea: (ideaId: string) => data<Idea>(http.post(`/ideas/${ideaId}/discard`)),

  // Personal notes (/api/v1/notes, epic bc12fa44, D3).
  listNotes: (params: NoteListParams = {}) => {
    const clean: Record<string, string | number | boolean> = {};
    if (params.status) clean.status = params.status;
    if (params.project_id) clean.project_id = params.project_id;
    if (params.unassigned_only) clean.unassigned_only = true;
    if (params.include_unassigned) clean.include_unassigned = true;
    if (params.limit !== undefined) clean.limit = params.limit;
    if (params.offset !== undefined) clean.offset = params.offset;
    return data<NotePage>(http.get('/notes', { params: clean }));
  },
  getNote: (noteId: string) => data<Note>(http.get(`/notes/${noteId}`)),
  createNote: (body: NoteCreate) => data<Note>(http.post('/notes', body)),
  updateNote: (noteId: string, body: NoteUpdate) => data<Note>(http.patch(`/notes/${noteId}`, body)),
  archiveNote: (noteId: string) => data<Note>(http.post(`/notes/${noteId}/archive`)),
  reopenNote: (noteId: string) => data<Note>(http.post(`/notes/${noteId}/reopen`)),
};
