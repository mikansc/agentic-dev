<!--
Sync Impact Report
- Version change: 2.0.0 → 2.1.0 (MINOR: Governance rule requiring use case and user story updates in the same PR)
- Modified principles: none
- Modified sections:
  - Governance — added the rule that every delivery (epic, card or PR) changing user-visible behavior,
    API/MCP/WebSocket contracts, permissions or navigation MUST create or update, in the same PR, the use
    cases in docs/use-cases/ and the user stories in docs/user-stories/, including their READMEs, indexes
    and affected counts (such as the total number of MCP tools); the documentation card is part of the
    epic's definition of done.
- Added sections: none
- Removed sections: none
- Source: epic 449a84ee (GitHub repository creation from templates)
- Templates: tasks-template.md (documentation verification item in the polish phase), checklist-template.md (documentation category) and plan-template.md (explicit documentation gate) updated with the use case/user story rule
- Deferred TODOs: none
-->
# Agentic-Dev Platform Constitution

## Core Principles

### I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)
- The web application and central orchestrator run in the cloud.
- Code execution, compilation, test execution, and local git operations run exclusively on the developer's machine via the **Local Runner Daemon**.
- **Reverse Connection Architecture:** The Local Runner connects outbound to the Cloud via WebSockets (WSS) using a secure project token. The cloud NEVER initiates inbound connections to the developer's machine; no open ports, public IP mapping, or tunnel services (ngrok) are permitted.

### II. Event-Driven Reactive Kanban
- Each project has one or more Kanban boards; exactly one is the default. Each board has its own
  ordered columns, which act as reactive triggers.
- Every board has two fixed columns: the initial column (`Backlog` by default) and the final column
  (`Production` by default). They MAY be renamed but MUST NOT be removed or moved. Other columns MAY be
  added, renamed, reordered and removed; a column with active cards cannot be removed.
- Transitioning a card into a column dispatches that board column's assigned AI agents and skills to
  the active Local Runner.
- Every column supports an `auto_advance` boolean toggle:
  - If `auto_advance = True`, successful completion of an agent's run advances the card to the next
    column (by position, on the same board).
  - If `auto_advance = False`, the card remains in the column awaiting explicit human approval.
- Cards reaching the final column are automatically archived from the active Kanban view, but remain
  queryable and linked to their parent `Epic` when they have one.
- Cards MAY be created directly on any board without an Epic (standalone cards). Cards linked to an
  Epic MAY live on any board of the project.
- Epic cards whose Epic has a feature branch start their work from that branch and, on reaching the
  final column, merge into it instead of the repository's main branch.

### III. Epic Lifecycle & Spec-Driven Workflow
- Every Epic MUST follow this lifecycle, in order:
  1. **Product** — an approved PRD, produced by the Discover conversation (or written when the Epic is
     created directly), with requirements identified as `RF-NN`, `RNF-NN` and `US-NN`.
  2. **Technical** — a technical refinement conversation produces a summary and versioned technical
     decisions. Every decision MUST reference the requirements it serves or be marked cross-cutting.
     The developer approves each decision or sends it back for review; a review round rewrites only
     the decisions in its scope, and changes outside the scope MUST be flagged.
  3. **Approval** — the Epic is approved only with every decision approved and no round open. Approval
     creates (or updates) the Epic's feature branch with one ADR per decision and a draft feature PR,
     then generates the Epic's cards on the Backlog of the chosen board, each referencing the
     requirements and decisions it implements.
  4. **Execution** — the cards run on the Kanban (Principle II) and merge into the feature branch.
  5. **Conclusion** — when the last active card is archived, the feature PR to main is marked ready;
     its merge concludes the Epic.
- The PRD MAY be edited only while the Epic is planning. Re-approving an Epic after new review rounds
  updates its ADRs and MAY generate cards for the changed decisions only.
- Cards MAY also be created directly on any board (Principle II), optionally linked to an active Epic.
- Agent pipelines for the Discover and technical conversations and for card generation must be
  configurable per project. Archived Epics MUST keep the report of what they went through.

### IV. Strict Technology Stack Constraints
- **Frontend UI:** React 19 + TypeScript + **Styled Components**.
  - **PROHIBITED:** Tailwind CSS is strictly forbidden. All styling must use CSS-in-JS via Styled Components with modular themes.
  - **Kanban Drag-and-Drop:** `@dnd-kit` or `@hello-pangea/dnd`.
- **Backend API:** Python 3.12+, FastAPI, AsyncIO, WebSockets.
  - **Database & ORM:** PostgreSQL, SQLAlchemy 2.0 (fully async), Alembic for migrations.
  - **Validation:** Pydantic v2 with strict schemas.
- **Local Runner:** Python CLI (`Typer` + `websockets` + `subprocess` + `rich`).

### V. Test-First & Real-Time Observability
- All WebSocket protocols, message contracts, and REST endpoints must have automated pytest test suites.
- Agent stdout/stderr and thought streams must be streamed in real time over WebSockets to the connected frontend client.
- Strict typing enforced across both frontend (TypeScript strict mode) and backend (mypy / pyright).

## Governance

- This Constitution supersedes informal requirements. Any structural change to the Runner protocol, database schema, or technology stack must be documented in a formal Architecture Decision Record (ADR).
- Every delivery (Epic, card or PR) that changes user-visible behavior, API/MCP/WebSocket contracts, permissions or navigation MUST create or update, in the same PR, the use cases in `docs/use-cases/` and the user stories in `docs/user-stories/`, including their READMEs/indexes and any affected counts (for example, the total number of MCP tools). The documentation card is part of the Epic's definition of done.
- All AI coding agents assisting with this repository must adhere to the principles stated above.

**Version**: 2.1.0 | **Ratified**: 2026-10-23 | **Last Amended**: 2026-12-16
