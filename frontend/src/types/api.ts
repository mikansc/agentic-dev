import type { AgentTagColor } from '../components/ui/badge';

/** Key of a column of a board: a default key below, or `c_<8 hex>` for columns added later (feature 026). */
export type ColumnKey = string;

/**
 * The columns a NEW board starts with. Which column is the initial or the final one is the column's `role`, chosen
 * per board: no rule reads these keys (issue #681).
 */
export const DEFAULT_COLUMN_KEYS = ['backlog', 'todo', 'doing', 'review', 'staging', 'production'] as const;
export type DefaultColumnKey = (typeof DEFAULT_COLUMN_KEYS)[number];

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
  /** Default repository link for new cards on this board; null leaves resolution to the project (D7). */
  default_repository_id?: string | null;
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
  /** Final column only: merge the epic card's PR on entering it. */
  auto_merge: boolean;
  /** Final column only: archive the card on a successful run, or on entering it without agents. */
  auto_archive: boolean;
  /** At most one column per board: open or reuse the card's PR before its agents run. */
  open_pr: boolean;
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

/** A board referenced by another resource, e.g. the target board of an epic. */
export interface BoardRef {
  id: string;
  prefix: string;
  name: string;
}

export type CardStatus =
  | 'idle'
  | 'queued'
  /** Runner online but every slot busy (feature 028): starts on its own when a slot frees. */
  | 'waiting_slot'
  /** Runner online but without the project's clone (epic 3a00a718, D2): starts on its own once cloned. */
  | 'waiting_clone'
  | 'running'
  | 'ready_for_review'
  | 'success'
  | 'failed'
  | 'runner_disconnected'
  | 'cancelled';

export type LogStream = 'stdout' | 'stderr' | 'system';

/** `phase`: runs of the delivery phases removed by feature 029, kept in history and reports. */
export type PipelineScope = 'column' | 'discover' | 'technical' | 'card_generation' | 'phase';

export type ProviderKind =
  | 'anthropic'
  | 'openai'
  | 'gemini'
  | 'deepseek'
  | 'openrouter'
  | 'ollama'
  | 'openai_compatible';

export type ModelHarness = 'claude' | 'agy' | 'codex' | 'litellm';

/** Reasoning effort levels, in the canonical order declared by the backend harness registry. */
export type EffortLevel = 'none' | 'minimal' | 'low' | 'medium' | 'high' | 'xhigh' | 'max';

export type HarnessKind = 'cli' | 'api';
export type HarnessProfilePolicy = 'none' | 'optional' | 'required';

export interface HarnessInfo {
  id: ModelHarness;
  label: string;
  description: string;
  kind: HarnessKind;
  profile_policy: HarnessProfilePolicy;
  allowed_providers: ProviderKind[] | null;
  supports_structured_output: boolean;
  effort_levels: EffortLevel[];
}

export type InstructorMode = 'auto' | 'tools' | 'json' | 'md_json';

/** The model of an agent as its readers see it. */
export interface ModelRef {
  id: string;
  title: string;
  identifier: string;
  harness?: ModelHarness;
  /** Levels the model accepts; `[]` means no level at all (D13). */
  available_efforts?: EffortLevel[];
}

/** An entry of the instance's model catalog. `usage_count` is for display: decisions read GET /models/{id}/usage. */
export interface CatalogModel extends ModelRef {
  harness: ModelHarness;
  available_efforts: EffortLevel[];
  instructor_mode?: InstructorMode;
  /** Only the profile's id and name reach readers; its URL and token need `settings.manage`. */
  provider_profile_id: string | null;
  provider_profile_name: string | null;
  /** USD per million tokens. Decimals travel as strings; both are set or neither. */
  input_price_per_mtok: string | null;
  output_price_per_mtok: string | null;
  usage_count: number;
  used_in_settings?: boolean;
  /** Agents whose effort or fallback effort was cleared by the edit that returned this entry (D4). */
  adjusted_agents?: number;
  created_at: string;
  updated_at: string;
}

export interface ModelInput {
  title: string;
  identifier: string;
  harness: ModelHarness;
  instructor_mode?: InstructorMode;
  provider_profile_id?: string | null;
  input_price_per_mtok?: string | null;
  output_price_per_mtok?: string | null;
  /** Left out on creation when empty; `[]` on PATCH clears the list (D12). */
  available_efforts?: EffortLevel[];
}

/** A provider profile as the API returns it (admins only): whether a token is set, never the token (D1). */
export interface ProviderProfile {
  id: string;
  name: string;
  provider?: ProviderKind;
  base_url: string | null;
  token_configured: boolean;
  created_at: string;
  updated_at: string;
}

/** Body of POST /provider-profiles. */
export interface ProviderProfileCreate {
  name: string;
  provider?: ProviderKind;
  base_url?: string | null;
  token: string;
}

/** Body of PATCH /provider-profiles/{id}: `token` is left out unless a new one was typed. */
export type ProviderProfileUpdate = Partial<ProviderProfileCreate>;

/** A catalog model that uses a provider profile, listed when the profile cannot be deleted. */
export interface ProviderProfileModelRef {
  id: string;
  title: string;
  identifier: string;
}

/** How an agent uses a catalog model: as its main model or as its fallback (epic f80aaa16, D6). */
export type CatalogModelUsageRole = 'primary' | 'fallback';

/** One link of an agent to a model; an agent with the model in both roles comes as two entries. */
export interface CatalogModelUsage {
  project_id: string | null;
  project_name: string | null;
  agent_id: string;
  agent_name: string;
  role: CatalogModelUsageRole;
}

/** Default handoff fields an agent can read or deliver (epic 04edd5a0, D1). */
export type ContextDefaultField = 'summary' | 'decisions' | 'pending' | 'risks' | 'refs';

/** A free field the agent delivers; `key` is unique per agent and `max_chars` follows contracts/context-limits.json. */
export interface ContextExtra {
  key: string;
  description: string;
  max_chars: number;
}

/** What an agent reads and delivers on Kanban cards (`ContextManifest`, schema_version 1). */
export interface ContextManifest {
  schema_version: 1;
  read: {
    card: boolean;
    epic: boolean;
    scope: boolean;
    source: 'all_producers' | 'previous_step';
    default_fields: ContextDefaultField[];
    /** Keys of the extras of other agents this one subscribes to. */
    extras: string[];
  };
  /** `null`: the agent delivers no handoff. */
  produce: { default_fields: ContextDefaultField[]; extras: ContextExtra[] } | null;
}

export interface AgentInput {
  name: string;
  description: string;
  model_id: string | null;
  prompt: string;
  skills: string[];
  /** MCP operations the agent selected (catalog names); empty by default (epic 1cc2aba3, D4). */
  actions: string[];
  /** Actions of a partially selected group switched off on purpose (epic 94ba4cc2, D1). */
  declined_actions: string[];
  command: string | null;
  can_write: boolean;
  /** One of the model's `available_efforts`; `null` runs with the CLI default (D2). */
  effort: EffortLevel | null;
  /** Optional single fallback model (any CLI harness) used on eligible failures (epic f80aaa16, D1). */
  fallback_model_id: string | null;
  /** One of the fallback model's `available_efforts`; `null` runs with the CLI default (epic f80aaa16, D1). */
  fallback_effort: EffortLevel | null;
  is_global?: boolean;
  /** Organizational tags of the global catalog; they never restrict execution nor change the version (epic b88e5fc2, D4). */
  tag_ids: string[];
  /** Sent only when creating or when the manifest section was edited, so saving never bumps the version by accident (D18). */
  context_manifest?: ContextManifest;
}

/** A tag as carried by an agent (`AgentTagRef`): the catalog entry without the usage counts. */
export interface AgentTagRef {
  id: string;
  name: string;
  color: AgentTagColor;
}

/** A selectable group of MCP operations in the agent form (GET /agent-actions, epic 1cc2aba3, D4). */
export interface AgentActionGroup {
  id: string;
  label: string;
  actions: string[];
}

/** An MCP operation no agent can select, with the id of its reason (`AgentActionReason`). */
export interface BlockedAgentAction {
  name: string;
  reason: string;
}

export interface AgentActionReason {
  id: string;
  label: string;
}

/** Context sections an action can read (contract `reads`). */
export type ReadSection = 'card' | 'epic' | 'scope' | 'handoff';

/** Catalog of MCP operations: selectable ones by group and the always-blocked ones. */
export interface AgentActionsCatalog {
  groups: AgentActionGroup[];
  blocked: BlockedAgentAction[];
  reasons: AgentActionReason[];
  /** Sections each selectable action reads; actions that read none are absent. */
  reads: Record<string, ReadSection[]>;
}

/** Outcome of the rollout that filled the agent's actions and skills (migration 0063, epic 1cc2aba3, D4/D9). */
export interface ActionsRolloutSummary {
  rollout: '0063';
  /** The version the rollout gave the agent: the note shows while the agent is still on it. */
  version: number;
  window: { days: number; from: string; to: string };
  previous_skills: string[];
  previous_actions: string[];
  filled: { actions: string[]; skills: string[] };
  removed_forbidden: string[];
  no_history: boolean;
}

