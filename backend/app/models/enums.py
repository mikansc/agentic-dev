from enum import StrEnum


# Kanban columns are configured per board (table board_columns, ADR-0016). Which column is the initial one and
# which is the final one is the column's `role`, chosen by the user (issue #681): no rule reads these keys.
# They only name the columns a NEW board starts with (the first is initial, the last is final).
DEFAULT_INITIAL_KEY = "backlog"
DEFAULT_FINAL_KEY = "production"
# (key, name) of the columns every board starts with.
DEFAULT_COLUMNS: tuple[tuple[str, str], ...] = (
    (DEFAULT_INITIAL_KEY, "Backlog"),
    ("todo", "To Do"),
    ("doing", "Doing"),
    ("review", "Review"),
    ("staging", "Staging"),
    (DEFAULT_FINAL_KEY, "Production"),
)
COLUMN_KEY_MAX = 40
COLUMN_NAME_MAX = 60
COLUMN_DESCRIPTION_MAX = 80
MAX_COLUMNS = 12
BOARD_NAME_MAX = 60
BOARD_DESCRIPTION_MAX = 160
BOARD_PREFIX_MIN = 2
BOARD_PREFIX_MAX = 10


class ColumnRole(StrEnum):
    INITIAL = "initial"
    FINAL = "final"
    FREE = "free"


class EpicArchiveAction(StrEnum):
    ARCHIVE = "archive"
    UNARCHIVE = "unarchive"


# ---------- epics (feature 029, ADR-0019) ----------


class EpicStatus(StrEnum):
    PLANNING = "planning"  # PRD approved; technical epic being refined or reviewed
    PREPARING = "preparing"  # approved: feature branch, ADRs and cards being prepared
    PREPARE_FAILED = "prepare_failed"
    EXECUTING = "executing"  # cards on the board
    COMPLETED = "completed"  # the feature PR was merged into the base branch


class FeaturePrState(StrEnum):
    OPEN = "open"
    CLOSED = "closed"
    MERGED = "merged"


class PrepareStatus(StrEnum):
    """Where an affected repository's preparation is (epic 1e9a218d, D11, D12)."""

    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class PrepareAction(StrEnum):
    """What an affected repository's preparation does: create the feature branch, or update its ADRs (D11)."""

    PREPARE = "prepare"
    UPDATE_ADRS = "update_adrs"


class AdrCommentStatus(StrEnum):
    """Lifecycle of the single PR ADR comment for a repository when `write_adrs` is disabled (epic 3d2480e6, D1)."""

    PENDING = "pending"
    RUNNING = "running"
    PUBLISHED = "published"
    FAILED = "failed"


class TechRoundKind(StrEnum):
    INITIAL = "initial"
    REVIEW = "review"
    COMPLEMENT = "complement"


class DecisionReviewState(StrEnum):
    APPROVED = "approved"
    REVIEW = "review"


class CardType(StrEnum):
    """What the card is (tipos de card no Kanban, D1); the labels live in the UI, the API keeps the keys."""

    TASK = "task"
    EPIC = "epic"
    BUG = "bug"
    STUDY = "study"


class CardStatus(StrEnum):
    IDLE = "idle"
    QUEUED = "queued"  # column has agents but no runner online yet
    WAITING_SLOT = "waiting_slot"  # runner online but no free slot
    # Runner online but none of the requester's machines has the project's clone (epic 3a00a718, D2):
    # waits for the clone request, with no timeout (RF-03, RF-04).
    WAITING_CLONE = "waiting_clone"
    RUNNING = "running"
    READY_FOR_REVIEW = "ready_for_review"  # success without auto_advance
    SUCCESS = "success"
    FAILED = "failed"
    RUNNER_DISCONNECTED = "runner_disconnected"
    CANCELLED = "cancelled"


class JobKind(StrEnum):
    """Kind of a job in flight on a runner (feature 028); card jobs and some epic jobs take a slot."""

    CARD = "card"
    EPIC = "epic"
    DISCOVER = "discover"


