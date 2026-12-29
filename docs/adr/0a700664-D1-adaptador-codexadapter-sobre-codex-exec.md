# ADR: Integração do Codex via `codex exec --json`

## Contexto
A plataforma executa agentes por ferramentas de linha de comando (Claude e Antigravity) por meio de adaptadores no Runner (spec 035). O PRD pede o Codex em todos os fluxos, com log ao vivo, retomada de sessão, registro de tokens e somente leitura. O Codex oferece três interfaces: a TUI interativa, o modo não interativo `codex exec` (com saída JSONL via `--json`) e um servidor MCP/app-server por JSON-RPC.

## Decisão
O Runner integra o Codex pelo `codex exec --json`, com o prompt por stdin, `approval_policy=never` e a retomada por `codex exec resume <thread_id>`. Um `CodexAdapter`/`CodexOutputParser` em `harnesses/codex.py` traduz os eventos `thread.started`, `item.*`, `turn.completed` e `turn.failed` para o contrato comum de adaptadores (texto e ferramentas ao vivo, resposta final, uso, sessão e erro).

## Consequências
- O Codex entra no mesmo pipeline de execução, fallback, `workspace_guard` e consumo das outras ferramentas, sem mudanças nesses módulos.
- A plataforma passa a depender do formato JSONL do Codex. O parser ignora eventos desconhecidos, e as fixtures reais ficam versionadas em `runner/tests/fixtures/codex/`.
- O Codex não emite custo, então o custo é sempre estimado pelo catálogo.
- O prompt dividido e o `--agent-command` continuam exclusivos do Claude.

## Alternativas
- **TUI com pseudo-terminal:** sem eventos estruturados e frágil. Rejeitada.
- **App-server/MCP do Codex:** protocolo mais rico, mas exige um cliente JSON-RPC novo e outro ciclo de vida de processo, sem ganho funcional hoje. Rejeitada por ora e reavaliável se o `exec` deixar de atender.
- **API OpenAI direta:** fora de escopo (credencial centralizada).