/** Note of the manifest rollout (migration 0068, epic 04edd5a0, D12): converted, copied or defaulted agent. */
export interface ManifestRolloutSummary {
  rollout: '0068';
  /** The version the rollout gave the agent: the note shows while the agent is still on it. */
  version: number;
  kind: 'converted' | 'clone' | 'default';
  manifest: ContextManifest;
  /** Where the agent was used (column steps), at most 20. */
  uses: { board: string; column: string; column_key: string; position: number }[];
  /** The 0063 summary the agent had before, kept for the reports. */
  previous_summary: ActionsRolloutSummary | null;
  /** Copies made from this agent because it had more than one configuration. */
  clones?: { id: string; name: string; board: string; column: string }[];
  /** The agent this one is a copy of. */
  cloned_from?: { id: string; name: string };
}

export type RolloutSummary = ActionsRolloutSummary | ManifestRolloutSummary;

export interface Agent extends Omit<AgentInput, 'tag_ids' | 'context_manifest'> {
  id: string;
  /** `null` for agents saved before the manifest existed (migration 0067). */
  context_manifest: ContextManifest | null;
  project_id: string | null;
  is_global: boolean;
  model: ModelRef | null;
  fallback_model: ModelRef | null;
  /** Read only: written by the rollout, never by the API. */
  rollout_summary?: RolloutSummary | null;
  /** Alphabetical by name. */
  tags: AgentTagRef[];
  version: number;
  usage_count: number;
  created_at: string;
  updated_at: string;
}

export interface AgentUsage {
  project_id: string;
  project_name: string;
  scope: PipelineScope;
  target: string;
  /** Column name for column pipelines, the scope's label for project-level ones. */
  target_name: string;
  position: number;
  /** Board of a column usage (feature 026); null for the project-level pipelines. */
  board_id?: string | null;
  board_prefix?: string | null;
  board_name?: string | null;
}

/** Non-blocking manifest alert (epic 04edd5a0, D20): the message already says the cause and the next step. */
export interface ManifestWarning {
  code: string;
  message: string;
  column?: string | null;
}

export interface AgentDetail extends Agent {
  /** Manifest alerts; absent in older responses. */
  warnings?: ManifestWarning[];
  usages: AgentUsage[];
  /** Skills the latest run of the current version warned as not found; absent in older responses. */
  skills_not_found?: string[];
}

export interface AgentSummary {
  name: string;
  model: ModelRef | null;
  skills: string[];
  actions?: string[];
  can_write: boolean;
  is_global?: boolean;
  context_manifest?: ContextManifest | null;
}

export interface PipelineStep {
  agent_id: string;
  agent?: AgentSummary;
  /** Manifest alerts of the step; absent in older responses. */
  warnings?: ManifestWarning[];
}

export interface ProjectRepository {
  id: string;
  project_id: string;
  repo_url: string;
  repo_slug: string;
  alias: string | null;
  /** Display name of the link: alias or owner/repo. */
  label: string;
  default_branch: string;
  /** Shell command run inside each new worktree before the agents (feature 028); null = none. */
  worktree_setup_command: string | null;
  /** Where the approved epics' ADRs go in the repository (feature 029). */
  adr_dir: string;
  position: number;
  unlinked_at: string | null;
  unlinked_by_id: string | null;
  created_at: string;
  updated_at: string;
}

/** Repository link sent when creating a project or adding one to it. */
export interface ProjectRepositoryInput {
  repo_url: string;
  alias?: string | null;
  default_branch?: string;
  worktree_setup_command?: string | null;
  adr_dir?: string;
}

/** Fields editable on one repository link (PATCH /projects/{id}/repositories/{repository_id}). */
export interface ProjectRepositoryUpdate {
  alias?: string | null;
  default_branch?: string;
  /** Empty text or null removes the command. */
  worktree_setup_command?: string | null;
  adr_dir?: string;
}

/** Body of POST /projects: a name, at least one repository link and an optional description. */
export interface ProjectCreate {
  name: string;
  repositories: ProjectRepositoryInput[];
  description?: string | null;
  /** Whether approved epics write ADR files into the repositories (default: true). */
  write_adrs?: boolean;
}

export interface Project {
  id: string;
  name: string;
  description: string | null;
  /** Whether approved epics write ADR files into the repositories (instead of a single PR comment). */
  write_adrs: boolean;
  /** Active repository links in display order; the first one is the legacy primary repository. */
  repositories: ProjectRepository[];
  created_at: string;
  updated_at: string;
}

/** Fields editable after creation (PATCH /projects/{id}). */
export interface ProjectUpdate {
  name?: string;
  description?: string | null;
  write_adrs?: boolean;
}

/** One item waiting for a free runner slot (feature 028); `position` starts at 1 and is project-wide. */
export type SlotQueueItem =
  | { kind: 'card'; card_id: string; board_id: string; position: number }
  | { kind: 'epic'; epic_id: string; position: number };

/** GET /projects/{id}/slot-queue. */
export interface SlotQueue {
  items: SlotQueueItem[];
}

/** Broadcast to the project whenever the slot queue changes; same items as GET /slot-queue. */
export interface SlotQueueEvent extends SlotQueue {
  type: 'SLOT_QUEUE';
  project_id: string;
}

/** Project-level pipelines (column agents live on each board); each has at most one step, empty = none. */
export interface Pipeline {
  /** Refines product ideas into a PRD (feature 019). */
  discover: PipelineStep[];
  /** Refines an epic's technical decisions (feature 029). */
  technical: PipelineStep[];
  /** Turns an approved epic into cards (feature 029). */
  card_generation: PipelineStep[];
}

export type PipelineKey = keyof Pipeline;

/** Who asked for a card's work: `name` is the user's name or GitHub login, null when unknown (D13). */
export interface RequestedBy {
  id: string;
  name: string | null;
}

/** What a card is (tipos de card, D1); the API keeps these English keys and the UI owns the labels (D10). */
export type CardType = 'task' | 'epic' | 'bug' | 'study';

/** Names of the four card types as people read them (D10). */
export const CARD_TYPE_LABELS: Record<CardType, string> = {
  task: 'Tarefa',
  epic: 'Épico',
  bug: 'Bug',
  study: 'Estudo',
};

export interface CardRepositoryRef {
  id: string;
  label: string;
  slug: string;
  unlinked: boolean;
}

export interface CardIssueRefData {
  number: number;
  repository_id: string;
  repository_slug: string;
  url: string;
}

export interface TaskCard {
  id: string;
  project_id: string;
  epic_id: string | null;
  /** Title of the card's epic (feature 029). */
  epic_title?: string | null;
  board_id: string;
  number: number;
  /** Readable key, e.g. SPEC-7 (feature 026). */
  key: string;
  /** What the card is (D1); every card read carries it, Tarefa for cards created without a type. */
  type: CardType;
  title: string;
  description: string;
  column: ColumnKey;
  position: number;
  status: CardStatus;
  /** Off blocks only the automatic agent dispatches; retry, restart and the manual run still work (D2, D5). */
  agentic_execution: boolean;
  branch_name: string | null;
  commit_hash: string | null;
  last_summary: string | null;
  last_error: string | null;
  current_job_id: string | null;
  /** Chain step a queued restart resumes from (feature 016); null = the whole chain. */
  resume_step_index: number | null;
  /** Who triggered the card's last dispatch, whose runner runs it (D13); null when never dispatched. */
  requested_by?: RequestedBy | null;
  /** The repository the card targets (D7); null only on the epic's controller card (D8). */
  repository_id?: string | null;
  repository?: CardRepositoryRef | null;
  /** Traceability to the epic: PRD requirements and technical decisions the card serves (feature 029). */
  requirement_refs?: string[];
  decision_keys?: string[];
  /** The card's pull request and when it was merged. */
  pr_url?: string | null;
  pr_merged_at?: string | null;
  /** Merging the card's PR into the epic's feature branch conflicted; the agent is resolving it (US5). */
  merge_conflict_at?: string | null;
  /** Optional linked GitHub issue number; null when unlinked. */
  github_issue_number: number | null;
  /** Issue reference mounted against the card's repository link (D7); null without issue or on controllers. */
  issue?: CardIssueRefData | null;
  is_archived: boolean;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
}

/** One page of the project's finalized cards, newest archive first (UC041). */
export interface ArchivedCardPage {
  items: TaskCard[];
  total: number;
  next_offset: number | null;
}

/** An epic that has finalized cards in the project, offered by the filters endpoint (UC041, D4). */
export interface ArchivedEpicOption {
  id: string;
  title: string;
  archived: boolean;
}

/** Options of the finalized-cards filters, computed over every archived card of the project (D4). */
export interface ArchivedCardFilters {
  epics: ArchivedEpicOption[];
  requesters: RequestedBy[];
  has_unrequested: boolean;
}

/** Query string of GET /projects/{project_id}/cards/archived (UC041, D2-D5). */
export interface ArchivedCardQuery {
  q?: string;
  from?: string;
  to?: string;
  tz?: string;
  epic_id?: string;
  requested_by_id?: string;
  limit?: number;
  offset?: number;
}

