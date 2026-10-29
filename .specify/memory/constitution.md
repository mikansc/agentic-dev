<!--
Sync Impact Report
- Version change: 1.2.0 → 1.3.0 (MINOR: Principle III materially changed)
- Modified principles: III. Delivery Phasing & Spec-Driven Workflow — refinement phases MAY be
  reordered; while the project has active Deliveries only structural changes (add, remove, reorder)
  are forbidden, renaming phases and editing their descriptions remain allowed.
- Added sections: none
- Removed sections: none
- Source: specs/023-phase-cards-autosave (research R1/R10, ADR-0014)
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
- Projects MAY add, remove, rename and reorder refinement phases. The lifecycle MUST always end with
  **Task Breakdown** followed by **Execution**: these two phases MAY be renamed but MUST NOT be removed
  or reordered, because Task Breakdown generates the Kanban cards and Execution is the Kanban itself.
- While the project has active (non-archived) Deliveries, phases MUST NOT be added, removed or
  reordered; renaming phases and editing their descriptions remain allowed, because deliveries
  reference phases by their immutable key. Archived Deliveries MUST keep the report of the lifecycle
  they actually went through.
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

**Version**: 1.3.0 | **Ratified**: 2026-10-23 | **Last Amended**: 2026-10-29
