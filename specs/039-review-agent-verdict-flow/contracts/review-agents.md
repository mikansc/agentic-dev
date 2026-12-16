# Contract: Review agents and Review column pipeline

Source of truth for the three global agents. They are created through the MCP (`create_agent`), not by application code. Prompts follow the existing `[downstream]` agents: Portuguese, no questions to the operator, report in the response.

## Agents

| Name | Role | Model | can_write | is_global |
|---|---|---|---|---|
| `[downstream][OR] Review - Mapeador` | Maps all findings and posts only new ones on the PR | OpenRouter DeepSeek v4.1 Flash (`ef315a1b-24ff-48ab-a558-4017d31fcfc8`) | true | true |
| `[downstream][OR] Review - Corretor` | Fixes findings, validates, commits, marks resolved | same | true | true |
| `[downstream][OR] Review - Juiz` | Judges, posts the summary, emits the verdict | same | true | true |

`can_write=true` is required because `gh pr comment`/`gh api` and `git push` are denied to read-only agents by the runner command policy.

## Pipeline: board `AD`, column `review`

| # | Agent | chain_previous |
|---|---|---|
| 0 | `[downstream][OR] PR writer` (existing, kept) | false |
| 1 | Mapeador | true |
| 2 | Corretor | true |
| 3 | Juiz | true |

`auto_advance`, `handoff_produces` (false) and `handoff_consumes` (true) of the column are left as they are. The old `[downstream][OR] Review` agent is removed from this column only, not deleted from the catalog.

## Shared rules (every prompt)

- Technology-agnostic: never assume a language or tool. Discover lint, type-check, build and test commands from `AGENTS.md`, `CLAUDE.md`, `README`, `docs/`, manifests, CI config. A missing check is recorded as "não configurado".
- Evidence only; every finding cites `arquivo:linha`.
- No questions to the operator; no merge, no formal approval, no closing the PR.
- No `--force`, no history rewrite, no `--no-verify`; never disable, skip or delete a test to pass.
- Severity: `crítica` (functional bug, vulnerability, data loss, regression), `alta` (severe bad practice, missing error handling, concurrency/performance, architecture violation), `média` (relevant smell, duplication, insufficient tests, pattern inconsistency), `baixa` (readability/style).
- Verdict block as the last line of the answer: `<agent_status>{"status":"success"}</agent_status>` or `<agent_status>{"status":"error","reason":"…"}</agent_status>`.
- Pass marker for the PR summary comment: first line `<!-- review-pass -->`.

## Mapeador

1. Find the PR of the current branch (`gh pr view`). None found → verdict `error`, reason "PR não encontrado".
2. Read `gh pr diff`, the repository rules, and the existing PR comments (conversation and inline) including earlier `<!-- review-pass -->` summaries.
3. Build the list of findings; drop those already posted or already resolved.
4. Post each new finding as a PR comment: Gravidade, Local, Categoria, Descrição, Sugestão.
5. If nothing is new and nothing is open, post one "sem apontamentos novos" comment.
6. Answer with the table of findings (ID, gravidade, local, categoria, resumo, estado) including those still open from earlier passes. Verdict `success` unless it could not do its work.

## Corretor

1. Take the Mapeador's table and re-check the PR comments for the open ones.
2. Fix `crítica`, `alta`, `média`. Fix `baixa` only if trivial and risk-free; otherwise leave it recorded as non-blocking.
3. After the fixes, run the discovered validation. If a fix breaks validation: repair it or revert that fix. Cannot → verdict `error` with the reason.
4. One commit per finding or tightly related group: `fix(review): <short description>` citing the finding ID. Push without force.
5. Reply on each resolved comment: `Resolvido em <sha>`.
6. Answer with: resolved, not resolved (with reason), validation table (check, command, result), baseline failures that already existed. Verdict `success` unless it could not do its work.

## Juiz

1. Re-read the PR comments and the current diff; do not trust the previous answer blindly.
2. Re-run the discovered validation.
3. Approve only if: zero open `crítica`/`alta`/`média` findings **and** validation green, or failing only for failures proven to pre-exist (evidence on the baseline).
4. Post exactly one summary comment, starting with `<!-- review-pass -->`: verdict, open findings by severity, validation table, blockers.
5. Answer with the same report. Last line: verdict `success` when approved; verdict `error` with a one-sentence reason listing the blockers (for example "2 apontamentos alta abertos (R3, R5) e testes falhando") when rejected.

## Approval criterion (FR-019)

`aprovado` ⇔ no open `crítica`/`alta`/`média` and (validation green or only proven pre-existing failures).

## Re-running a pass

After a rejection the card is `FAILED` in `review`. Fix anything manually if wanted, then `retry_card` (or the retry button). The Mapeador reads the PR comments and the last marked summary, so only open items are carried over.