/** Body of the card form: creating a card, or the fields of an edit (feature 014). */
export interface CardInput {
  title: string;
  description: string;
  /** What the card is (D2); omitted, the server creates a Tarefa. */
  type?: CardType;
  /** null = standalone card. */
  epic_id: string | null;
  /** Board of a new card (feature 026); omitted = the default board. */
  board_id?: string;
  /** Optional GitHub issue number or URL (so the backend validates owner/repo); null clears the link on update or omits on create. */
  github_issue_number?: number | string | null;
  /** Target repository link for the card (D7); omitted uses the board default or unique active link. */
  repository_id?: string;
  /** Keys of the epic's active decisions the card implements; sent alone it edits only the links, in any column (AD-510). */
  decision_keys?: string[];
  /** Requirement IDs the epic's PRD cites. */
  requirement_refs?: string[];
}

// ---------- epics (feature 029) ----------

export type EpicStatus = 'planning' | 'preparing' | 'prepare_failed' | 'executing' | 'completed';
export type FeaturePrState = 'open' | 'closed' | 'merged';
/** The epic job pending or in flight on a runner (feature 029, US4). */
export type EpicJobAction = 'prepare' | 'update_adrs' | 'generate_cards' | 'comment_adrs';
export type EpicJobState = 'queued' | 'waiting_clone' | 'running';
/** Where an affected repository's preparation is (epic 1e9a218d, D11). */
export type RepositoryPrepareStatus = 'pending' | 'running' | 'done' | 'failed';
/** `prepare` creates the feature branch; `update_adrs` updates the ADRs of a branch that already exists. */
export type RepositoryPrepareAction = 'prepare' | 'update_adrs';
/** Lifecycle of the single PR ADR comment when `write_adrs` is disabled (epic 3d2480e6, D1). */
export type AdrCommentStatus = 'pending' | 'running' | 'published' | 'failed';

/** The epic's feature PR in one affected repository (D11, D13). */
export interface FeaturePr {
  repository_id: string;
  label: string;
  repo_url: string;
  url: string | null;
  state: FeaturePrState | null;
}

/**
 * An affected repository of the epic (D11): while planning, the approval's preview (`status` null); afterwards,
 * its preparation state, error, feature PR and cards.
 */
export interface EpicRepository {
  repository_id: string;
  label: string;
  repo_url: string;
  default_branch: string;
  adr_dir: string;
  position: number;
  status: RepositoryPrepareStatus | null;
  action: RepositoryPrepareAction;
  error: string | null;
  /** The epic's feature branch exists in this repository: its cards start from it. */
  has_branch: boolean;
  feature_pr_url: string | null;
  feature_pr_state: FeaturePrState | null;
  attempts: number;
  failures: number;
  cards_total: number;
  cards_done: number;
  /** Active decisions (matching this repository or project-level) with non-empty ADR text (epic 3d2480e6, D2). */
  adr_count: number;
  adr_comment_status?: AdrCommentStatus | null;
  adr_comment_error?: string | null;
  adr_comment_url?: string | null;
}

export interface EpicSummary {
  id: string;
  project_id: string;
  title: string;
  objective: string;
  status: EpicStatus;
  approved_at?: string | null;
  /** One per affected repository with a feature PR; absent in report snapshots taken before D11. */
  feature_prs?: FeaturePr[];
  /** Cards of the epic, and how many are done (archived after Production). */
  cards_total: number;
  cards_done: number;
  /** The product conversation is reopened: technical actions and archiving wait for a new PRD. */
  product_in_review: boolean;
  /** Set while the epic is archived (read-only); all three are null otherwise. */
  archived_at: string | null;
  archived_by: string | null;
  archived_by_id?: string | null;
  /** Archived before user accounts (feature 012); absent in report snapshots taken before it. */
  archived_by_legacy?: boolean;
  archive_reason: string | null;
  created_at: string;
  updated_at: string;
}

export interface DecisionRepository {
  id: string;
  label: string;
  unlinked: boolean;
}

export interface TechDecisionVersion {
  version: number;
  round_id: string;
  title: string;
  description: string;
  requirement_refs: string[];
  repositories: DecisionRepository[];
  cross_cutting: boolean;
  tradeoffs: string;
  impacts: string;
  adr: string | null;
  created_at: string;
}

export interface TechDecision {
  key: string;
  position: number;
  review_state: 'approved' | 'review';
  review_comment: string | null;
  changed_in_round_seq: number | null;
  current: TechDecisionVersion;
  previous: TechDecisionVersion | null;
  versions_count: number;
  /** Added after the approval and not confirmed yet (AD-507). */
  pending: boolean;
}

export interface TechRound {
  id: string;
  kind: 'initial' | 'review' | 'complement';
  seq: number;
  scope: { key: string; comment?: string | null }[];
  changed_outside_scope: string[];
  started_at: string;
  closed_at: string | null;
  /** The goal of a complement round; null on the others. */
  objective: string | null;
  cancelled_at: string | null;
}

export interface Epic extends EpicSummary {
  prd: string;
  prd_approved_at: string | null;
  prd_approved_by_id: string | null;
  prd_approved_by: string | null;
  /** The product conversation is reopened: technical actions and approval wait for a new PRD (D6). */
  product_in_review: boolean;
  technical_summary: string | null;
  technical_revision: number;
  approved_by_id: string | null;
  approved_by: string | null;
  approved_revision: number | null;
  /** Effective mode: frozen on approval when approved, otherwise the project's current `write_adrs`. */
  write_adrs: boolean;
  target_board_id: string | null;
  feature_branch: string | null;
  cards_generated_revision: number | null;
  prepare_error: string | null;
  completed_at: string | null;
  /** The epic job waiting for a runner or slot (`queued`) or running; null when none. */
  job_action: EpicJobAction | null;
  job_state: EpicJobState | null;
  /** The repository the queued or running prepare/update_adrs job works on (D12). */
  job_repository_id: string | null;
  /** Affected repositories: the approval's preview while planning, then their preparation (D11). */
  repositories: EpicRepository[];
  /** Idea whose Discover conversation produced this epic (feature 019). */
  source_idea_id: string | null;
  technical_conversation_id: string | null;
  open_round: TechRound | null;
  /** A complement round is open: completion and epic jobs are blocked (AD-507). */
  complement_open: boolean;
  /** An additive complement closed after the approval: its new decisions wait for a confirmation (AD-507). */
  pending_confirmation: boolean;
  /** The most recently closed round: decisions changed in it get a badge and a diff. */
  last_round: TechRound | null;
  decisions: TechDecision[];
  /** IDs `RF-n`, `RNF-n` and `US-n` the PRD cites: the only requirements a card may link manually. */
  requirement_ids: string[];
  /** Decisions removed from the epic: a card that still cites one shows it as history, with the "removida" seal. */
  removed_decision_keys: string[];
  /** Keys of the decisions proposed after the approval and not confirmed yet (AD-509). */
  pending_decision_keys: string[];
  cards: TaskCard[];
}

export interface EpicInput {
  title: string;
  objective?: string;
  prd?: string;
  board_id?: string;
}