class HandoffOrigin(StrEnum):
    """Who wrote a version of a card's column handoff (feature 027)."""

    AGENT = "agent"
    HUMAN = "human"


class LogStream(StrEnum):
    STDOUT = "stdout"
    STDERR = "stderr"
    SYSTEM = "system"


class PipelineScope(StrEnum):
    COLUMN = "column"
    # The project-level scopes have at most one step and a single target each (features 019 and 029).
    DISCOVER = "discover"
    TECHNICAL = "technical"
    CARD_GENERATION = "card_generation"
    # Runs of the delivery phases removed by feature 029: kept for their history and usage, never configurable.
    LEGACY_PHASE = "phase"


# The only target of each project-level pipeline scope.
DISCOVER_TARGET = "discover"
TECHNICAL_TARGET = "technical"
CARD_GENERATION_TARGET = "card_generation"
PROJECT_SCOPE_TARGETS: dict[PipelineScope, str] = {
    PipelineScope.DISCOVER: DISCOVER_TARGET,
    PipelineScope.TECHNICAL: TECHNICAL_TARGET,
    PipelineScope.CARD_GENERATION: CARD_GENERATION_TARGET,
}


class AgentRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class AgentRunOutcome(StrEnum):
    """What the platform saw of a finished run (feature 039): the declared verdict or, absent one, the
    run status. NULL for skipped/cancelled runs and for rows created before migration 0039."""

    SUCCESS = "success"
    ERROR = "error"


class UsageState(StrEnum):
    """How much of an execution's Claude usage is known (feature 020, ADR-0013)."""

    COMPLETE = "complete"  # the final `result` event arrived: tokens and cost
    PARTIAL = "partial"  # interrupted: tokens seen so far, cost unknown
    NONE = "none"  # nothing reported (custom command, older runner)


class UsageSource(StrEnum):
    CARD = "card"
    EPIC = "epic"
    DISCOVER = "discover"
    BACKEND = "backend"


# ---------- multi-provider models & structured output (feature 034) ----------


class ProviderKind(StrEnum):
    ANTHROPIC = "anthropic"
    OPENAI = "openai"
    GEMINI = "gemini"
    DEEPSEEK = "deepseek"
    OPENROUTER = "openrouter"
    OLLAMA = "ollama"
    OPENAI_COMPATIBLE = "openai_compatible"


CLOUD_DEFAULT_URL_PROVIDERS = frozenset(
    {
        ProviderKind.ANTHROPIC,
        ProviderKind.OPENAI,
        ProviderKind.GEMINI,
        ProviderKind.DEEPSEEK,
        ProviderKind.OPENROUTER,
    }
)
REQUIRED_URL_PROVIDERS = frozenset(
    {
        ProviderKind.OLLAMA,
        ProviderKind.OPENAI_COMPATIBLE,
    }
)


class ModelHarness(StrEnum):
    CLAUDE = "claude"
    AGY = "agy"
    CODEX = "codex"
    LITELLM = "litellm"


class EffortLevel(StrEnum):
    """Reasoning effort levels a harness accepts, declared by the registry (epic f075e931, D1)."""

    NONE = "none"
    MINIMAL = "minimal"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    XHIGH = "xhigh"
    MAX = "max"


class InstructorMode(StrEnum):
    AUTO = "auto"
    TOOLS = "tools"
    JSON = "json"
    MD_JSON = "md_json"


class UsageTriageDecision(StrEnum):
    """What the user decided for a group of agent calls (registro de chamadas, D9)."""

    SCRIPT = "script"
    SMALLER_MODEL = "smaller_model"
    CACHE = "cache"
    KEEP = "keep"


class TokenScope(StrEnum):
    """What a personal access token may do: `read` is limited to GET/HEAD/OPTIONS (ADR-0007).

    `runner` only connects a Local Runner over /ws/runners; REST and MCP refuse it (AD-134, epic D3).
    """

    READ = "read"
    WRITE = "write"
    RUNNER = "runner"


