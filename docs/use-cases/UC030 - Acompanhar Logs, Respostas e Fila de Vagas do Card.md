# UC030 - Acompanhar Logs, Respostas e Fila de Vagas do Card

## 1. Visão Geral
- **ID:** UC030
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Fornecer observabilidade completa da execução de um card: streaming ao vivo de logs (`stdout`, `stderr`, `system`), histórico persistido, respostas finais de cada agente com skills/avisos/consumo e posição exata do card na fila global de vagas (`max_parallel`) do projeto.
- **Superfícies de Acesso:** Interface Web (`LogViewer` → seletor **Coluna** (ou o texto **Coluna: …** quando não há seletor), abas **Respostas** e **Logs**, `StatusBadge`, `Terminal`), API REST (`GET /api/v1/cards/{card_id}/logs`, `GET /api/v1/cards/{card_id}/runs`, `GET /api/v1/cards/{card_id}/chain`, `GET /api/v1/projects/{project_id}/slot-queue`), MCP (`list_card_runs`, `get_card_chain`, `get_card_logs`), WebSocket (`/ws/clients?project_id=...`).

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
3. O usuário clica em um card no Kanban ou em Finalizados (gravando `?card=<chave>` com `replace` via `ProjectLayout` em `frontend/src/components/layout/ProjectLayout.tsx:43-48`), ou acessa diretamente uma URL com `?card=<chave>` (inclusive `?board=PREFIX&card=<chave>`), onde `CardDrawer` (`frontend/src/components/layout/CardDrawer.tsx:30-80`) resolve o card por chave via `GET /api/v1/projects/{project_id}/cards/by-key/{key}` (`frontend/src/services/api.ts:389-390`) quando não há seed local e abre `LogViewer`. Se o card for movido e a chave mudar no cache, `LogViewer` (`frontend/src/components/terminal/LogViewer.tsx:89-98`) notifica `ProjectLayout` (`frontend/src/components/layout/ProjectLayout.tsx:57-64`) para reescrever `?card=<chave>` com `replace`.
4. Na aba **Respostas**, `CardRuns` consulta `GET /api/v1/cards/{card_id}/runs` exibindo o resultado de cada execução agrupado por job e passo, incluindo `agent_snapshot` (nome, esforço quando configurado, versão, quadro), resposta final em Markdown (seção **Resposta**, recolhida por padrão e expansível/ocultável pelo usuário a cada passo), skills invocadas, avisos (`write_attempt`, `permission_denied`, `chain_input_truncated`, `handoff_retried`, `handoff_normalized`, `effort_ignored`, etc.) e métricas de consumo.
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
- **FA05 - Mover o card pelo seletor de coluna e mensagem de resultado:**
  1. No cabeçalho do `LogViewer`, o seletor **Coluna** ocupa o lugar do texto **Coluna: …** e lista as colunas ativas do quadro do card, com a atual selecionada. O texto **Coluna: …** continua para card arquivado, enquanto a lista de colunas carrega e quando a lista não traz a coluna do card (`frontend/src/components/terminal/LogViewer.test.tsx::lists every active column, with the current one selected and named "Coluna"`, `LogViewer.test.tsx::keeps the column as text for an archived card, even once the columns loaded`). O seletor segue o card: uma mudança de coluna recebida por `CARD_UPDATED` com o modal aberto atualiza a coluna selecionada (`LogViewer.test.tsx::reflects a column change pushed by card_updated while the modal is open`).
  2. Escolher uma coluna chama `POST /api/v1/cards/{card_id}/move` e, em sucesso, o `LogViewer` fecha o modal e mostra um toast montado por `moveResultMessage` (`frontend/src/components/kanban/moveResultMessage.ts`) a partir do card devolvido pela API e do nome atual da coluna. Esta é a fonte única das mensagens; UC027 e UC028 apontam para cá (`frontend/src/components/kanban/moveResultMessage.test.ts`).
  3. Mensagens, em ordem de montagem: `{chave} movido para {coluna}.`, seguida da nota do estado do card após o movimento: `running` → `Agentes da coluna acionados.`; `waiting_slot` → `Aguardando vaga para iniciar os agentes.`; `waiting_clone` → `Aguardando o clone do repositório para iniciar os agentes.`; `queued` → `Na fila: aguardando um runner online para iniciar os agentes.`; `failed` → `A execução dos agentes falhou.`; demais estados não acrescentam nota. Na coluna final (`production`) com status `running`, `waiting_slot`, `waiting_clone` ou `queued`, acrescenta `O card será arquivado quando a execução terminar.`
  4. Se o card já saiu arquivado do movimento, a mensagem é `{chave} movido para {coluna} e arquivado.` (sem nota de estado, mesmo com status ativo) com a ação **Ver Finalizados**, que leva a `/projects/{project_id}/finished` (`moveResultMessage.test.ts::tells an archived card was archived and offers Finalizados`, `moveResultMessage.test.ts::puts the archive first even when the status is still active`).
  5. Se o card estava com job `running`, a API recusa com `409 job_running` e o `LogViewer` abre **Interromper execução**: o toast só aparece depois que o movimento é aceito, com `force = true` se o usuário confirmar (`LogViewer.test.tsx::asks to interrupt a running agent, disabling the select, and moves with force once confirmed`). Se o movimento for recusado por outro motivo (por exemplo `403 repo_access_denied`), não há toast: o modal fica aberto com o motivo em alerta e o seletor volta à coluna do card (`LogViewer.test.tsx::keeps the modal open, shows the reason and returns the select to the current column when refused`).
  6. Fechar o modal antes do fim do movimento ainda mostra o toast, mas não fecha de novo o modal de outro card aberto depois (`LogViewer.test.tsx::still toasts but does not close again when the modal was closed before the move ended`).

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
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/api/v1/projects.py`, `backend/app/api/websocket.py`, `backend/app/services/orchestrator.py`, `frontend/src/components/layout/ProjectLayout.tsx`, `frontend/src/components/layout/CardDrawer.tsx`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/components/terminal/Terminal.tsx`, `frontend/src/components/runs/AgentRunList.tsx`, `frontend/src/hooks/logStore.ts`, `frontend/src/hooks/useSlotQueue.ts`, `frontend/src/services/api.ts`, `frontend/src/components/layout/CardDrawer.test.tsx`, `frontend/src/components/terminal/LogViewer.test.tsx`, `frontend/src/components/kanban/moveResultMessage.ts`, `frontend/src/components/kanban/moveResultMessage.test.ts`, `frontend/src/components/kanban/useCardMove.ts`, `mcp-server/agentic_mcp/tools/read.py`, `backend/tests/test_card_fallback.py`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/016-agent-run-retry-stop/spec.md`, `specs/028-runner-worktree-jobs/spec.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`.