export interface EpicProgress {
  total: number;
  done: number;
  by_column: { board_id: string; board_name: string; column: ColumnKey; column_name: string; count: number }[];
  /** Cards per repository (D11). */
  by_repository: { repository_id: string; label: string; total: number; done: number }[];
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

/** Codes of contracts/run-warning-codes.json; the contract test keeps this list, `WARNING_TEXT` and the fixture equal. */
export type RunWarningCode =
  | 'write_attempt'
  | 'chain_input_truncated'
  | 'permission_denied'
  | 'handoff_truncated'
  | 'handoff_retried'
  | 'handoff_unparsed'
  | 'handoff_normalized'
  | 'handoff_system_refs_failed'
  | 'handoff_refs_discarded'
  | 'handoff_note_truncated'
  | 'handoff_extra_truncated'
  | 'handoff_extra_ignored'
  | 'envelope_normalized'
  | 'skill_not_found'
  | 'tool_flags_missing'
  | 'effort_ignored'
  | 'agent_status_invalid';

export interface RunWarning {
  /** A known code, or any string: warnings stored before a code existed keep loading. */
  code: RunWarningCode | (string & {});
  detail: string;
  /** Why the warning was raised, when the runner or the platform says so (e.g. `format`, `existence`). */
  reason?: string;
}

/** Named permissions granted by the backend (GET /me); the UI decides only on these. */
export type Permission = 'epic.delete' | 'settings.manage' | 'users.manage';

/** A runner token only connects a Local Runner; REST and MCP refuse it (AD-134). */
export type TokenScope = 'read' | 'write' | 'runner';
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

/** One license GitHub accepts in `license_template` when creating a repository. */
export interface GitHubLicenseOption {
  key: string;
  name: string;
  spdx_id: string | null;
  url: string | null;
}

/** `.gitignore` templates and licenses read from GitHub, with a curated fallback when it is unavailable. */
export interface GitHubRepoOptions {
  gitignore_templates: string[];
  licenses: GitHubLicenseOption[];
  source: 'github' | 'fallback';
  fetched_at: string;
}

/** The personal account of the signed-in user, with the status of their GitHub PAT (D3). */
export interface GitHubPersonalOwner {
  login: string;
  pat_configured: boolean;
  pat_updated_at: string | null;
}

/** An organization where the GitHub App is installed (D3). */
export interface GitHubOrganizationOwner {
  login: string;
  avatar_url: string | null;
  repository_selection: string | null;
  /** null when GitHub did not send the installation permissions. */
  can_create_repositories: boolean | null;
}

/** The unified owner selector's data: personal account plus installed organizations. */
export interface GitHubOwnerList {
  personal: GitHubPersonalOwner;
  organizations: GitHubOrganizationOwner[];
  install_url: string;
  github_authorization_required: boolean;
}

/** A partial failure of the provisioning, returned instead of aborting the request (RF-09). */
export interface ProvisioningWarning {
  code: string;
  detail: string;
  install_url?: string | null;
}

/** Body of POST /projects/from-template: one template instantiated as a repository plus project. */
export interface ProjectFromTemplateCreate {
  template_id?: string;
  template_name?: string;
  /** Omitted = the personal account; otherwise the organization login. */
  owner?: string;
  repo_name: string;
  project_name?: string;
  description?: string;
  gitignore_template?: string;
  license_template?: string;
  parameters?: Record<string, string | boolean>;
  /** Whether approved epics write ADR files into the repository (default: true). */
  write_adrs?: boolean;
}

export interface ProjectFromTemplateResult {
  project: Project;
  repository: GitHubRepository;
  warnings: ProvisioningWarning[];
}

/** Body of POST /projects/{projectId}/repositories/from-template: one template linked to an existing project. */
export interface ProjectRepositoryFromTemplateCreate {
  template_id?: string;
  template_name?: string;
  /** Omitted = the personal account; otherwise the organization login. */
  owner?: string;
  repo_name: string;
  alias?: string;
  description?: string;
  gitignore_template?: string;
  license_template?: string;
  parameters?: Record<string, string | boolean>;
}

export interface ProjectRepositoryFromTemplateResult {
  repository: ProjectRepository;
  github: GitHubRepository;
  warnings: ProvisioningWarning[];
}

export type TemplateParameterType = 'string' | 'boolean' | 'select';

/** One parameter declared by a repository template (D1). */
export interface TemplateParameterSpec {
  name: string;
  type: TemplateParameterType;
  label: string | null;
  description: string | null;
  required: boolean;
  default: string | boolean | null;
  options: string[] | null;
}

/** Project fields a template pre-fills when its repository becomes a project. */
export interface TemplateProjectDefaults {
  default_branch: string;
  worktree_setup_command: string | null;
  adr_dir: string;
}

export interface TemplateDefinition {
  parameters: TemplateParameterSpec[];
  files: Record<string, string>;
  project_defaults: TemplateProjectDefaults;
}

/** A repository template of the global catalog (RF-01, D1). */
export interface RepoTemplate {
  id: string;
  name: string;
  description: string | null;
  is_builtin: boolean;
  definition: TemplateDefinition;
  created_at: string;
  updated_at: string;
}

/** Body of POST /repo-templates: the whole template, without server-managed fields (D6). */
export interface RepoTemplateCreate {
  name: string;
  description?: string | null;
  definition: TemplateDefinition;
}

/** Body of PUT /repo-templates/{id}: omitted fields keep their current value (D6, D12). */
export interface RepoTemplateUpdate {
  name?: string;
  description?: string | null;
  definition?: TemplateDefinition;
}

/** A tag of the global agent catalog, shared by every project (epic b88e5fc2, D1, D3). */
export interface AgentTag {
  id: string;
  name: string;
  color: AgentTagColor;
  /** Agents linked to the tag, how many are global, and the projects where it shows up (all of them if global). */
  agent_count: number;
  global_agent_count: number;
  project_count: number;
  created_at: string;
  updated_at: string;
}

/** Body of POST /agent-tags: an omitted `color` lets the API pick the least used one. */
export interface AgentTagCreate {
  name: string;
  color?: AgentTagColor;
}

/** Body of PATCH /agent-tags/{id}: omitted fields keep their value. */
export interface AgentTagUpdate {
  name?: string;
  color?: AgentTagColor;
}

/** Impact reported by the `409 tag_in_use` of DELETE /agent-tags/{id} (D3). */
export interface AgentTagUsage {
  agent_count: number;
  global_agent_count: number;
  project_count: number;
}

export type RepositoryAccess = 'granted' | 'denied' | 'unknown';

export interface RepositoryAccessItem {
  repo_url: string;
  label: string;
  access: RepositoryAccess;
}

export interface RepositoryAccessResult {
  access: RepositoryAccess;
  repositories: RepositoryAccessItem[];
}

/** Structured blockers returned by 409 `repository_unlink_blocked`. */
export interface RepositoryUnlinkBlockers {
  cards: { card_id: string; key: string }[];
  epics: { epic_id: string; title: string }[];
}

export interface GitHubIssue {
  number: number;
  title: string;
  html_url: string;
  labels: string[];
  created_at: string;
  comments: number;
  body: string | null;
  repository: string;
}

export interface GitHubIssuePage {
  items: GitHubIssue[];
  next_page: number | null;
  /** GitHub's search cut the results: some issues are out of reach. */
  truncated: boolean;
}

export interface GitHubLabelList {
  items: string[];
  /** The repository has more labels than the API returns. */
  truncated: boolean;
}

export type GitHubIssueOrder = 'asc' | 'desc';

export interface GitHubIssueFilters {
  q: string;
  labels: string[];
  order: GitHubIssueOrder;
}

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
  | 'root_created'
  | 'dispatch_access_denied';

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

export type GitHubPatType = 'classic' | 'fine-grained';

/** Metadata of the user's personal GitHub token; the value itself is never returned. */
export interface GitHubPatStatus {
  configured: boolean;
  token_type: GitHubPatType | null;
  github_login: string | null;
  scopes: string[];
  updated_at: string | null;
}

/** Body of PUT /me/github-pat: write-only. */
export interface GitHubPatWrite {
  token: string;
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
  /** Epic status when it happened; the phase name on events of former deliveries. */
  status: string;
  created_at: string;
}

/** Latest result of one agent in a card's column (or in an epic job). */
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
  /** Effort recorded in the run's snapshot (epic f075e931, D13); absent in reports archived before it. */
  effort?: EffortLevel | null;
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

export interface ReportCardRepositoryRef {
  id: string;
  label: string;
  repo_url: string;
}

export interface ReportUsage {
  cost_usd: number | null;
  tokens: TokenTotals;
  runs: number;
  no_data_runs: number;
}

export interface RepositoryReport {
  repository_id: string;
  label: string;
  repo_url: string;
  unlinked: boolean;
  feature_pr_url: string | null;
  feature_pr_state: string | null;
  prepare_status: string | null;
  cards_total: number;
  cards_done: number;
  usage: ReportUsage;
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
  pr_url?: string | null;
  requirement_refs?: string[];
  decision_keys?: string[];
  archived_at: string | null;
  latest_runs: RunResult[];
  /** Present in snapshots v3+ (D18). */
  repository?: ReportCardRepositoryRef | null;
}

export interface EpicReport {
  epic: EpicSummary;
  project: { id: string; name: string };
  prd: string;
  technical_summary: string | null;
  decisions: { key: string; title: string; requirement_refs: string[]; cross_cutting: boolean; removed?: boolean }[];
  archive: ArchiveEvent | null;
  archive_history: ArchiveEvent[];
  run_summary: RunSummaryItem[];
  cards: CardReport[];
  /** Present in snapshots v3+ (D18); omitted in v1/v2. */
  repositories?: RepositoryReport[];
  project_level_usage?: ReportUsage | null;
}

export type FallbackStatus =
  | 'success'
  | 'failed'
  | 'cancelled'
  | 'unavailable_harness'
  | 'profile_unavailable'
  | 'outdated_runner';

export type FallbackReasonCode =
  | 'quota_or_rate_limit'
  | 'provider_or_model_unavailable'
  | 'model_unavailable_or_no_access'
  | 'auth_invalid_or_expired';

/** Fallback metadata persisted on an agent run when the primary attempt triggered fallback (epic f80aaa16, D5/D10). */
export interface AgentRunFallback {
  status: FallbackStatus;
  reason_code?: FallbackReasonCode | null;
  reason_summary?: string | null;
  model?: string | null;
  title?: string | null;
  harness?: string | null;
  effort?: string | null;
  error?: string | null;
  primary_model?: string | null;
  primary_harness?: string | null;
  primary_effort?: string | null;
  primary_error?: string | null;
  primary_usage_record_id?: string | null;
  primary_logs_available?: boolean;
  primary_logs_truncated?: boolean;
  primary_usage?: RunUsage | null;
}

/** On-demand redacted tail logs of the failed primary attempt (epic f80aaa16, D5). */
export interface FallbackLogs {
  logs: string;
  truncated: boolean;
}

/** Compact fallback metadata of a Discover/technical turn (epic 3d2a411e, D6/D7). Omits usage, record id, tokens and cost. */
export interface IdeaTurnFallback {
  turn_id: string;
  status: FallbackStatus;
  reason_code?: FallbackReasonCode | null;
  reason_summary?: string | null;
  model?: string | null;
  title?: string | null;
  harness?: string | null;
  effort?: string | null;
  error?: string | null;
  primary_model?: string | null;
  primary_harness?: string | null;
  primary_effort?: string | null;
  primary_error?: string | null;
  primary_logs_available?: boolean;
  primary_logs_truncated?: boolean;
}

/** A handoff version a run's context drew from (epic 04edd5a0, D9). */
export interface RunContextSource {
  handoff_id: string | null;
  agent_name: string | null;
  agent_version: number | null;
  seq: number | null;
  column_key: string | null;
}

/** Fields of the variable context: received, missing (expected by the manifest or not) and cut. */
export interface RunContextFields {
  received: string[];
  missing: string[];
  missing_unexpected: string[];
  truncated: boolean;
}

/** What a run received, without the text (listing); `null` on a run recorded before the registry. */
export interface RunContextSummary {
  consumed: RunContextSource[];
  fields_report: RunContextFields;
  warnings: Array<{ code: string; detail: string; section?: string | null }>;
  total_chars: number;
  recorded_at: string | null;
}

/** Detail of a run's context: the summary plus the exact text of the variable context. */
export interface RunContextDetail extends RunContextSummary {
  context_text: string;
}

export interface AgentRun {
  id: string;
  job_id: string;
  card_id: string | null;
  epic_id: string | null;
  /** Board the run happened in (D8); all null for epic runs or a removed board. */
  board_id: string | null;
  board_prefix: string | null;
  board_name: string | null;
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
    /** Effort recorded when the run was dispatched (epic f075e931, D13); absent in older snapshots. */
    effort?: EffortLevel | null;
  };
  chained_input: string | null;
  output: string;
  skills_called: string[];
  warnings: RunWarning[];
  status: AgentRunStatus;
  /** Run of an isolated single-step job (Play, epic 76be5000, D3). */
  isolated: boolean;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  /** Claude usage (feature 020); null or absent when the run has none recorded. */
  usage?: RunUsage | null;
  /** The call recorded for this run (registro de chamadas, D7); null or absent when the run has no usage loaded. */
  usage_record_id?: string | null;
  /** The handoff version the run's agent received (feature 027). */
  consumed_handoff?: { id: string; column_key: ColumnKey; version: number } | null;
  /** Fallback triggered for this step (epic f80aaa16, D5); never carries the primary's logs. */
  fallback?: AgentRunFallback | null;
  /** Context the run received, without the text (epic 04edd5a0, D9); null/absent when there is no registry. */
  context?: RunContextSummary | null;
}

