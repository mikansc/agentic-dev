# Validation evidence

## Provisioning of the review flow (US3, T032/T033) - done 2026-12-16

- Project `Agentic Dev` (`e9b8f2d1-af6a-46bd-931a-66090719d4fc`), board `AD` (`ffd98011-0b06-44dc-a819-071ae21b2913`).
- Created three global agents (`is_global=true`, `can_write=true`, model `ef315a1b-24ff-48ab-a558-4017d31fcfc8`):
  - `[downstream][OR] Review - Mapeador` = `f3f4bf8b-d366-4c9c-9b92-00bf62d48433`
  - `[downstream][OR] Review - Corretor` = `66484a73-dd27-4336-aa74-6df8e8fa7464`
  - `[downstream][OR] Review - Juiz` = `e48913fc-c992-4f6c-95b9-03e444eeec8a`
- `set_pipeline` on board `AD`, column `review`: `PR writer` (`3708ed68-867b-435e-b55a-a9cf093672b4`, kept)
  → Mapeador → Corretor → Juiz (`chain_previous=true` for the last three). Verified with `get_pipeline`.
- Column flags untouched: `auto_advance=true`, `handoff_produces=false`, `handoff_consumes=true`.
- The old `[downstream][OR] Review` agent was removed from this column only (kept in the catalog).
- Rollback (quickstart section 6.1): set the column back to `PR writer` + `[downstream][OR] Review`
  (`1aa3225b-dadd-4090-8653-c6e65537adfa`). The three new agents can stay unused.

## Live end-to-end scenarios - pending operator execution

These need a running runner at protocol v14 plus a disposable PR and a second-stack project; they
mutate real PRs/branches, so they are left for the operator with the exact steps in `quickstart.md`.

- **T034 (US3), quickstart section 5**: move a card with a known-bug PR into `review`; expect findings
  commented, `fix(review): …` commits pushed, resolved comments answered, one `<!-- review-pass -->`
  summary; a forced rejection leaves the card `failed` with the Juiz's reason.
- **T035 (US3), quickstart section 5 step 6**: `retry_card` after a rejection; the Mapeador must not
  repost existing or resolved findings (SC-004).
- **T037 (US4)**: run a pass on a project of a different stack (e.g. `To Do Backend`) from a temporary
  pipeline; record the commands the agents discovered, the "não configurado" handling and the
  pre-existing-failure handling; restore the pipeline afterwards.
- **T038 (US4)**: confirm the "never disable, skip or remove a test" rule with a failing-test scenario.

## Automated checks - green

- `cd runner && uv run pytest` → 626 passed; `uv run mypy agentic_runner` → clean.
- `cd backend && uv run pytest` → 1883 passed; `uv run mypy app` → clean.
- `cd mcp-server && uv run pytest` → 269 passed; `uv run mypy agentic_mcp tests` → clean.
