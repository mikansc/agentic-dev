/** Key of a column of a board: a default key below, or `c_<8 hex>` for columns added later (feature 026). */
export type ColumnKey = string;

/** The columns every board starts with; their keys never change. Other columns come from the server. */
export const DEFAULT_COLUMN_KEYS = ['backlog', 'todo', 'doing', 'review', 'staging', 'production'] as const;
export type DefaultColumnKey = (typeof DEFAULT_COLUMN_KEYS)[number];
export const INITIAL_COLUMN_KEY = 'backlog';
export const FINAL_COLUMN_KEY = 'production';

/** Names the default columns start with (boards may rename them; the server has the current name). */
export const DEFAULT_COLUMN_LABELS: Record<DefaultColumnKey, string> = {
  backlog: 'Backlog',
  todo: 'To Do',
  doing: 'Doing',
  review: 'Review',
  staging: 'Staging',
  production: 'Production',
};

/** Name of a column when only its key is known (archived reports, older snapshots). */
export function columnLabel(key: ColumnKey): string {
  return DEFAULT_COLUMN_LABELS[key as DefaultColumnKey] ?? key;
}

export type ColumnRole = 'initial' | 'final' | 'free';

/** A Kanban board of a project (feature 026); exactly one is the default. */
export interface Board {
  id: string;
  project_id: string;
  /** Immutable, 2-10 letters A-Z: forms the card keys (SPEC-7) and the board's URLs. */
  prefix: string;
  name: string;
  description: string | null;
  is_default: boolean;
  /** Non-archived cards on the board. */
  active_cards: number;
  created_at: string;
}

export interface BoardColumn {
  key: ColumnKey;
  name: string;
  description: string | null;
  role: ColumnRole;
  auto_advance: boolean;
  /** Handoff between columns (feature 027): the last agent leaves a summary for the next consuming column. */
  handoff_produces: boolean;
  /** The first agent receives the handoff of the last other column that produced one. */
  handoff_consumes: boolean;
  active_cards: number;
}

export interface BoardColumns {
  columns_version: number;
  columns: BoardColumn[];
}

/** Agents of each active column of a board, by column key. */
export interface BoardPipeline {
  columns: Record<ColumnKey, PipelineStep[]>;
}

/** The board a delivery's cards go to when it enters Execution. */
export interface BoardRef {
  id: string;
  prefix: string;
  name: string;
}

export interface ExecutionPreview {
  board: BoardRef;
  card_count: number;
}

/** Key of a phase in the project's configuration; names come from the server (GET /phases). */
export type DeliveryPhase = string;
export const TASK_BREAKDOWN = 'task_breakdown';
export const EXECUTION = 'execution';

export interface ProjectPhase {
  key: DeliveryPhase;
  name: string;
  /** Short text shown on the phase card in Pipelines only (feature 023). */
  description: string | null;
  position: number;
  /** Task Breakdown and Execution: renamable, never removed or moved. */
  fixed: boolean;
  agent_count: number;
}

export interface PhaseConfig {
  version: number;
  editable: boolean;
  active_deliveries: number;
  phases: ProjectPhase[];
}

export type CardStatus =
  | 'idle'
  | 'queued'
  /** Runner online but every slot busy (feature 028): starts on its own when a slot frees. */
  | 'waiting_slot'
  | 'running'
  | 'ready_for_review'
  | 'success'
  | 'failed'
  | 'runner_disconnected'
  | 'cancelled';

export type StageStatus = 'draft' | 'waiting_slot' | 'running' | 'approved' | 'failed';
export type LogStream = 'stdout' | 'stderr' | 'system';

export type PipelineScope = 'phase' | 'column' | 'discover';

export interface AgentInput {
  name: string;
  description: string;
  model: string | null;
  prompt: string;
  skills: string[];
  command: string | null;
  can_write: boolean;
}

export interface Agent extends AgentInput {
  id: string;
  project_id: string;
  version: number;
  usage_count: number;
  created_at: string;
  updated_at: string;
}