// ---------- column handoff (feature 027) ----------

export interface HandoffContent {
  summary: string;
  decisions: string[];
  pending: string[];
  risks: string[];
  /** Free text by extra key, declared in the producing agent's manifest (epic 04edd5a0); absent without extras. */
  extras?: Record<string, string>;
}

export type HandoffOrigin = 'agent' | 'human';

/** References a handoff leaves (epic 3d19367b): pointers only, never file content, diffs or logs. */
export type HandoffFileChange = 'created' | 'modified' | 'deleted' | 'renamed';
export type HandoffCheckResult = 'passed' | 'failed' | 'not_run';

export interface HandoffFileRef {
  path: string;
  access: 'read' | 'changed';
  change: HandoffFileChange | null;
  previous_path: string | null;
  note: string | null;
}

export interface HandoffCommitRef {
  sha: string;
  note: string | null;
  /** Link to the commit in the card's repository; only in reads, null when it cannot be derived. */
  url?: string | null;
}

export interface HandoffCheckRef {
  name: string;
  result: HandoffCheckResult;
  note: string | null;
}

export interface HandoffRefs {
  files: HandoffFileRef[];
  commits: HandoffCommitRef[];
  pr_url: string | null;
  checks: HandoffCheckRef[];
}

export interface CardHandoff {
  id: string;
  column_key: ColumnKey;
  column_name: string;
  version: number;
  origin: HandoffOrigin;
  agent_run_id: string | null;
  seq: number;
  agent_id: string | null;
  /** The agent's name when the version was saved (the epoch's, not the current one). */
  agent_name: string | null;
  agent_version: number | null;
  edited_by: { id: string; name: string | null; github_login: string | null } | null;
  created_at: string;
  content: HandoffContent;
  /** null when the version has no references, and for versions saved before they existed. */
  refs: HandoffRefs | null;
  /** Warnings emitted when saving this version (e.g. truncated or ignored extras). */
  warnings?: { code: string; detail?: string; [key: string]: unknown }[] | null;
}

export interface CardHandoffVersionItem {
  seq: number;
  version: number;
  origin: HandoffOrigin;
  created_at: string;
  agent_name: string | null;
  agent_version: number | null;
}

/** An extra a human edit may fill, with its ceiling in characters. */
export interface HandoffEditableExtra {
  key: string;
  max_chars: number;
  declared: boolean;
}

/** The versions one producing agent left on the card (epic 04edd5a0, D13), newest first. */
export interface CardHandoffAgent {
  /** `agent_id`, or `column:<key>` for versions saved before the attribution. */
  key: string;
  agent_id: string | null;
  agent_name: string | null;
  column_key: ColumnKey;
  column_name: string;
  latest: CardHandoff;
  versions: CardHandoffVersionItem[];
  editable_extras: HandoffEditableExtra[];
}

export interface HandoffProducer {
  key: ColumnKey;
  name: string;
  /** `null` for a producing column without steps. */
  agent_id?: string | null;
  agent_name?: string | null;
}

export interface CardHandoffs {
  /** Producing steps of the active columns of the card's board. */
  producers: HandoffProducer[];
  /** One entry per producing agent with a version, most recent first. */
  agents: CardHandoffAgent[];
}

export type ChainStepStatus = AgentRunStatus | 'not_run';

/** One agent of the card's column chain, with its latest run and the actions allowed on it (feature 016). */
export interface ChainStep {
  step_index: number;
  agent_id: string;
  agent: AgentSummary;
  agent_version: number;
  /** Manifest alerts of the step; absent in older responses. */
  warnings?: ManifestWarning[];
  latest_run: AgentRun | null;
  status: ChainStepStatus;
  can_restart: boolean;
  can_stop: boolean;
  can_run: boolean;
  restart_blocked_reason: string | null;
  run_blocked_reason: string | null;
}

export interface CardChain {
  card_id: string;
  column: ColumnKey;
  column_name: string;
  card_status: CardStatus;
  current_job_id: string | null;
  resume_step_index: number | null;
  isolated_step_index: number | null;
  steps: ChainStep[];
}

/**
 * Human label of a pipeline position, e.g. "Discovery #1" or "Speckit · Doing #2".
 * Prefixes `project_name` when the usage belongs to another project (or when `currentProjectId` is omitted).
 */
export function usageLabel(usage: AgentUsage, currentProjectId?: string): string {
  const base =
    usage.scope !== 'column'
      ? usage.target_name
      : `${usage.board_name ? `${usage.board_name} · ` : ''}${usage.target_name || usage.target} #${usage.position + 1}`;
  const showProject = Boolean(usage.project_name) && (!currentProjectId || usage.project_id !== currentProjectId);
  return showProject ? `${usage.project_name} · ${base}` : base;
}

/** Title of an agent's model; an agent without one runs on the default model. */
export function modelLabel(model: ModelRef | null): string {
  return model?.title ?? 'modelo padrão';
}

/** Why the runner found no usable clone under its root folder (epic 2866c246, D6). */
export type CloneRemovalReason = 'missing' | 'invalid_git' | 'origin_mismatch';

/** A project a runner machine serves: its repository is cloned under the runner's root folder (D7). */
export interface RunnerProject {
  id: string;
  name: string;
  /** Repository folder name (`<repo>` of `<root>/<repo>`); null when the project's URL is unusable. */
  repo_name: string | null;
  /** `<root>/<repo>` on the machine; null when it never reported its root folder. */
  path: string | null;
  /** Total of the clone and its job worktrees, measured on demand (D5). */
  size_bytes: number | null;
  /** Part of `size_bytes` taken by the project's job worktrees. */
  worktrees_size_bytes: number | null;
  measured_at: string | null;
  /** Last job of the project that ran on the machine; the measurement when there was none. */
  last_activity_at: string | null;
  /** The clone's checkout at the last measurement; null when the runner did not report it. */
  dirty: boolean | null;
  branch: string | null;
  off_default_branch: boolean;
  /** Online and on protocol v11+: the deletion button is enabled (epic 2866c246, D1, D7). */
  can_delete: boolean;
}

/** A project whose folder was removed or invalidated outside the platform (D6, D7). */
export interface RunnerRemovedProject {
  id: string;
  name: string;
  path: string | null;
  removed_externally_at: string;
  removal_reason: CloneRemovalReason;
}

/** A project and repository link served by a physical clone on the machine (D15). */
export interface RunnerCloneProject {
  id: string;
  name: string;
  repository_id: string;
  label: string;
  unlinked: boolean;
  off_default_branch: boolean;
}

