export const KANBAN_COLUMNS = ['backlog', 'todo', 'doing', 'review', 'staging', 'production'] as const;
export type KanbanColumn = (typeof KANBAN_COLUMNS)[number];

export const COLUMN_LABELS: Record<KanbanColumn, string> = {
  backlog: 'Backlog',
  todo: 'To Do',
  doing: 'Doing',
  review: 'Review',
  staging: 'Staging',
  production: 'Production',
};

export const DELIVERY_PHASES = [
  'discovery',
  'technical_studies',
  'technical_decisions',
  'task_breakdown',
  'execution',
] as const;
export type DeliveryPhase = (typeof DELIVERY_PHASES)[number];
export type RefinementPhase = Exclude<DeliveryPhase, 'execution'>;

export const PHASE_LABELS: Record<DeliveryPhase, string> = {
  discovery: 'Discovery',
  technical_studies: 'Estudos Técnicos',
  technical_decisions: 'Decisões Técnicas',
  task_breakdown: 'Lista de Tarefas',
  execution: 'Execução',
};

export type CardStatus =
  | 'idle'
  | 'queued'
  | 'running'
  | 'ready_for_review'
  | 'success'
  | 'failed'
  | 'runner_disconnected'
  | 'cancelled';

export type StageStatus = 'draft' | 'running' | 'approved' | 'failed';
export type LogStream = 'stdout' | 'stderr' | 'system';

export interface AgentSpec {
  name: string;
  model?: string | null;
  prompt: string;
  skills: string[];
  command?: string | null;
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
}

export interface ProjectCreated extends Project {
  runner_token: string;
}

export interface ColumnPipeline {
  agents: AgentSpec[];
  auto_advance: boolean;
}

export interface Pipeline {
  phases: Record<DeliveryPhase, AgentSpec[]>;
  columns: Record<KanbanColumn, ColumnPipeline>;
}

export interface TaskCard {
  id: string;
  project_id: string;
  delivery_id: string;
  title: string;
  description: string;
  column: KanbanColumn;
  position: number;
  status: CardStatus;
  branch_name: string | null;
  commit_hash: string | null;
  last_summary: string | null;
  last_error: string | null;
  current_job_id: string | null;
  is_archived: boolean;
  archived_at: string | null;
  created_at: string;
  updated_at: string;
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
  created_at: string;
  updated_at: string;
}

export interface Delivery extends DeliverySummary {
  stages: Stage[];
  cards: TaskCard[];
}

export interface AgentRunLog {
  job_id: string;
  column: KanbanColumn;
  seq: number;
  stream: LogStream;
  chunk: string;
  created_at: string;
}

export type ServerEvent =
  | { type: 'RUNNER_STATUS'; project_id: string; online: boolean; runners: string[] }
  | { type: 'CARD_UPDATED'; card: TaskCard }
  | { type: 'LOG_STREAM'; task_id: string; job_id: string | null; stream: LogStream; chunk: string }
  | { type: 'STAGE_LOG'; delivery_id: string; phase: DeliveryPhase; stream: LogStream; chunk: string }
  | { type: 'DELIVERY_UPDATED'; delivery_id: string; phase: DeliveryPhase }
  | { type: 'PONG' };
