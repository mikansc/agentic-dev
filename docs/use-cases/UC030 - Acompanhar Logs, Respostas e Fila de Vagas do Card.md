# UC030 - Acompanhar Logs, Respostas e Fila de Vagas do Card

## 1. Visão Geral
- **ID:** UC030
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Fornecer observabilidade completa da execução de um card: streaming ao vivo de logs (`stdout`, `stderr`, `system`), histórico persistido, respostas finais de cada agente com skills/avisos/consumo e posição exata do card na fila global de vagas (`max_parallel`) do projeto.
- **Superfícies de Acesso:** Interface Web (`LogViewer` → abas **Respostas** e **Logs**, `StatusBadge`, `Terminal`), API REST (`GET /api/v1/cards/{card_id}/logs`, `GET /api/v1/cards/{card_id}/runs`, `GET /api/v1/cards/{card_id}/chain`, `GET /api/v1/projects/{project_id}/slot-queue`), MCP (`list_card_runs`, `get_card_chain`, `get_card_logs`), WebSocket (`/ws/clients?project_id=...`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner (`LOG_STREAM`, `AGENT_RUN_STARTED`, `AGENT_RUN_FINISHED`), Browser Clients.
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar logs, runs, cadeia e fila de vagas do projeto (tokens `read` e `write` permitidos).

## 3. Pré-condições
- Card e projeto existem.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Histórico persistido carregado e concatenado ao fluxo ao vivo (`useLiveLogs`) sem duplicidade de linhas ao abrir o modal.
  - Lista de `AgentRunRead` exibida em ordem cronológica por job, com resposta final, `skills_called`, `warnings`, `consumed_handoff`, `usage` (tokens/custo/duração/chamada linkável), `outcome` (`success`/`error`/`null`) e `outcome_reason` (motivo do veredito de erro), `fallback` (quando o modelo de fallback foi acionado) e resumo total do card.
  - Posição na fila (`Aguardando vaga (Nº)`) atualizada em tempo real via evento `SLOT_QUEUE`.
- **Em caso de falha:**
  - Reconexão automática do WebSocket `/ws/clients` e fallback por consultas REST.

## 5. Fluxo Principal
1. Ao abrir o projeto, `ProjectLayout` conecta ao WebSocket `/ws/clients?project_id=<id>` e passa a receber eventos em tempo real (`CARD_UPDATED`, `JOB_STATUS`, `LOG_STREAM`, `AGENT_RUN_UPDATED`, `SLOT_QUEUE`, `AGENTS_CHANGED`).
2. Quando um card aguarda vaga (`status = "waiting_slot"`), o frontend consulta `GET /api/v1/projects/{project_id}/slot-queue` e atualiza o badge no card com sua posição FIFO (`useSlotQueue`).
3. O usuário clica em um card no Kanban ou em Finalizados (gravando `?card=<chave>` com `replace` via `ProjectLayout` em `frontend/src/components/layout/ProjectLayout.tsx:43-48`), ou acessa diretamente uma URL com `?card=<chave>` (inclusive `?board=PREFIX&card=<chave>`), onde `CardDrawer` (`frontend/src/components/layout/CardDrawer.tsx:30-80`) resolve o card por chave via `GET /api/v1/projects/{project_id}/cards/by-key/{key}` (`frontend/src/services/api.ts:389-390`) quando não há seed local e abre `LogViewer`. Se o card for movido e a chave mudar no cache, `LogViewer` (`frontend/src/components/terminal/LogViewer.tsx:74-81`) notifica `ProjectLayout` (`frontend/src/components/layout/ProjectLayout.tsx:57-64`) para reescrever `?card=<chave>` com `replace`.
4. Na aba **Respostas**, `CardRuns` consulta `GET /api/v1/cards/{card_id}/runs` exibindo o resultado de cada execução agrupado por job e passo, incluindo `agent_snapshot` (nome, esforço quando configurado, versão, quadro), resposta final em Markdown, skills invocadas, avisos (`write_attempt`, `permission_denied`, `chain_input_truncated`, `handoff_retried`, `handoff_normalized`, `effort_ignored`, etc.) e métricas de consumo.
5. Na aba **Logs**, o frontend busca o histórico persistido via `GET /api/v1/cards/{card_id}/logs` (até 2000 últimas linhas, opcionalmente filtradas por `job_id`) e concatena no `Terminal` os chunks recebidos em tempo real por `LOG_STREAM`.
6. Acima das abas, `CardChain` consulta `GET /api/v1/cards/{card_id}/chain` mostrando todos os passos configurados na coluna atual com o estado mais recente de cada agente.

## 6. Fluxos Alternativos
- **FA01 - Consulta via MCP (`get_card_logs`, `list_card_runs`, `get_card_chain`):**
  1. Clientes MCP consultam logs (paginados por `limit`/`offset` e filtráveis por `job_id`), execuções em ordem cronológica e cadeia da coluna atual usando UUID ou chave legível (`SPEC-7` + `project_id`).
  2. Em `list_card_runs` e em `get_card_chain` (cada `latest_run`), `fallback`: resumo compacto da tentativa de fallback (`status`, `reason_code`, `reason_summary`, `model`, `title`, `harness`, `effort`, `error`, `primary_model`, `primary_harness`, `primary_effort`, `primary_error`, `primary_logs_available` e `primary_logs_truncated`), sem `primary_usage`, `primary_usage_record_id` nem os logs do principal, e `null` quando o fallback não foi acionado (`mcp-server/tests/contract/test_tools.py::test_card_runs_and_chain_carry_a_compact_fallback`, `mcp-server/tests/integration/test_flows.py::test_us1_card_runs_carry_the_compact_fallback`).
- **FA02 - Limpeza de logs ao fechar/reabrir ou exclusão em tempo real:**
  1. Ao abrir `LogViewer`, `logStore.clear(key)` limpa linhas em memória já cobertas pelo histórico salvo no banco. Se o card for excluído por outro usuário (`CARD_DELETED`), o modal fecha automaticamente.
- **FA03 - Aviso de esforço ignorado por runner legado (`protocol_version < 12`):**
  1. Ao despachar uma etapa com `effort` configurado para um runner conectado com protocolo anterior a `12`, o orquestrador registra imediatamente `RunWarning` `effort_ignored` (`"O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI."`) no `AgentRun` pendente (mesclado antes dos avisos do runner em `AGENT_RUN_FINISHED`) e persiste uma linha `LogStream.SYSTEM` em `AgentRunLog` (além de broadcast `CARD_LOG`), sobrevivendo ao recarregamento da página.
- **FA04 - Aviso de fallback e tentativa principal na aba Respostas (épico f80aaa16):**
  1. Um passo cujo modelo de fallback foi acionado traz `fallback` em `GET /api/v1/cards/{card_id}/runs`; `AgentRunList` mostra um aviso (tom de atenção quando `status = "success"`, de perigo nos demais) com o modelo principal, o motivo e o desfecho do fallback, e a seção recolhível **Tentativa principal (falhou)** com o uso e o erro do principal. Os logs da tentativa principal só são buscados ao abrir a seção, em `GET /api/v1/cards/{card_id}/runs/{run_id}/fallback-logs` (`logs` redigidos e `truncated`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 card_not_found` / `not_found` | Card ou projeto inexistente (ou `?card=<chave>` inexistente/de outro projeto) | Backend retorna `404`. No drawer centralizado (`frontend/src/components/layout/CardDrawer.tsx:63-71`, `retry: false`), exibe o toast `"Card não encontrado"`, remove a entrada de cache `cardByKey` e limpa apenas `card` da URL com `replace`; outros erros exibem toast com a mensagem e mantêm `card` na URL (`frontend/src/components/layout/CardDrawer.test.tsx`). |
| Queda de WebSocket `/ws/clients` | Perda temporária de conexão do navegador | `OperationsStrip` sinaliza `Reconectando…` e o hook reconecta automaticamente refazendo sincronização. |
| `404 not_found` (`Fallback logs not found`) | `GET /cards/{card_id}/runs/{run_id}/fallback-logs` para run inexistente, de outro card ou sem logs da tentativa principal | Retorna `404`; a UI só oferece os logs quando `primary_logs_available = true` (`backend/app/api/v1/cards.py`, `backend/tests/test_card_fallback.py::test_fallback_logs_endpoint_redacts_truncates_and_enforces_card_scope`). |

## 8. Regras de Negócio
- **RN01:** Toda mudança de estado no orquestrador é comitada no banco **antes** da emissão do evento WebSocket correspondente, evitando que a UI exiba estado não persistido.
- **RN02:** A fila de vagas (`slot-queue`) é única por usuário/projeto em ordem FIFO (`queued_at`), compartilhada entre todos os quadros do projeto e jobs de preparação de épicos (`prepare`, `update_adrs`, `generate_cards`).
- **RN03:** `GET /cards/{id}/logs` ordena em ordem cronológica as últimas `limit` linhas (padrão 2000) por `(created_at, seq)`.
- **RN04:** `GET /cards/{id}/runs` e `GET /cards/{id}/chain` (cada `latest_run`) expõem `outcome` (`success`/`error`/`null`) e `outcome_reason` (motivo do veredito de erro, truncado em 500 caracteres); execuções puladas e as anteriores à migração `0039` têm `outcome = null`.
- **RN05:** `GET /cards/{id}/runs` nunca carrega `fallback_primary_logs` (`backend/tests/test_card_fallback.py::test_list_runs_does_not_load_fallback_primary_logs`); o MCP repassa só os campos escalares de `fallback`, sem uso nem logs do principal.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/cards/{card_id}/logs`, `GET /api/v1/cards/{card_id}/runs`, `GET /api/v1/cards/{card_id}/runs/{run_id}/fallback-logs`, `GET /api/v1/cards/{card_id}/chain`, `GET /api/v1/projects/{project_id}/slot-queue`, MCP `get_card_logs`, `list_card_runs`, `get_card_chain`, WS `/ws/clients` (`LOG_STREAM`, `AGENT_RUN_UPDATED`, `CARD_UPDATED`, `SLOT_QUEUE`).
- **Modelos / Tabelas Principais:** `agent_run_logs`, `agent_runs`, `task_cards`, `epics`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/api/v1/projects.py`, `backend/app/api/websocket.py`, `backend/app/services/orchestrator.py`, `frontend/src/components/layout/ProjectLayout.tsx`, `frontend/src/components/layout/CardDrawer.tsx`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/components/terminal/Terminal.tsx`, `frontend/src/components/runs/AgentRunList.tsx`, `frontend/src/hooks/logStore.ts`, `frontend/src/hooks/useSlotQueue.ts`, `frontend/src/services/api.ts`, `frontend/src/components/layout/CardDrawer.test.tsx`, `frontend/src/components/terminal/LogViewer.test.tsx`, `mcp-server/agentic_mcp/tools/read.py`, `backend/tests/test_card_fallback.py`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/016-agent-run-retry-stop/spec.md`, `specs/028-runner-worktree-jobs/spec.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`.