/** A physical clone on the runner machine, consolidating all project links sharing its repo_slug (D15). */
export interface RunnerClone {
  repo_name: string | null;
  path: string | null;
  size_bytes: number | null;
  worktrees_size_bytes: number | null;
  measured_at: string | null;
  last_activity_at: string | null;
  dirty: boolean | null;
  branch: string | null;
  off_default_branch: boolean;
  can_delete: boolean;
  projects: RunnerCloneProject[];
}

/** A physical clone removed or invalidated outside the platform (D15). */
export interface RunnerRemovedClone {
  repo_name: string | null;
  path: string | null;
  removed_externally_at: string;
  removal_reason: CloneRemovalReason;
  projects: RunnerCloneProject[];
}

/** One of the current user's runner machines (GET /runners/me, D12). */
export interface RunnerMachine {
  id: string;
  name: string;
  /** Connected and heard from within the heartbeat timeout (30 s). */
  online: boolean;
  version: string | null;
  /** v11 is the first protocol that understands CLONE_DELETE (D1); null when never reported. */
  protocol_version: number | null;
  /** CLI tools with a catalog model that this live session is too old to run, e.g. `codex` below v23 (D7). */
  unsupported_harnesses?: string[];
  /** Last message from the machine; the moment it went offline when it is offline. */
  last_seen_at: string | null;
  projects: RunnerProject[];
  /** Consolidated physical clones served by the machine (D15). */
  clones?: RunnerClone[];
  /** Clone plus worktrees of every project served by the machine. */
  total_size_bytes: number;
  /** Projects whose folder disappeared outside the platform, still warned about (D6, D7). */
  removed_projects: RunnerRemovedProject[];
  /** Consolidated physical clones removed externally (D15). */
  removed_clones?: RunnerRemovedClone[];
  /** Card and epic jobs the machine runs at once, 1 to 8. */
  max_parallel: number;
  active_jobs: number;
  harnesses?: string[];
}

export interface RunnersMe {
  runners: RunnerMachine[];
}

export interface RunnerUpdate {
  max_parallel: number;
}

/**
 * The recipient's own machines online: those serving `project_id` on a project's socket, all of them on
 * the socket without a project. Never about another user's machines (D8).
 */
export interface RunnerStatusEvent {
  type: 'RUNNER_STATUS';
  project_id: string | null;
  online: boolean;
  runners: string[];
}

// --- Clone pelas propriedades (epic 3a00a718, D11, D12) ---

/** `awaiting_confirmation`: opened by a card without the clone, waiting for the user's confirmation (RF-09);
 * `cancelled`: the machine pre-selected went offline before that confirmation (D8, D22). */
export type CloneStatus =
  | 'awaiting_confirmation'
  | 'pending'
  | 'cloning'
  | 'succeeded'
  | 'failed'
  | 'refused'
  | 'cancelled';

/** The last clone request of a project on a machine. */
export interface CloneRequestInfo {
  id: string;
  status: CloneStatus;
  /** As git reports it, e.g. "Receiving objects". */
  phase: string | null;
  percent: number | null;
  category: string | null;
  message: string | null;
  attempt: number;
  created_at: string;
  finished_at: string | null;
}

/** One of the current user's machines and the project's clone there (GET /projects/{id}/clones). */
export interface MachineClone {
  runner_id: string;
  runner_name: string;
  /** Repository link this row describes (v16, D3); absent on legacy single-repository rows. */
  repository_id?: string | null;
  online: boolean;
  /** `<root>/<repo>` on the machine; null when it never reported its root folder. */
  path: string | null;
  /** Repository folder name the user repeats to force a deletion (D3); null when the URL is unusable. */
  repo_name: string | null;
  cloned: boolean;
  clone: CloneRequestInfo | null;
  /** Clone plus job worktrees (D5). */
  size_bytes: number | null;
  /** Part of `size_bytes` taken by the project's job worktrees. */
  worktrees_size_bytes: number | null;
  measured_at: string | null;
  /** The clone's checkout at the last measurement; `dirty` null when the runner did not report it. */
  dirty: boolean | null;
  /** Branch checked out in the clone; null when detached or unknown. */
  branch: string | null;
  /** The known checkout is off the project's default branch (or detached). Informative only. */
  off_default_branch: boolean;
  /** Online, not cloned and no active request. */
  can_clone: boolean;
  /** Cloned on an online machine on protocol v11+: "Excluir clone" is enabled (D1, D7). */
  can_delete: boolean;
  /** Set when the folder was removed or invalidated outside the platform (D6). */
  removed_externally_at: string | null;
  removal_reason: CloneRemovalReason | null;
}

/** A job of the project still running on the machine: it blocks the deletion even with force (D4). */
export interface CloneActiveJob {
  job_id: string;
  kind: string;
  label: string;
}

/** Uncommitted or unpushed state found before a deletion without `force` (D4). */
export interface CloneGitIssue {
  path: string;
  scope: 'clone' | 'worktree';
  dirty: boolean;
  unpushed_branches: string[];
  stash_count: number;
}

/** Clones of one project repository across the user's machines (D5, RF-21). */
export interface RepositoryClones {
  repository_id: string;
  label: string;
  repo_url: string;
  repo_name: string | null;
  default_branch: string;
  machines: MachineClone[];
}

export interface ProjectClones {
  machines: MachineClone[];
  repositories?: RepositoryClones[];
}

/** The project's clone changed on one of the user's machines; sent to all of the user's sockets. */
export interface CloneStateEvent {
  type: 'CLONE_STATE';
  project_id: string;
  repository_id?: string | null;
  runner_id: string;
  machine: MachineClone;
}

/** One of the requester's machines online that may clone the project, with its occupation. */
export interface CloneMachineOption {
  runner_id: string;
  runner_name: string;
  /** `<root>/<repo>` on the machine; null when it never reported its root folder. */
  path: string | null;
  slot_jobs: number;
  max_parallel: number;
  /** Number of missing repositories from the batch on this machine (D14). */
  missing?: number;
}

/** One missing repository in a batch clone confirmation (D14). */
export interface CloneConfirmationRepo {
  repository_id: string;
  label: string;
  repo: string | null;
  path: string | null;
}

/** A clone a card asked for, waiting for the current user's confirmation (RF-06, RF-07, D12). */
export interface CloneConfirmation {
  request_id: string;
  batch_id?: string | null;
  project_id: string;
  project_name: string;
  /** `owner/repo`. */
  repo: string;
  repositories?: CloneConfirmationRepo[];
  machines: CloneMachineOption[];
  /** The least busy machine, pre-selected; null without machines online. */
  runner_id: string | null;
  created_at: string;
}

/** A clone request a card opened changed; sent to every socket of its requester (D9). Any status but
 * `awaiting_confirmation` closes the modal. */
export interface CloneRequestStateEvent {
  type: 'CLONE_REQUEST_STATE';
  project_id: string;
  request_id: string;
  batch_id?: string | null;
  status: CloneStatus;
  confirmation: CloneConfirmation | null;
}

export type ServerEvent =
  | { type: 'CARD_UPDATED'; card: TaskCard }
  | { type: 'LOG_STREAM'; task_id: string; job_id: string | null; stream: LogStream; chunk: string }
  | { type: 'EPIC_LOG'; epic_id: string; stream: LogStream; chunk: string }
  | { type: 'EPIC_UPDATED'; epic_id: string; status: EpicStatus; archived: boolean; product_in_review: boolean }
  | { type: 'EPIC_DELETED'; epic_id: string }
  | { type: 'CARD_DELETED'; card_id: string; epic_id: string | null }
  | { type: 'AGENT_RUN_UPDATED'; run: AgentRun }
  | { type: 'AGENTS_CHANGED'; project_id: string }
  | { type: 'AGENT_TAGS_CHANGED'; project_id: string }
  | { type: 'BOARDS_UPDATED'; project_id: string }
  | { type: 'CARD_HANDOFF'; card_id: string; column_key: ColumnKey; version: number }
  | SlotQueueEvent
  | RunnerStatusEvent
  | CloneStateEvent
  | CloneRequestStateEvent
  | DiscoverUpdatedEvent
  | DiscoverLogEvent
  | { type: 'PROJECT_UPDATED'; project_id: string }
  | { type: 'PONG' };

/** Default columns that have a next column, so auto-advance applies (every one but production). */
export type AdvanceableColumn = Exclude<DefaultColumnKey, 'production'>;

/** Instance-wide settings in effect (GET /settings). */
export interface AppSettings {
  /** The saved name, or AGENTIC_APP_NAME when none is saved. */
  instance_name: string;
  /** Auto-advance copied into the columns of each board created afterwards (feature 026). */
  new_project_auto_advance: Record<AdvanceableColumn, boolean>;
  structured_output_model_id?: string | null;
  structured_output_model?: ModelRef | null;
}

/** Body of PUT /settings. */
export interface AppSettingsUpdate {
  instance_name: string;
  new_project_auto_advance: Record<AdvanceableColumn, boolean>;
  structured_output_model_id?: string | null;
}

