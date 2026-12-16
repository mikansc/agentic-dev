# Feature Specification: Review Agent Flow with Agent Verdict Signal

**Feature Branch**: `039-review-agent-verdict-flow`

**Created**: 2026-12-16

**Status**: Draft

**Input**: User description: "Create a technology-agnostic review agent flow in the Review column that maps all problems in a pull request, fixes the ones found, and judges whether the PR can move on to approval; if it cannot, the card must stop and the process can be run again until every finding is resolved. To let the judging agent actually stop the flow, any agent in any column must be able to emit a structured success/error signal that interrupts the agentic flow, with per-agent success/error tracking."

## Clarifications

### Session 2026-12-16

- Q: Where does the repeat-until-approved loop live? → A: Single pass per column run (Mapper → Fixer → Judge, chained). Re-running the column starts a new pass that continues from the findings still open on the PR. Automatic multi-pass looping is out of scope.
- Q: How does a rejecting Judge stop the card from advancing? → A: Through a new, generic agent verdict signal usable by any agent in any column (this feature changes the application).
- Q: What can the signal express? → A: Two outcomes, success and error (with a reason). No signal means success, so existing agents behave exactly as today.
- Q: Which review agents may signal error? → A: All three (Mapper, Fixer, Judge).
- Q: How far does per-agent outcome tracking go? → A: Each agent run records its outcome and reason; both are readable through the API and the MCP server. No new UI.
- Q: Approval criterion? → A: Zero open critical, high or medium findings and a green validation (or only failures proven pre-existing).
- Q: Where is it applied? → A: Global agents, applied first to the review column of the default board only.
- Q: Models? → A: All three agents use the OpenRouter DeepSeek model.
- Q: Older runners? → A: Refused at connection (minimum protocol raised to the new version), reusing the existing outdated-runner refusal. Chosen over a warning because a silently ignored error verdict would let a rejected PR advance to staging and be merged.
- Q: Documentation? → A: Part of this feature: the project documentation (README files, use cases, user stories, protocol history and a new ADR) MUST be updated to describe the verdict signal, the new run fields and the review agent flow.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Any agent can stop the flow with an error verdict (Priority: P1)

As an operator, I want an agent in any column to be able to declare, in its final answer, that its work ended in error, so the card stops where it is instead of advancing automatically, and I can see which agent stopped it and why.

**Why this priority**: Today a card advances whenever the agent process finishes without technical failure, regardless of what the agent concluded. Without this capability a rejecting reviewer cannot hold back a card, and the whole review flow would be advisory only. It is the foundation for everything else.

**Independent Test**: Run a card through a column with an agent whose answer ends with an error verdict and a reason. Confirm the chain stops, the remaining agents are skipped, the card is marked failed with the reason shown, and it does not advance even with auto-advance on. Then run an agent with no verdict and confirm nothing changed.

**Acceptance Scenarios**:

1. **Given** a column with a chain of agents and auto-advance on, **When** an agent ends its answer with an error verdict and a reason, **Then** the remaining agents of the chain are not executed (recorded as skipped), the card is marked failed with that reason as its error, stays in the same column, and does not advance.
2. **Given** an agent that ends its answer with a success verdict or with no verdict at all, **When** the chain finishes, **Then** the run behaves exactly as it does today.
3. **Given** a card stopped by an error verdict, **When** the operator retries it, **Then** the column's chain is run again from the beginning like any other failed run.
4. **Given** an agent whose answer contains a malformed verdict, **When** the answer is processed, **Then** the run is not treated as an error verdict and the malformed signal is surfaced as a warning on the run.
5. **Given** an agent in the last column of a chain that produces a handoff and also ends with an error verdict, **When** the answer is processed, **Then** the error verdict takes precedence and the card is stopped with the verdict reason.

---

### User Story 2 - See each agent's outcome and reason (Priority: P2)

As an operator or an external tool, I want every agent run to record whether it ended in success or error and why, and to read that through the API and the MCP server, so I can tell which agent in a chain stopped the flow without reading logs.

**Why this priority**: The verdict is only useful if it is observable. It enables supervision, automation on top of the board, and troubleshooting, but the stop behavior (Story 1) delivers value on its own.