class UserRole(StrEnum):
    """Admins hold every permission; members none (feature 012, ADR-0009)."""

    ADMIN = "admin"
    MEMBER = "member"


class UserStatus(StrEnum):
    """`pending` until the first GitHub login; `disabled` users cannot sign in or use tokens."""

    PENDING = "pending"
    ACTIVE = "active"
    DISABLED = "disabled"


class AuditEventType(StrEnum):
    LOGIN = "login"
    LOGIN_REFUSED = "login_refused"
    LOGOUT = "logout"
    ACCOUNT_LINKED = "account_linked"
    USER_CREATED = "user_created"
    EMAIL_CHANGED = "email_changed"
    ROLE_CHANGED = "role_changed"
    USER_DISABLED = "user_disabled"
    USER_REACTIVATED = "user_reactivated"
    ROOT_CREATED = "root_created"
    DISPATCH_ACCESS_DENIED = "dispatch_access_denied"


# ---------- discover (feature 019) ----------


class IdeaKind(StrEnum):
    """`product` ideas become epics; a `technical` conversation refines one epic's technical epic (029)."""

    PRODUCT = "product"
    TECHNICAL = "technical"


class IdeaStatus(StrEnum):
    AWAITING = "awaiting"  # registered, not started: no message, turn or agent yet (D1)
    REFINING = "refining"
    CLOSED = "closed"  # became an Epic; read-only
    DISCARDED = "discarded"  # read-only


class DiscoverAuthor(StrEnum):
    USER = "user"
    AGENT = "agent"
    SYSTEM = "system"


class DiscoverMessageKind(StrEnum):
    TEXT = "text"
    QUESTIONS = "questions"
    ANSWERS = "answers"
    ERROR = "error"
    PRD_STATUS = "prd_status"
    REVIEW_SCOPE = "review_scope"  # system message opening a review round (feature 029)
    CONTEXT = "context"  # system message: what was read of the idea's context, right after the 1st message (D9)


class DiscoverMessageState(StrEnum):
    """Only user messages (`text`, `answers`) leave `normal`, when the turn they started does not succeed."""

    NORMAL = "normal"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class DiscoverTurnKind(StrEnum):
    CHAT = "chat"
    CLOSE = "close"  # asks the agent for the PRD
    TECH_CLOSE = "tech_close"  # asks the technical agent for the decisions (feature 029)


class DiscoverTurnStatus(StrEnum):
    RUNNING = "running"
    # The requester's machines are online but none has the project's clone (epic 3a00a718, D2): the turn
    # waits for the clone, with no timeout, and goes on once it is in place (RF-16).
    WAITING_CLONE = "waiting_clone"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"


# ---------- clone pelas propriedades (epic 3a00a718, D3, D4) ----------


class CloneStatus(StrEnum):
    """Lifecycle of a clone request of one project on one machine (D4)."""

    # Opened by a dispatch without the clone (RF-01): nothing reaches the machine before the user confirms
    # (RF-09); the machine is the one pre-selected, and the confirmation may pick another (RF-06).
    AWAITING_CONFIRMATION = "awaiting_confirmation"
    PENDING = "pending"  # confirmed, CLONE_REQUEST not acknowledged by progress yet
    CLONING = "cloning"  # the runner reported progress
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    REFUSED = "refused"  # the user refused the confirmation (RF-08)
    CANCELLED = "cancelled"  # the machine pre-selected went offline before the confirmation (D8, D22)


# At most one request per (project, machine) in these statuses (partial unique index, D4).
ACTIVE_CLONE_STATUSES = (CloneStatus.AWAITING_CONFIRMATION, CloneStatus.PENDING, CloneStatus.CLONING)
# Confirmed and handed to the machine: the only ones the runner reports on.
IN_FLIGHT_CLONE_STATUSES = (CloneStatus.PENDING, CloneStatus.CLONING)


# ---------- personal notes (epic bc12fa44, D1) ----------


class NoteStatus(StrEnum):
    """Lifecycle of a personal note: active or archived (no permanent deletion)."""

    ACTIVE = "active"
    ARCHIVED = "archived"
