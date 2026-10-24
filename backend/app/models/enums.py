from enum import StrEnum


class KanbanColumn(StrEnum):
    BACKLOG = "backlog"
    TODO = "todo"
    DOING = "doing"
    REVIEW = "review"
    STAGING = "staging"
    PRODUCTION = "production"

    def next(self) -> "KanbanColumn | None":
        order = list(KanbanColumn)
        idx = order.index(self)
        return order[idx + 1] if idx + 1 < len(order) else None


class DeliveryPhase(StrEnum):
    DISCOVERY = "discovery"
    TECHNICAL_STUDIES = "technical_studies"
    TECHNICAL_DECISIONS = "technical_decisions"
    TASK_BREAKDOWN = "task_breakdown"
    EXECUTION = "execution"

    def next(self) -> "DeliveryPhase | None":
        order = list(DeliveryPhase)
        idx = order.index(self)
        return order[idx + 1] if idx + 1 < len(order) else None


# Phases whose artifacts are produced (and approved) before execution starts.
REFINEMENT_PHASES: tuple[DeliveryPhase, ...] = (
    DeliveryPhase.DISCOVERY,
    DeliveryPhase.TECHNICAL_STUDIES,
    DeliveryPhase.TECHNICAL_DECISIONS,
    DeliveryPhase.TASK_BREAKDOWN,
)


class DeliveryArchiveAction(StrEnum):
    ARCHIVE = "archive"
    UNARCHIVE = "unarchive"


class StageStatus(StrEnum):
    DRAFT = "draft"
    RUNNING = "running"
    APPROVED = "approved"
    FAILED = "failed"


class CardStatus(StrEnum):
    IDLE = "idle"
    QUEUED = "queued"  # column has agents but no runner online yet
    RUNNING = "running"
    READY_FOR_REVIEW = "ready_for_review"  # success without auto_advance
    SUCCESS = "success"
    FAILED = "failed"
    RUNNER_DISCONNECTED = "runner_disconnected"
    CANCELLED = "cancelled"


class LogStream(StrEnum):
    STDOUT = "stdout"
    STDERR = "stderr"
    SYSTEM = "system"


class PipelineScope(StrEnum):
    PHASE = "phase"
    COLUMN = "column"


class AgentRunStatus(StrEnum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"
    CANCELLED = "cancelled"
    SKIPPED = "skipped"
