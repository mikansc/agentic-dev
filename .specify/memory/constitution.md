<!--
Sync Impact Report
- Version change: 1.1.0 → 1.2.0 (MINOR: Principles II and III materially expanded)
- Modified principles: II. Event-Driven Reactive Kanban — cards MAY exist without a Delivery
  (standalone cards) and follow the same column pipelines; archived cards stay linked to their
  Delivery only when they have one. III. Delivery Phasing & Spec-Driven Workflow — Task Breakdown
  still generates cards but is no longer their only origin.
- Added sections: none
- Removed sections: none
- Source: specs/014-standalone-cards (research R13, ADR-0010)
- Templates: none require changes (they read the constitution at runtime)
- Deferred TODOs: none
-->
# Agentic-Dev Platform Constitution

## Core Principles

### I. Cloud Control Plane & Local Runner Security (NON-NEGOTIABLE)
- The web application and central orchestrator run in the cloud.
- Code execution, compilation, test execution, and local git operations run exclusively on the developer's machine via the **Local Runner Daemon**.
- **Reverse Connection Architecture:** The Local Runner connects outbound to the Cloud via WebSockets (WSS) using a secure project token. The cloud NEVER initiates inbound connections to the developer's machine; no open ports, public IP mapping, or tunnel services (ngrok) are permitted.

### II. Event-Driven Reactive Kanban
- The Kanban columns (`Backlog`, `To Do`, `Doing`, `Review`, `Staging`, `Production`) act as reactive triggers.
- Transitioning a card into a column dispatches the column's assigned AI agents and skills to the active Local Runner.
- Every column and project supports an `auto_advance` boolean toggle:
  - If `auto_advance = True`, successful completion of an agent's run advances the card to the next column.
  - If `auto_advance = False`, the card remains in the column awaiting explicit human approval.
- Cards deployed to `Production` are automatically archived from the active Kanban view, but remain queryable and linked to their parent `Delivery` when they have one.
- Cards MAY be created directly on the board without a Delivery (standalone cards); they follow the same column pipelines.

### III. Delivery Phasing & Spec-Driven Workflow
- Every Delivery MUST follow the structured refinement lifecycle configured for its project, approving
  each phase before advancing. The phases are configured per project; the default sequence is:
  1. **Discovery** (requirements, scope, acceptance criteria)
  2. **Technical Studies** (codebase inspection, feasibility spikes)
  3. **Technical Decisions** (formal ADRs approved by the developer)
  4. **Task Breakdown** (atomic task decomposition generating cards)
  5. **Execution** (Kanban board)
- Projects MAY add, remove and rename refinement phases. The lifecycle MUST always end with
  **Task Breakdown** followed by **Execution**: these two phases MAY be renamed but MUST NOT be removed
  or reordered, because Task Breakdown generates the Kanban cards and Execution is the Kanban itself.
- The phase configuration MUST NOT change while the project has active (non-archived) Deliveries, and
  archived Deliveries MUST keep the report of the lifecycle they actually went through.
- Task Breakdown is how a Delivery generates its cards, but not the only origin of cards: cards MAY
  also be created directly on the board (Principle II), optionally linked to an active Delivery.
- Agent pipelines and skills assigned to each phase must be fully configurable and orderable per project.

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
- All AI coding agents assisting with this repository must adhere to the principles stated above.

**Version**: 1.2.0 | **Ratified**: 2026-10-23 | **Last Amended**: 2026-10-27
