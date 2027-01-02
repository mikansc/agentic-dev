"""One-page report of an epic (built in services/epic_report.py)."""

import uuid
from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, computed_field

from app.models.enums import AgentRunStatus, CardStatus, EpicArchiveAction, EpicStatus, PipelineScope
from app.schemas.agents import RunWarning
from app.schemas.epic import EpicSummary
from app.schemas.usage import TokenTotals


class RunResult(BaseModel):
    """Latest result of one agent in a card's column (or in an epic job)."""

    agent_id: uuid.UUID | None
    agent_name: str
    scope: PipelineScope
    target: str
    # Column name for card runs; the report carries names so it reads the same after the
    # boards change (research R6 of 007).
    target_name: str
    step_index: int
    status: AgentRunStatus
    output: str
    error: str | None
    warnings: list[RunWarning]
    skills_called: list[str]
    started_at: datetime | None
    finished_at: datetime | None
    # Reasoning effort the run's snapshot recorded (epic f075e931, D13); None for runs without one
    # and for reports snapshotted before the epic.
    effort: str | None = None


class RunSummaryItem(BaseModel):
    scope: PipelineScope
    target: str
    target_name: str
    total: int
    success: int
    failed: int
    cancelled: int
    skipped: int
    duration_seconds: float


class CardRepositoryRef(BaseModel):
    """The card's repository as labelled when the report was built (D18); snapshots freeze the label."""

    id: uuid.UUID
    label: str
    repo_url: str


class CardReport(BaseModel):
    id: uuid.UUID
    title: str
    column: str
    # Display name of `column` on the card's board (feature 026); None in snapshots archived before it.
    column_name: str | None = None
    status: CardStatus
    branch_name: str | None
    commit_hash: str | None
    pr_url: str | None = None
    requirement_refs: list[str] = []
    decision_keys: list[str] = []
    archived_at: datetime | None
    latest_runs: list[RunResult]
    # None in snapshots archived before schema version 3 (D18).
    repository: CardRepositoryRef | None = None


class ReportUsage(BaseModel):
    """Tokens and US$ of a share of the epic; `no_data_runs` counts the runs without a cost."""

    cost_usd: float | None
    tokens: TokenTotals
    runs: int
    no_data_runs: int


class RepositoryReport(BaseModel):
    """One repository of the epic (D18): feature PR, preparation state, cards and usage, labelled as it was when
    the report was built so an archived report survives a new alias or an unlink."""

    repository_id: uuid.UUID
    label: str
    repo_url: str
    unlinked: bool
    feature_pr_url: str | None
    feature_pr_state: str | None
    # The preparation state of the epic in the repository (D11); None when it was not prepared there.
    prepare_status: str | None
    cards_total: int
    cards_done: int
    usage: ReportUsage


class DecisionReport(BaseModel):
    key: str
    title: str
    requirement_refs: list[str]
    cross_cutting: bool
    # Removed from the epic in a later round: kept only as history of the cards that cite it (AD-510).
    removed: bool = False


class ArchiveEventRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action: EpicArchiveAction
    reason: str | None
    actor: str
    # Null on events recorded before user accounts (feature 012): `actor` is then a legacy name.
    actor_id: uuid.UUID | None = None
    # Epic status when it happened; the phase name on events of former deliveries.
    status: str
    created_at: datetime

    @computed_field  # type: ignore[prop-decorator]
    @property
    def actor_legacy(self) -> bool:
        return self.actor_id is None


class ProjectRef(BaseModel):
    id: uuid.UUID
    name: str


class EpicReport(BaseModel):
    epic: EpicSummary
    project: ProjectRef
    prd: str
    technical_summary: str | None
    decisions: list[DecisionReport]
    archive: ArchiveEventRead | None
    archive_history: list[ArchiveEventRead]
    run_summary: list[RunSummaryItem]
    cards: list[CardReport]
    # Schema version 3 (D18); empty/None in older snapshots, which the client shows without the section.
    repositories: list[RepositoryReport] = []
    # The usage without a repository: Discover, technical refinement, card generation (planning).
    project_level_usage: ReportUsage | None = None


def _from_delivery_report(report: dict[str, Any]) -> EpicReport:
    """Version 1 snapshots were written for deliveries (before feature 029): the phases become the
    PRD (discovery) and the technical summary (the others), the archive events keep the phase name."""
    delivery = report["delivery"]
    stages = report.get("stages", [])
    prd = next((s["content"] for s in stages if s["phase"] == "discovery"), "")
    technical = [
        f"## {s['name']}\n\n{s['content'].strip()}"
        for s in stages
        if s["phase"] not in ("discovery", "task_breakdown", "execution") and s.get("content", "").strip()
    ]

    def event(e: dict[str, Any]) -> dict[str, Any]:
        return {**e, "status": e.get("phase_name") or e.get("phase", "")}

    cards = report.get("cards", [])
    return EpicReport.model_validate(
        {
            "epic": {
                **delivery,
                "status": "completed" if cards and all(c.get("archived_at") for c in cards) else "executing",
                "cards_total": len(cards),
                "cards_done": sum(1 for c in cards if c.get("archived_at")),
            },
            "project": report["project"],
            "prd": prd,
            "technical_summary": "\n\n".join(technical) or None,
            "decisions": [],
            "archive": event(report["archive"]) if report.get("archive") else None,
            "archive_history": [event(e) for e in report.get("archive_history", [])],
            "run_summary": report.get("run_summary", []),
            "cards": cards,
        }
    )


def _from_v2_report(report: dict[str, Any]) -> EpicReport:
    """Version 2 snapshots archived before RF-08 may carry `epic.status == 'ready_for_merge'`,
    which is normalized to `'executing'` without mutating the stored payload."""
    epic = report.get("epic")
    if isinstance(epic, dict) and epic.get("status") == "ready_for_merge":
        report = {**report, "epic": {**epic, "status": EpicStatus.EXECUTING.value}}
    return EpicReport.model_validate(report)


# How to read each `schema_version` of `epics.report_snapshot`; stored JSON is never rewritten, so a
# new format adds an entry (with an adapter) instead of migrating (research R6 of 007).
SNAPSHOT_SCHEMAS: dict[int, Callable[[dict[str, Any]], EpicReport]] = {
    1: _from_delivery_report,
    2: _from_v2_report,
    # Version 3 adds the card's repository and the `repositories` section (D18).
    3: EpicReport.model_validate,
}