**Independent Test**: Run a chain where the second agent emits an error verdict. List the card's runs through the API and the MCP server and confirm each run shows its outcome and, for the failing one, the reason; runs after it show as skipped.

**Acceptance Scenarios**:

1. **Given** a finished chain, **When** the operator lists the card's runs through the API or the MCP server, **Then** each run exposes its outcome (success or error) and, when present, the reason.
2. **Given** an agent that ended without a verdict, **When** its run is listed, **Then** its outcome is success.
3. **Given** runs created before this feature existed, **When** they are listed, **Then** they are shown without errors and without an invented outcome (outcome shown as empty/null, never invented).

---

### User Story 3 - Review column maps, fixes and judges the PR (Priority: P1)

As an operator, I want the Review column of the default board to run three chained review agents on the card's pull request: one that maps every problem, one that fixes them, and one that judges whether the PR can move on to approval, so that a PR only leaves review when its findings are resolved.

**Why this priority**: This is the user-facing goal of the whole feature. The existing single reviewer only registers findings and cannot fix or block anything.

**Independent Test**: Place a card whose PR has known defects (a bug, a missing test, a style issue) into the Review column and let the chain run. Confirm that each finding is commented on the PR with severity, the fixes are pushed as separate commits, a summary verdict comment is posted, and the card either advances (all resolved) or stops with an error reason (anything blocking left).

**Acceptance Scenarios**:

1. **Given** a card with an open PR enters the Review column, **When** the chain runs, **Then** the Mapper reads the full diff and the repository's own rules, and posts on the PR only the findings not already posted, each with severity, location, category, description and suggestion.
2. **Given** open findings of critical, high or medium severity, **When** the Fixer runs, **Then** it corrects them, validates the result using the quality checks it finds in the repository, pushes each correction as its own commit with a standard message, and marks or replies to the resolved findings on the PR.
3. **Given** a low-severity finding, **When** the Fixer runs, **Then** it corrects it only if the fix is trivial and risk-free; otherwise it leaves it recorded as non-blocking.
4. **Given** no critical, high or medium finding remains open and validation is green (or only failures proven to pre-exist), **When** the Judge runs, **Then** it posts a single summary comment with the approval verdict and ends with a success verdict, allowing the card to advance if auto-advance is on.
5. **Given** any critical, high or medium finding still open, or validation red for reasons caused by the PR, **When** the Judge runs, **Then** it posts a single summary comment listing what blocks approval and ends with an error verdict whose reason summarizes the blockers; the card stays in Review, failed.
6. **Given** a card stopped by the Judge, **When** the operator re-runs the column, **Then** the new pass starts from the findings still open on the PR instead of repeating the ones already posted or resolved.
7. **Given** the Mapper or the Fixer cannot do its work (no PR found, validation impossible to run), **When** it finishes, **Then** it ends with an error verdict and a reason, and the Judge does not run.

---

### User Story 4 - Technology-agnostic review (Priority: P2)

As an operator working on repositories with different stacks, I want the review agents to discover how each repository validates itself instead of assuming a language or tool, so the same flow works on any project.

**Why this priority**: The flow must be reusable across projects, but it still delivers value on a single project first.

**Independent Test**: Run the flow on two repositories with different stacks and conventions; confirm that in each the agents read that repository's own rules and run its own checks, with no stack-specific commands in the agent definitions.

**Acceptance Scenarios**:

1. **Given** any repository, **When** the review agents start, **Then** they read the repository's guidance files (agent/contributor docs, README, manifests, CI configuration) to find its lint, type-check, build and test commands.
2. **Given** a quality check that does not exist in the repository, **When** validation runs, **Then** it is recorded as not configured instead of failing the review.
3. **Given** a validation failure that already existed before the PR's changes, **When** the Judge evaluates, **Then** it is recorded as pre-existing and does not block approval.
4. **Given** a failing test, **When** the Fixer works, **Then** it never disables, skips or removes the test to make validation pass.

---

### Edge Cases

