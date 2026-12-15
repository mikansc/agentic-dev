# ADR: Transmissão de `github_issue_number` em `JobDispatch` (protocolo v13)

## Contexto
Atualmente, `orchestrator._dispatch_card_job` envia `title` e `description` no `JobDispatch`, e `Executor._card_actions` repassa `job.get("description", "")` diretamente como corpo do PR em `github.ensure_pull_request` e `github.merge_pull_request`, enquanto `build_card_prompt` usa o mesmo `job["description"]` no prompt dos agentes. O requisito `RF-08` exige que o PR contenha `Closes #XXX` sem modificar `card.description`.

## Decisão
1. Adicionar `github_issue_number: int | None = None` em `JobDispatch` (`backend/app/schemas/ws_messages.py`) e preenchê-lo com `card.github_issue_number` em `orchestrator._dispatch_card_job`.
2. Elevar `RUNNER_PROTOCOL_VERSION` (backend) e `PROTOCOL_VERSION` (runner) para `13`, mantendo `MIN_RUNNER_PROTOCOL_VERSION = 9` por ser mudança estritamente aditiva.
3. No runner (`runner/agentic_runner/executor.py`), implementar `build_pr_body(description: str, github_issue_number: int | None) -> str`:
   - sem issue → retorna `description` intacta;
   - com issue `N` → verifica via regex case-insensitive `^\s*closes\s+#N\b` (multiline) se já existe diretiva equivalente; se não houver, retorna `f"{description.rstrip()}\n\nCloses #{N}"` quando `description.strip()` não for vazia, ou `f"Closes #{N}"` caso contrário.
4. Usar `build_pr_body(job.get("description", ""), job.get("github_issue_number"))` apenas em `_card_actions`, mantendo `build_card_prompt` usando `job.get("description")`.

## Consequências
- **Positivas**: `card.description` e prompts de agentes permanecem limpos; compatibilidade retroativa com runners v9–v12 preservada; evita `Closes #N` duplicado se o usuário também tiver escrito manualmente na descrição.
- **Negativas**: runners v9–v12 ignoram `github_issue_number` até serem atualizados para `>= 0.6.0`.

## Alternativas
- **Enviar `pr_body` pré-formatado no `JobDispatch`**: descartado por esconder o dado estruturado do runner e espalhar a regra de formatação de PR do card no orquestrador.
- **Alterar `JobDispatch.description` no despacho**: descartado porque `build_card_prompt` injeta `job["description"]` no prompt dos agentes.