/** Body of POST /settings/structured-output/test. */
export interface StructuredOutputTestRequest {
  model_id: string;
}

/** Response of POST /settings/structured-output/test. */
export interface StructuredOutputTestResult {
  ok: boolean;
  provider: ProviderKind;
  model_identifier: string;
  effective_mode: Exclude<InstructorMode, 'auto'>;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  error: string | null;
}

// --- Discover (feature 019): ideas refined in a chat with the project's discover agent. ---

/** `awaiting`: registered, not started (no message, turn or agent yet). */
export type IdeaStatus = 'awaiting' | 'refining' | 'closed' | 'discarded';

export interface IdeaSummary {
  id: string;
  project_id: string;
  title: string;
  status: IdeaStatus;
  created_at: string;
  /** Last activity. */
  updated_at: string;
  epic_id: string | null;
  has_active_turn: boolean;
}

export interface IdeaPage {
  items: IdeaSummary[];
  next_offset: number | null;
  /** Ideas matching the filters. */
  total: number;
  /** All ideas of the project, ignoring the filters. */
  project_total: number;
}

/** Filters of the ideas list: `status` is repeated on the wire, `q` matches the title. */
export interface IdeaQuery {
  status?: IdeaStatus[];
  q?: string;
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
export type IdeaMessageKind = 'text' | 'questions' | 'answers' | 'error' | 'prd_status' | 'review_scope' | 'context';
export type IdeaMessageState = 'normal' | 'interrupted' | 'failed';
/** `empty`: a complement round closed with nothing new; the round stays open (AD-507). */
export type PrdStatus = 'generating' | 'ready' | 'failed' | 'empty';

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

/** What was read of the idea's context (D9): names and addresses only, never the content of the files. */
export interface ContextReadPayload {
  files: { id: string; name: string; char_count: number }[];
  links: { id: string; url: string; title: string | null }[];
}

/** A review round's opening system message (feature 029). */
export interface ReviewScopePayload {
  items: ReviewItem[];
  round_seq: number;
}

export interface ReviewItem {
  key: string;
  comment?: string | null;
}

export interface IdeaMessage {
  id: string;
  seq: number;
  author: IdeaMessageAuthor;
  kind: IdeaMessageKind;
  body: string | null;
  payload: QuestionsPayload | AnswersPayload | PrdStatusPayload | ReviewScopePayload | ContextReadPayload | null;
  state: IdeaMessageState;
  turn_id: string | null;
  created_at: string;
}

export type IdeaTurnKind = 'chat' | 'close' | 'tech_close';
export type IdeaTurnStatus = 'waiting_clone' | 'running' | 'succeeded' | 'failed' | 'cancelled';

export interface IdeaTurn {
  id: string;
  kind: IdeaTurnKind;
  status: IdeaTurnStatus;
  agent_name: string | null;
  /** Effort recorded in the turn's snapshot (epic f075e931, D13); absent in turns from before it. */
  effort?: EffortLevel | null;
  started_at: string;
  finished_at: string | null;
}

export interface IdeaDraft {
  title: string;
  objective: string;
  prd: string;
  drafted_at: string;
}

/** A Markdown file of an idea's context: its metadata only, the content never comes with the idea (D3). */
export interface IdeaFile {
  id: string;
  name: string;
  /** Code points of the stored text (BOM removed). */
  char_count: number;
  /** UTF-8 bytes of the stored text. */
  byte_size: number;
  created_by: UserRef | null;
  created_at: string;
}

/** A reference link of an idea's context: the address and what people wrote about it; the page is never read. */
export interface IdeaLink {
  id: string;
  url: string;
  title: string | null;
  description: string | null;
  created_by: UserRef | null;
  created_at: string;
}

/** The fields of POST /ideas/{id}/links; the backend strips them, and a blank title or description becomes null. */
export interface IdeaLinkInput {
  url: string;
  title?: string;
  description?: string;
}

/** GET /ideas/{id}/files/{file_id}: the file with its content, the only place the content comes from (D3). */
export interface IdeaFileContent extends IdeaFile {
  content: string;
}

export interface ContextLimit {
  used: number;
  max: number;
}

/** What the idea carries as context and how much of each limit it uses (D3, D5). */
export interface IdeaContext {
  files: IdeaFile[];
  links: IdeaLink[];
  limits: { files: ContextLimit; chars: ContextLimit; links: ContextLimit };
}

export interface IdeaFileInput {
  name: string;
  content: string;
}

/** A file the context did not take: `message` is worded by the backend, `code` is for the program. */
export interface IdeaFileRejection {
  name: string;
  code: string;
  message: string;
}

/** POST /ideas/{id}/files: the idea (with the files taken) and the files refused, even when none was taken. */
export interface IdeaFilesAdded {
  idea: Idea;
  rejected: IdeaFileRejection[];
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
  /** Null until the refinement starts (awaiting ideas, and the ones that predate the two-step flow). */
  started_at: string | null;
  context_revision: number;
  /** Files and links attached as context (the empty context on ideas that predate it) and the limits in use. */
  context: IdeaContext;
  /** The latest turn when it is a failed chat turn: what "Tentar novamente" runs again. */
  retry_turn_id: string | null;
}

/** GET /ideas/{id}/messages/{message_id}/restart-preview: what restarting from an agent reply discards. */
export interface RestartPreview {
  message_id: string;
  /** The chosen reply and every active message after it. */
  messages_count: number;
  /** The PRD draft came from the discarded part of the conversation and is cleared. */
  draft_discarded: boolean;
  /** The idea was confirmed into an epic in planning: restarting puts the epic's product in review (D7). */
  reopens_product: boolean;
  /** Technical chat (D9): seqs of the rounds reverted (the reply's round reopens, later ones are archived). */
  rounds_reverted: number[];
  /** Technical chat (D9): keys of the decisions those rounds changed, back to how they were before. */
  decisions_reverted: string[];
}

export interface IdeaConfirm {
  title: string;
  objective: string;
  prd: string;
  board_id?: string;
}

export interface IdeaConfirmed {
  idea: Idea;
  epic_id: string;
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
export type UsageSource = 'card' | 'epic' | 'discover' | 'backend';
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
  /** True when the total sums CLI-reported and calculated costs. Absent on older servers. */
  mixed_cost_sources?: boolean;
}

/** GET /projects/{id}/epics/{id}/usage: everything the epic consumed, over its whole history. */
export interface UsageRepositoryRow {
  repository_id: string | null;
  label: string | null;
  project_id: string | null;
  project_name: string | null;
  unlinked?: boolean;
  cost_usd: number | null;
  tokens: TokenTotals;
  runs: number;
  no_data_runs: number;
}

export interface EpicUsage {
  cost_usd: number;
  tokens: TokenTotals;
  runs: number;
  /** Records without a cost: their tokens are in `tokens`, their US$ is not in `cost_usd` (partial estimate). */
  no_data_runs: number;
  by_repository?: UsageRepositoryRow[];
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

/**
 * Tokens of a group of calls told apart by who made them (epic f8e061c6, D5). `main` and `subagent` are null when the
 * group has no call whose every step has an origin; `unidentified` sums the totals of the other calls, not their steps.
 * `partial_calls` counts the calls cut at the runner's step cap.
 */
export interface OriginTotals {
  main: TokenTotals | null;
  subagent: TokenTotals | null;
  unidentified: TokenTotals;
  unidentified_calls: number;
  partial_calls: number;
}

export interface UsageAgentRow {
  key: string;
  agent_id: string | null;
  name: string;
  project_id: string | null;
  project_name: string | null;
  is_global?: boolean;
  deleted: boolean;
  cost_usd: number | null;
  tokens: TokenTotals;
  runs: number;
  avg_cost_per_run: number | null;
  avg_duration_ms: number | null;
  avg_num_turns: number | null;
  no_data_runs: number;
  versions: UsageAgentVersion[];
  /** Null when the row has only platform calls or calls without usage data; absent on older servers. */
  origin_split?: OriginTotals | null;
}

export type UsageCostSource = 'cli' | 'calculated' | 'mixed';

export interface UsageModelRow {
  model: string;
  cost_usd: number | null;
  tokens: TokenTotals;
  /** Where the cost came from; absent on older servers (treated as CLI). */
  cost_source?: UsageCostSource | null;
}

export interface UsageSummary {
  data_since: string | null;
  range: { from: string; to: string; tz: string; granularity: UsageGranularity };
  totals: UsageTotals;
  series: { series_keys: string[]; buckets: UsageBucket[] };
  agents: UsageAgentRow[];
  models: UsageModelRow[];
  by_repository?: UsageRepositoryRow[];
  /** Earliest call with the split by origin, whatever the period; null when there is none. Absent on older servers. */
  origin_since?: string | null;
}

export interface UsageAgentOption {
  key: string;
  name: string;
  project_id: string | null;
  project_name: string | null;
  is_global?: boolean;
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
  /** An epic id or `none` (usage without an epic). */
  epic_id?: string;
  /** A repository link id or `none` (project-level planning usage). */
  repository_id?: string;
}

export interface HandoffMetricsQuery {
  from: string;
  to: string;
  tz: string;
  project_id?: string;
  board_id?: string;
}

export interface HandoffChars {
  samples: number;
  median: number | null;
  p90: number | null;
  max: number | null;
}

export interface HandoffAgentVersions {
  agent_id: string | null;
  agent_name: string | null;
  versions: number;
}

export interface HandoffDiscardReason {
  reason: string;
  count: number;
}

export interface HandoffStepAgent {
  agent_id: string | null;
  agent_name: string | null;
  agent_version: number | null;
  runs: number;
}

export interface HandoffConsumedVersion {
  handoff_id: string;
  agent_name: string | null;
  agent_version: number | null;
  seq: number | null;
  column_key: string | null;
  count: number;
}

export interface HandoffStepMetrics {
  board_id: string | null;
  column_key: string;
  column_name: string;
  step_index: number;
  executions: number;
  failures: number;
  failures_per_100: number | null;
  rework: number;
  rework_per_card: number | null;
  agents: HandoffStepAgent[];
  consumed_versions: HandoffConsumedVersion[];
  pre_rollout_chars: HandoffChars;
  post_rollout_chars: HandoffChars;
  missing_input_warnings: number;
  extras_truncated: number;
  handoff_invalid: number;
  handoff_recoveries: number;
}

export interface HandoffColumnMetrics {
  board_id: string | null;
  column_key: string;
  column_name: string;
  executions: number;
  failures: number;
  failures_per_100: number | null;
  rework: number;
  rework_per_card: number | null;
  versions: number;
  versions_by_agent: HandoffAgentVersions[];
  accepted_pct: number | null;
  files_read_pct: number | null;
  discards_by_reason: HandoffDiscardReason[];
  retries: number;
  unrecoverable: number;
  consumed_chars: HandoffChars;
  pre_rollout_chars: HandoffChars;
  post_rollout_chars: HandoffChars;
  missing_input_warnings: number;
  extras_truncated: number;
  handoff_invalid: number;
  handoff_recoveries: number;
}

export interface HandoffMetricsRead {
  range: { from: string; to: string; tz: string; granularity: UsageGranularity };
  columns: HandoffColumnMetrics[];
  steps: HandoffStepMetrics[];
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

// ---------- agent calls of a project (registro de chamadas, D7) ----------

export type AgentCallSort = 'cost' | 'tokens' | 'steps' | 'date';
export type SortOrder = 'asc' | 'desc';

/** One call (usage record) in the project list. */
export interface AgentCall {
  id: string;
  agent_run_id: string | null;
  discover_turn_id: string | null;
  retry_of_run_id: string | null;
  source: UsageSource;
  agent_id: string | null;
  agent_name: string;
  agent_version: number | null;
  stage_kind: string | null;
  stage_key: string | null;
  stage_label: string | null;
  run_status: string;
  occurred_at: string;
  state: UsageState;
  tokens: TokenTotals;
  cost_usd: number | null;
  duration_ms: number | null;
  num_turns: number | null;
  output_chars: number | null;
  output_kind: string | null;
  tool_signature: string | null;
  /** False when the call has totals only: shown as "sem detalhe por passo". */
  steps_reported: boolean;
  steps_count: number | null;
  mechanical_steps: number | null;
  tool_call_count: number | null;
}

export interface AgentCallPage {
  items: AgentCall[];
  total: number;
  limit: number;
  offset: number;
  /** Earliest call with per-step detail; null when the project has none. */
  steps_since: string | null;
}

export interface AgentCallStepTool {
  name: string;
  /** Summarized target of the tool call (e.g. `git commit`), never the full command. */
  target: string | null;
}

export interface AgentCallStep {
  position: number;
  model: string | null;
  tokens: TokenTotals;
  text_chars: number | null;
  tools: AgentCallStepTool[];
  /** Who made the step; null when unknown (older calls, older runners, other harnesses). */
  origin: CallStepOrigin | null;
  /** False when the provider sent no counter at all (the four are zero); computed on read. */
  tokens_reported: boolean;
}

export type CallStepOrigin = 'main' | 'subagent';

/** The steps one origin made in a call and their tokens. */
export interface OriginBucket {
  steps: number;
  tokens: TokenTotals;
}

/**
 * Who made the steps of a call. With `reported`, `main` and `subagent` are set (zero is real data) and
 * `unidentified` is null; otherwise `unidentified` holds every step. `partial`: the call hit the step cap.
 */
export interface OriginSplit {
  reported: boolean;
  partial: boolean;
  main: OriginBucket | null;
  subagent: OriginBucket | null;
  unidentified: OriginBucket | null;
}

export interface AgentCallDetail extends AgentCall {
  models: RunModelUsage[];
  steps: AgentCallStep[];
  /** Null when the call has no per-step detail. */
  origin_split: OriginSplit | null;
}

export interface AgentCallQuery {
  from: string;
  to: string;
  tz: string;
  agent?: string;
  stage_kind?: string;
  stage_key?: string;
  status?: UsageRunStatus[];
  state?: UsageState[];
  sort?: AgentCallSort;
  order?: SortOrder;
  limit?: number;
  offset?: number;
  /** A repository link id or `none` (project-level planning usage). */
  repository_id?: string;
}

/** A stage a call happened in (from the call groups), to fill the stage filter. */
export interface AgentCallStageOption {
  stage_kind: string | null;
  stage_key: string | null;
  stage_label: string | null;
}

/** One of the savings signals of a group, with the lever it suggests. */
export interface CandidateSignal {
  key: string;
  label: string;
  active: boolean;
  /** The measured value (a ratio; tokens per step for the inflated context) and the limit that turns it on. */
  value: number | null;
  threshold: number;
  lever: string;
}

export interface SignatureCount {
  tool_signature: string;
  calls: number;
}

/** What the user decided for a group; `none` ("sem decisão") is only sent, never stored. */
export type TriageDecision = 'script' | 'smaller_model' | 'cache' | 'keep';
export type TriageDecisionInput = TriageDecision | 'none';

/** The current decision of a group: only the last one is kept (D9). */
export interface AgentCallTriage {
  decision: TriageDecision;
  note: string | null;
  decided_by: UserRef | null;
  decided_at: string;
  /** Version of the agent when the decision was made. */
  agent_version: number | null;
}

export const TRIAGE_NOTE_MAX = 280;

/** Identifies the group (stage + agent: by id, or by name once the agent was deleted) and its decision. */
export interface AgentCallTriageWrite {
  stage_kind: string;
  stage_key: string;
  agent_id: string | null;
  agent_name: string;
  decision: TriageDecisionInput;
  note: string | null;
}

/** Calls of one agent in one stage, with their metrics and savings signals (registro de chamadas, D8). */
export interface AgentCallGroup extends AgentCallStageOption {
  agent_id: string | null;
  agent_name: string;
  deleted: boolean;
  calls: number;
  /** Sum of the known costs only; null when no call has a cost. */
  cost_usd: number | null;
  /** Average over the calls that have a cost. */
  avg_cost_usd: number | null;
  calls_without_cost: number;
  tokens: TokenTotals;
  top_signatures: SignatureCount[];
  wasted_tokens: number;
  signals: CandidateSignal[];
  triage: AgentCallTriage | null;
  /** The agent's version in the group's latest call differs from the one the decision was made on. */
  agent_changed: boolean;
  /** Null when the group has only platform calls or calls without usage data; absent on older servers. */
  origin_split?: OriginTotals | null;
}

export interface AgentCallGroupList {
  items: AgentCallGroup[];
  /** Earliest call with the split by origin, whatever the period; null when there is none. */
  origin_since?: string | null;
}

/** Shell operating picture (feature 037): job counts, tokens today and a short recent-activity feed. */
export interface OperationsCounts {
  running: number;
  queued: number;
  failed: number;
}

export interface TokensToday {
  total: number;
  cost_usd: number;
}

/** Per-project job counts for the home cards (feature 038). */
export interface ProjectOperations {
  project_id: string;
  running: number;
  queued: number;
  failed: number;
}

export type ActivityState = 'running' | 'queued' | 'failed' | 'ready_for_review' | 'success' | 'cancelled';

export interface ActivityItem {
  id: string;
  project_id: string;
  project_name: string;
  kind: 'card' | 'epic';
  state: ActivityState;
  title: string;
  updated_at: string;
}

export interface OperationsSummary {
  counts: OperationsCounts;
  tokens_today: TokensToday;
  recent: ActivityItem[];
  projects: ProjectOperations[];
}

export const NOTE_TEXT_MAX = 20_000;

export type NoteStatus = 'active' | 'archived';

export interface Note {
  id: string;
  user_id: string;
  project_id: string | null;
  text: string;
  status: NoteStatus;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
}

export interface NotePage {
  items: Note[];
  next_offset: number | null;
}

export interface NoteCreate {
  text: string;
  project_id?: string | null;
}

export interface NoteUpdate {
  text?: string;
  project_id?: string | null;
}

export interface NoteListParams {
  status?: NoteStatus;
  project_id?: string;
  unassigned_only?: boolean;
  include_unassigned?: boolean;
  limit?: number;
  offset?: number;
}