- A PR with zero findings: the Mapper posts a single "no findings" comment, the Fixer has nothing to change, and the Judge approves.
- A Fixer correction that breaks validation: it must be corrected or reverted by the Fixer before finishing; if it cannot, the Fixer ends with an error verdict and the Judge does not run.
- An agent emits more than one verdict in its answer: the last valid one counts.
- An agent emits an error verdict without a reason: the run still stops, with a generic reason indicating that no reason was given.
- An agent's answer is truncated or the agent crashes before the verdict: handled as an ordinary technical failure, as today.
- Re-running the column after the PR was force-updated or its findings were resolved manually: the Mapper takes the current PR state as truth and does not re-post resolved findings.
- A card with auto-advance off in the Review column: an error verdict still marks the card failed; a success verdict leaves it waiting, as today.
- A runner that predates the verdict signal tries to connect: it is refused with the standard update guidance (FR-027) instead of running agents whose verdict would be ignored.
- The repository has no PR for the card's branch: the Mapper ends with an error verdict stating that no PR was found.

## Requirements *(mandatory)*

### Functional Requirements

**Agent verdict signal (application change)**

- **FR-001**: Any agent, in any column of any board, MUST be able to declare the outcome of its run (success or error, with an optional reason) in a structured form at the end of its answer.
- **FR-002**: An error verdict MUST stop the agent chain of the column: the remaining agents are not executed and are recorded as skipped.
- **FR-003**: An error verdict MUST mark the card as failed, keep it in the same column, show the verdict reason as the card's error, and prevent automatic advancement regardless of the column's auto-advance setting.
- **FR-004**: A run with a success verdict, or with no verdict, MUST behave exactly as before this feature; no existing agent or column may change behavior without being updated.
- **FR-005**: A malformed or unrecognized verdict MUST NOT stop the flow and MUST be surfaced as a warning on the run.
- **FR-006**: When multiple verdicts appear in one answer, the last valid verdict MUST be the one applied.
- **FR-007**: When a column requires a handoff and the last agent ends with an error verdict, the error verdict MUST take precedence and the missing handoff MUST NOT cause a different failure.
- **FR-008**: A card stopped by an error verdict MUST be retriable and restartable through the same actions available for any failed run.
- **FR-009**: Each agent run MUST record its outcome (success or error) and the reason, if any.
- **FR-010**: The recorded outcome and reason MUST be exposed through the public API and through the MCP server's run listing.
- **FR-011**: Existing run records MUST remain readable without migration errors.
- **FR-012**: The verdict mechanism MUST work for every supported agent execution method, not only one.
- **FR-026**: The reason attached to an error verdict MUST be limited to 500 characters and MUST have secrets redacted before it is stored, shown or logged.
- **FR-027**: The platform MUST NOT run agent chains on a runner that cannot interpret the verdict. A runner older than the first version that supports it MUST be refused at connection with the existing "runner outdated, update it" guidance, so an error verdict can never be silently ignored and let a rejected PR advance.

**Review agents and column configuration**

- **FR-013**: The platform MUST provide three global review agents: Mapper, Fixer and Judge, all using the OpenRouter DeepSeek model and all allowed to write (required to comment on the PR and push fixes).
- **FR-014**: The Review column of the default board (prefix `AD`) of the Agentic Dev project MUST be configured with the existing PR writer first, then Mapper, Fixer and Judge, each receiving the previous agent's answer, replacing the current single reviewer. The column's auto-advance setting is left unchanged.
- **FR-015**: Nothing in the agents' definitions may depend on a specific language, framework or tool; they MUST discover validation commands from the repository itself.
- **FR-016**: The Mapper MUST read the full PR diff and the repository's own rules, and post on the PR each new finding with severity (critical, high, medium or low), location, category, description and suggestion; it MUST NOT re-post findings already on the PR.
- **FR-017**: The Fixer MUST correct open critical, high and medium findings, correct low findings only when trivial and risk-free, validate after correcting, and push each correction as its own commit with a standard message, without rewriting history or force-pushing.
- **FR-018**: The Fixer MUST mark or reply to resolved findings on the PR, and MUST NOT disable, skip or remove tests to make validation pass.
- **FR-019**: The Judge MUST approve only when no critical, high or medium finding is open and validation is green or failing only for proven pre-existing reasons; otherwise it MUST reject.
- **FR-020**: The Judge MUST post exactly one summary comment on the PR per pass stating the verdict and, when rejecting, the blocking items, and MUST emit success on approval and error with a reason on rejection.
- **FR-021**: Each of the three review agents MUST emit an error verdict with a reason when it cannot complete its work (for example, no PR found, or validation impossible to run); when the Mapper or the Fixer does so, the later agents do not run. The Judge also emits an error verdict whenever it rejects the PR (FR-019).
- **FR-022**: Re-running the Review column MUST start a new pass that takes the findings still open on the PR as its starting point.
- **FR-023**: The agents MUST NOT merge, approve formally or close the PR, and MUST NOT ask the operator questions during execution.