export interface AgentUsage {
  scope: PipelineScope;
  target: DeliveryPhase | ColumnKey;
  /** Phase name for phase pipelines, column name for column pipelines. */
  target_name: string;
  position: number;
  /** Board of a column usage (feature 026); null for phases and discover. */
  board_id?: string | null;
  board_prefix?: string | null;
  board_name?: string | null;
}

export interface AgentDetail extends Agent {
  usages: AgentUsage[];
}

export interface AgentSummary {
  name: string;
  model: string | null;
  skills: string[];
  can_write: boolean;
}

export interface PipelineStep {
  agent_id: string;
  chain_previous: boolean;
  agent?: AgentSummary;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  repo_url: string;
  default_branch: string;
  created_at: string;
  updated_at: string;
  runner_token_prefix: string | null;
  runner_online: boolean;
  runners: string[];
  /** Card and phase jobs each runner executes at once, each in its own worktree (feature 028, 1..8). */
  max_parallel: number;
  /** Shell command run inside each new worktree before the agents (feature 028); null = none. */
  worktree_setup_command: string | null;
}

/** Fields editable after creation (PATCH /projects/{id}). */
export interface ProjectUpdate {
  name?: string;
  description?: string | null;
  max_parallel?: number;
  /** Empty text or null removes the command. */
  worktree_setup_command?: string | null;
}

/** One item waiting for a free runner slot (feature 028); `position` starts at 1 and is project-wide. */
export type SlotQueueItem =
  | { kind: 'card'; card_id: string; board_id: string; position: number }
  | { kind: 'stage'; delivery_id: string; phase: DeliveryPhase; position: number };

/** GET /projects/{id}/slot-queue. */
export interface SlotQueue {
  items: SlotQueueItem[];
}

/** Broadcast to the project whenever the slot queue changes; same items as GET /slot-queue. */
export interface SlotQueueEvent extends SlotQueue {
  type: 'SLOT_QUEUE';
  project_id: string;
}

export interface ProjectCreated extends Project {
  runner_token: string;
}

export interface Pipeline {
  /** Refinement phases in the project's order (Execution's agents live in the columns of each board). */
  phases: { key: DeliveryPhase; name: string; steps: PipelineStep[] }[];
  /** Agent that refines ideas in Discover (feature 019): at most one step; empty = none linked. */
  discover?: PipelineStep[];
}

