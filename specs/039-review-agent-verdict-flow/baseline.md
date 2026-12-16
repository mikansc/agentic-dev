# Baseline (T001, T002)

Pre-existing state recorded before implementing feature 039.

## Suites (green before the change)

- `cd runner && uv run pytest` → 599 passed; `uv run mypy agentic_runner` → Success (30 files).
- `cd backend && AGENTIC_MOCK_GITHUB=false uv run pytest` → 1872 passed; `uv run mypy app` → Success (137 files).
- Note: the local `backend/.env` enables `AGENTIC_MOCK_GITHUB` with a non-localhost `AGENTIC_PUBLIC_URL`,
  which fails `Settings` validation at import. Tests here are run with `AGENTIC_MOCK_GITHUB=false`.

## Runner version

- `runner/pyproject.toml` → `0.6.0` (confirmed for the `minor` bump in T019: → `0.7.0`).
- `.agents/rules/runner-semver.md`: protocol change with additive capability → `minor`; `PROTOCOL_VERSION`
  is independent of the package version and is bumped to 14 in this delivery.