**Documentation**

- **FR-024**: The project documentation MUST be updated in the same delivery: the verdict signal and its precedence rules, the new per-run outcome and reason (API and MCP), the runner protocol history, the Review column agent flow (Mapper, Fixer, Judge, approval criterion and how to re-run a pass), and an ADR recording the protocol and schema change.
- **FR-025**: The documentation MUST include the exact verdict format an agent author needs, with one success example and one error example, and state that the absence of a verdict means success.

### Key Entities

- **Agent verdict**: The outcome an agent declares at the end of its answer: success or error, with an optional reason. Absent means success.
- **Agent run**: One execution of one agent within a card's chain. Gains a recorded outcome and reason in addition to its existing status.
- **Review finding**: A problem found on the PR, with severity, location, category, description, suggestion, and a state of open or resolved. Lives as a comment on the PR, not as a platform record.
- **Review pass**: One execution of Mapper, Fixer and Judge for a card in the Review column. A new pass is started by re-running the column.
- **Review agents**: Mapper, Fixer and Judge, the three global agents that make up the review pass. In the platform catalog and in the agent prompts (Portuguese) they are named Mapeador, Corretor and Juiz; the English and Portuguese names refer to the same three agents.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: In 100% of runs where an agent ends with an error verdict, the card does not advance to another column and the stopping agent and its reason are visible to the operator without opening logs.
- **SC-002**: All agents and columns that existed before this feature produce identical outcomes after it (no regression in advancement, failure or handoff behavior).
- **SC-003**: For a PR with known critical, high or medium defects, a single pass resolves or correctly reports all of them, and the card never advances while any of them is open.
- **SC-004**: After a rejected pass, an operator can re-run the column and the new pass does not duplicate findings already posted or resolved on the PR.
- **SC-005**: The same review agents, unmodified, complete a pass on repositories with at least two different technology stacks, running each repository's own checks.
- **SC-006**: An operator can tell which agent of a chain stopped the flow, and why, in under 30 seconds from the card or from a single run listing.
- **SC-007**: No review pass leaves the PR with force-pushed or rewritten history, disabled tests, or an unrequested merge.
- **SC-008**: A person who has never seen the feature can write an agent that stops the flow, and configure the review flow on another board, using only the updated documentation.

## Assumptions

- The OpenRouter DeepSeek model already exists in the instance catalog and is usable by the global review agents.
- The existing PR writer agent stays as the first step of the Review column because it consumes the handoff produced by the previous column.
- Each review step receives the previous step's answer, which is how the Fixer and Judge know what the Mapper found; the PR itself remains the source of truth across passes.
- The Review column of the default board stays with its current auto-advance setting; blocking depends on the error verdict, not on turning auto-advance off.
- Agents that do not emit a verdict (all existing ones) remain valid and unchanged.
- Rolling this out to the Speckit and OpenRouter boards, automatic multi-pass looping, a visual display of outcome per agent in the interface, and a warning level between success and error are out of scope for this feature.
- Findings are tracked as comments on the PR; no new platform record for findings is introduced.
- Because of FR-027, every runner must be updated to the new version before this feature is used; refusing older runners is intentional and uses the existing connection-refusal mechanism.
- Existing safeguards (read-only agents cannot comment or push; write agents have shell access) remain as they are; the review agents are write-capable by design.