export interface TaskCard {
  id: string;
  project_id: string;
  delivery_id: string | null;
  board_id: string;
  number: number;
  /** Readable key, e.g. SPEC-7 (feature 026). */
  key: string;
  title: string;
  description: string;
  column: ColumnKey;
  position: number;
  status: CardStatus;
  branch_name: string | null;
  commit_hash: string | null;
  last_summary: string | null;
  last_error: string | null;
  current_job_id: string | null;
  /** Chain step a queued restart resumes from (feature 016); null = the whole chain. */
  resume_step_index: number | null;
  is_archived: boolean;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

/** Body of the card form: creating a card, or the fields of an edit (feature 014). */
export interface CardInput {
  title: string;
  description: string;
  /** null = standalone card. */
  delivery_id: string | null;
  /** Board of a new card (feature 026); omitted = the default board. */
  board_id?: string;
}

export interface Stage {
  id: string;
  phase: DeliveryPhase;
  status: StageStatus;
  content: string;
  artifacts: { tasks?: { title: string; description: string }[]; error?: string | null; [key: string]: unknown };
  updated_at: string;
}

export interface DeliverySummary {
  id: string;
  project_id: string;
  title: string;
  objective: string;
  phase: DeliveryPhase;
  phase_name: string;
  /** Set while the delivery is archived (read-only); all three are null otherwise. */
  archived_at: string | null;
  archived_by: string | null;
  archived_by_id?: string | null;
  /** Archived before user accounts (feature 012); absent in report snapshots taken before it. */
  archived_by_legacy?: boolean;
  archive_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface Delivery extends DeliverySummary {
  stages: Stage[];
  cards: TaskCard[];
  /** Idea whose Discover conversation produced this delivery (feature 019). */
  source_idea_id?: string | null;
  /** Only in the answer to the advance into Execution: the board the cards went to. */
  execution_board?: BoardRef | null;
}

export interface AgentRunLog {
  job_id: string;
  column: ColumnKey;
  seq: number;
  stream: LogStream;
  chunk: string;
  created_at: string;
}

export type AgentRunStatus = 'pending' | 'running' | 'success' | 'failed' | 'cancelled' | 'skipped';

export interface RunWarning {
  code: 'write_attempt' | 'chain_input_truncated' | 'permission_denied' | 'handoff_truncated' | string;
  detail: string;
}

/** Named permissions granted by the backend (GET /me); the UI decides only on these. */
export type Permission = 'delivery.delete' | 'settings.manage' | 'users.manage';

export type TokenScope = 'read' | 'write';
export type TokenState = 'active' | 'expired' | 'revoked';

export type UserRole = 'admin' | 'member';

/** The signed-in user (GET /me): a pre-registered user linked to a GitHub account (feature 012). */
export interface Me {
  id: string;
  /** Same as github_login; keys per-user preferences. */
  username: string;
  github_login: string;
  name: string | null;
  email: string;
  avatar_url: string | null;
  role: UserRole;
  is_root: boolean;
  is_admin: boolean;
  permissions: Permission[];
  /** How this request authenticated; display only. */
  auth_method: 'session' | 'token';
  token_scope: TokenScope | null;
}

/** A repository the user can pick: visible to them through an installation of the GitHub App. */
export interface GitHubRepository {
  full_name: string;
  html_url: string;
  default_branch: string;
  private: boolean;
  owner: string;
}

export interface GitHubRepositoryList {
  repositories: GitHubRepository[];
  /** Where to install or configure the App when a repository is missing. */
  install_url: string;
  truncated: boolean;
}

export type RepositoryAccess = 'granted' | 'denied' | 'unknown';

export type UserStatus = 'pending' | 'active' | 'disabled';

/** Who did something, in user lists and the audit trail. */
export interface UserRef {
  id: string;
  email: string;
  github_login: string | null;
}

/** A user pre-registered by an admin; linked to GitHub on the first sign-in (feature 012). */
export interface User {
  id: string;
  email: string;
  github_login: string | null;
  name: string | null;
  avatar_url: string | null;
  role: UserRole;
  status: UserStatus;
  is_root: boolean;
  invited_by: UserRef | null;
  created_at: string;
  last_login_at: string | null;
}

export interface UserCreate {
  email: string;
  role: UserRole;
}

export interface UserUpdate {
  email?: string;
  role?: UserRole;
}

export type AuditEventType =
  | 'login'
  | 'login_refused'
  | 'logout'
  | 'account_linked'
  | 'user_created'
  | 'email_changed'
  | 'role_changed'
  | 'user_disabled'
  | 'user_reactivated'
  | 'root_created';

export interface AuditEvent {
  id: string;
  created_at: string;
  type: AuditEventType;
  actor: UserRef | null;
  target: UserRef | null;
  github_login: string | null;
  reason: string | null;
  details: Record<string, unknown>;
}

export interface AuditEventPage {
  items: AuditEvent[];
  next_offset: number | null;
}

/** Personal access token used by API clients such as the MCP server; never includes the value. */
export interface PersonalToken {
  id: string;
  name: string;
  scope: TokenScope;
  /** "agd_pat_" + the first 6 random characters. */
  token_prefix: string;
  created_at: string;
  /** null = never expires. */
  expires_at: string | null;
  last_used_at: string | null;
  revoked_at: string | null;
  state: TokenState;
}

/** Response of POST /tokens: the only time the value is returned. */
export interface PersonalTokenIssued extends PersonalToken {
  token: string;
}

export interface PersonalTokenCreate {
  name: string;
  scope: TokenScope;
  /** null = never expires. */
  expires_in_days: 30 | 90 | null;
}

// 'unarchive' only appears in history recorded before archiving became permanent.
export type ArchiveAction = 'archive' | 'unarchive';

export interface ArchiveEvent {
  action: ArchiveAction;
  reason: string | null;
  actor: string;
  actor_id?: string | null;
  /** Recorded before user accounts (feature 012); absent in report snapshots taken before it. */
  actor_legacy?: boolean;
  phase: DeliveryPhase;
  phase_name: string;
  created_at: string;
}

/** Latest result of one agent in a phase or in a card's column. */
export interface RunResult {
  agent_id: string | null;
  agent_name: string;
  scope: PipelineScope;
  target: string;
  target_name: string;
  step_index: number;
  status: AgentRunStatus;
  output: string;
  error: string | null;
  warnings: RunWarning[];
  skills_called: string[];
  started_at: string | null;
  finished_at: string | null;
}

export interface StageReport {
  phase: DeliveryPhase;
  name: string;
  position: number;
  status: StageStatus | 'not_started';
  content: string;
  artifacts: Record<string, unknown>;
  latest_runs: RunResult[];
}

export interface RunSummaryItem {
  scope: PipelineScope;
  target: string;
  target_name: string;
  total: number;
  success: number;
  failed: number;
  cancelled: number;
  skipped: number;
  duration_seconds: number;
}

export interface CardReport {
  id: string;
  title: string;
  column: ColumnKey;
  /** Name of the column on the card's board; missing in reports archived before feature 026. */
  column_name?: string | null;
  status: CardStatus;
  branch_name: string | null;
  commit_hash: string | null;
  archived_at: string | null;
  latest_runs: RunResult[];
}

export interface DeliveryReport {
  delivery: DeliverySummary;
  project: { id: string; name: string };
  archive: ArchiveEvent | null;
  archive_history: ArchiveEvent[];
  stages: StageReport[];
  run_summary: RunSummaryItem[];
  cards: CardReport[];
}

export interface AgentRun {
  id: string;
  job_id: string;
  card_id: string | null;
  delivery_id: string | null;
  scope: PipelineScope;
  target: string;
  step_index: number;
  agent_id: string | null;
  agent_snapshot: {
    name: string;
    model: string | null;
    prompt: string;
    skills: string[];
    command: string | null;
    can_write: boolean;
    version: number;
  };
  chained_input: string | null;
  output: string;
  skills_called: string[];
  warnings: RunWarning[];
  status: AgentRunStatus;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  /** Claude usage (feature 020); null or absent when the run has none recorded. */
  usage?: RunUsage | null;
  /** The handoff version the run's first agent received (feature 027). */
  consumed_handoff?: { id: string; column_key: ColumnKey; version: number } | null;
}

// ---------- column handoff (feature 027) ----------

export interface HandoffContent {
  summary: string;
  decisions: string[];
  pending: string[];
  risks: string[];
}

export type HandoffOrigin = 'agent' | 'human';

export interface CardHandoff {
  id: string;
  column_key: ColumnKey;
  column_name: string;
  version: number;
  origin: HandoffOrigin;
  agent_run_id: string | null;
  edited_by: { id: string; name: string | null; github_login: string | null } | null;
  created_at: string;
  content: HandoffContent;
}

export interface CardHandoffColumn {
  column_key: ColumnKey;
  column_name: string;
  latest: CardHandoff;
  versions: { version: number; origin: HandoffOrigin; created_at: string }[];
}

export interface CardHandoffs {
  /** Active columns of the card's board that produce a handoff. */
  producers: { key: ColumnKey; name: string }[];
  /** One entry per column with a version, most recent first. */
  columns: CardHandoffColumn[];
}

export type ChainStepStatus = AgentRunStatus | 'not_run';

/** One agent of the card's column chain, with its latest run and the actions allowed on it (feature 016). */
export interface ChainStep {
  step_index: number;
  agent_id: string;
  agent: AgentSummary;
  agent_version: number;
  chain_previous: boolean;
  latest_run: AgentRun | null;
  status: ChainStepStatus;
  can_restart: boolean;
  can_stop: boolean;
  restart_blocked_reason: string | null;
}

export interface CardChain {
  card_id: string;
  column: ColumnKey;
  column_name: string;
  card_status: CardStatus;
  current_job_id: string | null;
  resume_step_index: number | null;
  steps: ChainStep[];
}

/** Human label of a pipeline position, e.g. "Discovery #1" or "Doing #2". */
export function usageLabel(usage: AgentUsage): string {
  if (usage.scope === 'discover') return 'Discover';
  const name = usage.target_name || usage.target;
  // Columns are per board (feature 026): "Speckit · Doing #2".
  const board = usage.scope === 'column' && usage.board_name ? `${usage.board_name} · ` : '';
  return `${board}${name} #${usage.position + 1}`;
}

export type ServerEvent =
  | { type: 'RUNNER_STATUS'; project_id: string; online: boolean; runners: string[] }
  | { type: 'CARD_UPDATED'; card: TaskCard }
  | { type: 'LOG_STREAM'; task_id: string; job_id: string | null; stream: LogStream; chunk: string }
  | { type: 'STAGE_LOG'; delivery_id: string; phase: DeliveryPhase; stream: LogStream; chunk: string }
  | { type: 'DELIVERY_UPDATED'; delivery_id: string; phase: DeliveryPhase; archived: boolean }
  | { type: 'PHASES_UPDATED'; project_id: string; version: number }
  | { type: 'DELIVERY_DELETED'; delivery_id: string }
  | { type: 'CARD_DELETED'; card_id: string; delivery_id: string | null }
  | { type: 'AGENT_RUN_UPDATED'; run: AgentRun }
  | { type: 'AGENTS_CHANGED'; project_id: string }
  | { type: 'BOARDS_UPDATED'; project_id: string }
  | { type: 'CARD_HANDOFF'; card_id: string; column_key: ColumnKey; version: number }
  | SlotQueueEvent
  | DiscoverUpdatedEvent
  | DiscoverLogEvent
  | { type: 'PONG' };

/** Default columns that have a next column, so auto-advance applies (every one but production). */
export type AdvanceableColumn = Exclude<DefaultColumnKey, 'production'>;

/** Instance-wide settings in effect (GET /settings). */
export interface AppSettings {
  /** The saved name, or AGENTIC_APP_NAME when none is saved. */
  instance_name: string;
  /** Auto-advance copied into the columns of each board created afterwards (feature 026). */
  new_project_auto_advance: Record<AdvanceableColumn, boolean>;
}

/** Body of PUT /settings: both fields, always. */
export type AppSettingsUpdate = AppSettings;

// --- Discover (feature 019): ideas refined in a chat with the project's discover agent. ---

export type IdeaStatus = 'refining' | 'closed' | 'discarded';

export interface IdeaSummary {
  id: string;
  project_id: string;
  title: string;
  status: IdeaStatus;
  created_at: string;
  /** Last activity. */
  updated_at: string;
  delivery_id: string | null;
  has_active_turn: boolean;
}

export interface IdeaPage {
  items: IdeaSummary[];
  next_offset: number | null;
}

export interface DiscoverOption {
  label: string;
  description: string;
  recommended?: boolean;
}

export interface DiscoverQuestion {
  question: string;
  header: string;
  options: DiscoverOption[];
  multiSelect: boolean;
}

export interface DiscoverAnswer {
  /** Position of the question in the card. */
  index: number;
  selected: string[];
  other?: string | null;
}

export type IdeaMessageAuthor = 'user' | 'agent' | 'system';
export type IdeaMessageKind = 'text' | 'questions' | 'answers' | 'error' | 'prd_status';
export type IdeaMessageState = 'normal' | 'interrupted' | 'failed';
export type PrdStatus = 'generating' | 'ready' | 'failed';

export interface QuestionsPayload {
  questions: DiscoverQuestion[];
  answered: boolean;
}

export interface AnswersPayload {
  question_message_id: string;
  answers: DiscoverAnswer[];
}

export interface PrdStatusPayload {
  status: PrdStatus;
}

export interface IdeaMessage {
  id: string;
  seq: number;
  author: IdeaMessageAuthor;
  kind: IdeaMessageKind;
  body: string | null;
  payload: QuestionsPayload | AnswersPayload | PrdStatusPayload | null;
  state: IdeaMessageState;
  turn_id: string | null;
  created_at: string;
}

export type IdeaTurnKind = 'chat' | 'close';
export type IdeaTurnStatus = 'running' | 'succeeded' | 'failed' | 'cancelled';

export interface IdeaTurn {
  id: string;
  kind: IdeaTurnKind;
  status: IdeaTurnStatus;
  agent_name: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface IdeaDraft {
  title: string;
  objective: string;
  prd: string;
  drafted_at: string;
}

export interface Idea extends IdeaSummary {
  initial_text: string;
  /** Ordered by seq. */
  messages: IdeaMessage[];
  /** The turn the agent is working on; the only source of the "thinking" state. */
  active_turn: IdeaTurn | null;
  draft: IdeaDraft | null;
  closed_at: string | null;
  discarded_at: string | null;
}

export interface IdeaConfirm {
  title: string;
  objective: string;
  prd: string;
}

export interface IdeaConfirmed {
  idea: Idea;
  delivery_id: string;
}

export interface DiscoverUpdatedEvent {
  type: 'DISCOVER_UPDATED';
  idea_id: string;
}

export interface DiscoverLogEvent {
  type: 'DISCOVER_LOG';
  idea_id: string;
  turn_id: string;
  chunk: string;
}

// ---------- usage (feature 020, contracts/usage-api.md) ----------

export type UsageState = 'complete' | 'partial' | 'none';
export type UsageSource = 'card' | 'stage' | 'discover';
export type UsageRunStatus = 'success' | 'failed' | 'cancelled';
export type UsageGranularity = 'day' | 'week' | 'month';

export interface TokenTotals {
  input: number;
  output: number;
  cache_read: number;
  cache_write: number;
  total: number;
}

export interface UsageTotals {
  cost_usd: number | null;
  tokens: TokenTotals;
  runs: number;
  runs_with_cost: number;
  avg_cost_per_run: number | null;
  no_data_runs: number;
}

export interface UsageBucket {
  start: string;
  cost_usd: Record<string, number>;
  tokens: Record<string, number>;
}

export interface UsageAgentVersion {
  version: number | null;
  runs: number;
  avg_cost_per_run: number | null;
}

export interface UsageAgentRow {
  key: string;
  agent_id: string | null;
  name: string;
  project_id: string;
  project_name: string;
  deleted: boolean;
  cost_usd: number | null;
  tokens: TokenTotals;
  runs: number;
  avg_cost_per_run: number | null;
  avg_duration_ms: number | null;
  avg_num_turns: number | null;
  no_data_runs: number;
  versions: UsageAgentVersion[];
}

export interface UsageModelRow {
  model: string;
  cost_usd: number | null;
  tokens: TokenTotals;
}

export interface UsageSummary {
  data_since: string | null;
  range: { from: string; to: string; tz: string; granularity: UsageGranularity };
  totals: UsageTotals;
  series: { series_keys: string[]; buckets: UsageBucket[] };
  agents: UsageAgentRow[];
  models: UsageModelRow[];
}

export interface UsageAgentOption {
  key: string;
  name: string;
  project_id: string;
  project_name: string;
  deleted: boolean;
}

export interface UsageQuery {
  from: string;
  to: string;
  tz: string;
  project_id?: string;
  agent?: string;
  source?: UsageSource;
  status?: UsageRunStatus[];
}

export interface RunModelUsage {
  model: string;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: number | null;
}

/** Usage of one agent run (US3); null when the run has no record (pending, skipped, older). */
export interface RunUsage {
  state: UsageState;
  input_tokens: number;
  output_tokens: number;
  cache_read_tokens: number;
  cache_write_tokens: number;
  cost_usd: number | null;
  duration_ms: number | null;
  num_turns: number | null;
  models: RunModelUsage[];
}
