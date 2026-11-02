from enum import StrEnum


# Kanban columns are configured per board (table board_columns, ADR-0016). Every board keeps an
# initial and a final column whose keys never change; the others are added, renamed and removed.
INITIAL_KEY = "backlog"  # new cards land here; only here can they be edited or deleted
FINAL_KEY = "production"  # a successful run here (or entering it without agents) archives the card
# (key, name) of the columns every board starts with.
DEFAULT_COLUMNS: tuple[tuple[str, str], ...] = (
    (INITIAL_KEY, "Backlog"),
    ("todo", "To Do"),
    ("doing", "Doing"),
    ("review", "Review"),
    ("staging", "Staging"),
    (FINAL_KEY, "Production"),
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


# Delivery phases are configured per project (table delivery_phases, ADR-0005). Columns that
# reference a phase store its immutable key; these two keys are fixed and always come last.
TASK_BREAKDOWN = "task_breakdown"  # leaving it generates the Kanban cards
EXECUTION = "execution"  # the Kanban board itself
FIXED_PHASES: tuple[str, ...] = (TASK_BREAKDOWN, EXECUTION)
# (key, name, description) of the phases every project starts with.
DEFAULT_PHASES: tuple[tuple[str, str, str], ...] = (
    ("discovery", "Discovery", "Requisitos, escopo e critérios de aceite"),
    ("technical_studies", "Estudos Técnicos", "Inspeção do código e provas de viabilidade"),
    ("technical_decisions", "Decisões Técnicas", "Decisões de arquitetura registradas em ADRs"),
    (TASK_BREAKDOWN, "Lista de Tarefas", "Quebra em tarefas que viram cards no Kanban"),
    (EXECUTION, "Execução", "Implementação das tarefas no Kanban"),
)
PHASE_KEY_MAX = 40
PHASE_NAME_MAX = 60
PHASE_DESCRIPTION_MAX = 80
MAX_PHASES = 12


class DeliveryArchiveAction(StrEnum):
    ARCHIVE = "archive"
    UNARCHIVE = "unarchive"


class StageStatus(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    APPROVED = "approved"
    FAILED = "failed"
    WAITING_SLOT = "waiting_slot"  # runner online but no free slot (feature 028)


class CardStatus(StrEnum):
    IDLE = "idle"
    QUEUED = "queued"  # column has agents but no runner online yet
    WAITING_SLOT = "waiting_slot"  # runner online but no free slot
    RUNNING = "running"
    READY_FOR_REVIEW = "ready_for_review"  # success without auto_advance
    SUCCESS = "success"
    FAILED = "failed"
    RUNNER_DISCONNECTED = "runner_disconnected"
    CANCELLED = "cancelled"


class JobKind(StrEnum):
    """Kind of a job in flight on a runner (feature 028); only card and stage jobs take a slot."""

    CARD = "card"
    STAGE = "stage"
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
    PHASE = "phase"
    COLUMN = "column"
    DISCOVER = "discover"  # at most one step, target DISCOVER_TARGET (feature 019, R10)


# The only target of the discover pipeline scope.
DISCOVER_TARGET = "discover"


class AgentRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"


class UsageState(StrEnum):
    """How much of an execution's Claude usage is known (feature 020, ADR-0013)."""

    COMPLETE = "complete"  # the final `result` event arrived: tokens and cost
    PARTIAL = "partial"  # interrupted: tokens seen so far, cost unknown
    NONE = "none"  # nothing reported (custom command, older runner)


class UsageSource(StrEnum):
    CARD = "card"
    STAGE = "stage"
    DISCOVER = "discover"


class TokenScope(StrEnum):
    """What a personal access token may do: `read` is limited to GET/HEAD/OPTIONS (ADR-0007)."""

    READ = "read"
    WRITE = "write"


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


# ---------- discover (feature 019) ----------


class IdeaStatus(StrEnum):
    REFINING = "refining"
    CLOSED = "closed"  # became a Delivery; read-only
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


class DiscoverMessageState(StrEnum):
    """Only user messages (`text`, `answers`) leave `normal`, when the turn they started does not succeed."""

    NORMAL = "normal"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class DiscoverTurnKind(StrEnum):
    CHAT = "chat"
    CLOSE = "close"  # asks the agent for the PRD


class DiscoverTurnStatus(StrEnum):
    RUNNING = "running"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELLED = "cancelled"
