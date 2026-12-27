# UC029 - Gerenciar Handoffs Estruturados Entre Colunas do Card

## 1. Visão Geral
- **ID:** UC029
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Transferir contexto estruturado (`summary`, `decisions`, `pending`, `risks`) entre colunas produtoras e consumidoras de um quadro Kanban por meio de versões imutáveis em `card_handoffs`, com recuperação automática em duas camadas contra formatação inválida e suporte a criação/edição manual por humanos ou MCP.
- **Superfícies de Acesso:** Interface Web (`LogViewer` → aba **Handoff** / `CardHandoff`), API REST (`GET /api/v1/cards/{card_id}/handoffs`, `GET /api/v1/cards/{card_id}/handoffs/{column_key}/{version}`, `POST /api/v1/cards/{card_id}/handoffs`), MCP (`get_card_handoff`, `update_card_handoff`), Local Runner (`handoff.py`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Sistema / Local Runner (produção e consumo automáticos durante jobs de coluna) e Usuário autenticado (consulta e versão humana manual).
- **Atores Secundários:** Agentes da cadeia da coluna, Serviço `structured_output` (`Instructor` + `LiteLLM`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar handoffs e criar versão humana enquanto o card não está rodando (escopo `write` em PAT/MCP para criação).

## 3. Pré-condições
- Para **produção automática**: coluna configurada com `handoff_produces = true` e pelo menos 1 agente.
- Para **consumo automático**: coluna configurada com `handoff_consumes = true` e existência prévia de pelo menos 1 versão de handoff gerada em outra coluna do mesmo quadro do card.
- Para **criação humana manual (`POST .../handoffs`)**: card parado (não `running`), épico ativo (se vinculado), e `column_key` pertencente a uma coluna do quadro configurada com `handoff_produces = true`.

## 4. Pós-condições
- **Em caso de sucesso (produção):**
  - Nova linha imutável inserida em `card_handoffs` com `version` incremental (`1, 2, ...`) por `(card_id, column_key)`, `origin = "agent"` ou `"human"`, `agent_run_id` (ou `created_by_id`) e `content` validado.
  - Evento `CARD_HANDOFF` broadcastado aos navegadores antes de eventual `auto_advance`.
- **Em caso de sucesso (consumo):**
  - Última versão da última outra coluna produtora do quadro é entregue em `JOB_DISPATCH.handoff` e formatada em Markdown no prompt de **todos** os agentes da cadeia, com a seção **Referências** quando houver (`consumed_handoff_id` gravado em cada corrida do job).
- **Em caso de falha:**
  - Falha por falta de handoff disponível em coluna consumidora marca o card como `failed` (`"Handoff indisponível: nenhuma coluna produziu handoff para este card."`) antes de entrar na fila de slots.
  - Falha irrecuperável na extração do `<handoff>` marca o run e o card como `failed` (preservando `commit_hash` e `pr_url`), bloqueando `auto_advance`.

## 5. Fluxo Principal
1. Ao despachar job para coluna com `handoff_produces = true`, o backend envia `produce_handoff = true` em `JOB_DISPATCH`.
2. No runner, o `Executor` anexa `HANDOFF_INSTRUCTION` ao prompt exclusivamente do último agente da cadeia (`is_last_step`), exigindo um bloco `<handoff>{"summary", "decisions", "pending", "risks"}</handoff>`.
3. Ao término do último passo, `extract_handoff` valida estritamente o último bloco `<handoff>` encontrado (`summary` não vazio; `decisions`, `pending`, `risks` listas de strings não vazias, podendo ser `[]`).
4. Se o bloco estiver ausente ou inválido e houver sessão retomável (sem `command` próprio e com `{session_flags}`), o runner executa **Camada 1**: até **1 retomada somente leitura** com `--resume` sob `WorkspaceGuard` (`handoff_retried`, preservando a resposta original e somando o consumo).
5. Se ainda persistir inválido (ou sem sessão retomável), o runner preserva `commit_hash` e `pr_url` e envia `handoff: null` com warning `handoff_unparsed`.
6. No backend (`handle_job_finished`), se `produced_handoff` vier nulo, aciona a **Camada 2**: `normalize_handoff_output` chama `Instructor` + `LiteLLM` (`temperature=0`, até 2 retentativas, timeout 30s) sobre `last_run.output`, registrando `handoff_normalized` e consumo `UsageSource.BACKEND` (ou falhando caso `unrecoverable`, sem inventar conteúdo).
7. Com `HandoffContent` válido, o backend salva a próxima versão em `card_handoffs`, emite `CARD_HANDOFF` e prossegue com `auto_advance` ou `ready_for_review`.
8. Quando o card entra em uma coluna com `handoff_consumes = true`, `orchestrator._dispatch_card_job` busca `latest_for_dispatch` (versão mais recente da última outra coluna do quadro) e entrega em `JOB_DISPATCH.handoff`, renderizado por `render_handoff` no prompt de todos os agentes da cadeia, em qualquer ponto de partida (cadeia inteira, "Tentar novamente", reinício de passo e Play). A seção **Referências** (arquivos alterados e lidos, commits, PR, testes e lint) só entra quando o handoff tem referências; handoffs antigos são entregues sem ela. Play ou reinício de passo `N > 0` em coluna consumidora sem handoff falha com "Handoff indisponível". O corte geral `MAX_CHAIN_CHARS` é mantido e, quando aplicado, a corrida registra o aviso "O handoff recebido era longo demais e foi truncado no prompt."

## 6. Fluxos Alternativos
- **FA01 - Consulta e edição humana na aba Handoff (`POST /api/v1/cards/{id}/handoffs`):**
  1. Na aba **Handoff** do `LogViewer` (ou via MCP `get_card_handoff` / `update_card_handoff`), o usuário visualiza a versão mais recente de cada coluna e seu histórico completo (`version = 1, 2...`).
  2. Com o card parado, o usuário cria uma nova versão humana editada (`origin = "human"`), sem sobrescrever versões anteriores.
- **FA02 - Card em conflito de merge (UC027):**
  1. Mesmo que a coluna de destino do retorno não tenha `handoff_consumes = true`, enquanto `card.merge_conflict_at != null` o backend injeta o handoff automático contendo a pendência do conflito no despacho.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 handoff_not_found` | Card sem handoff ou versão solicitada inexistente | Retorna erro de handoff não encontrado. |
| `409 card_running` | Tentativa de criar versão humana enquanto card está `running` | Bloqueia edição manual durante execução. |
| `422 handoff_refs_read_only` | `POST .../handoffs` com `refs` no corpo ou dentro de `content` | Recusa com mensagem em pt-BR; a nova versão humana herda as referências da última versão da coluna. |
| `422 handoff_column_not_producer` | `POST .../handoffs` para coluna removida ou com `handoff_produces = false` | Rejeita gravação. |
| Card `failed` (assíncrono) | Coluna com `handoff_consumes = true` sem handoff prévio (inclusive em Play ou reinício de passo), ou falha nas duas camadas de recuperação | Card falha explicitamente sem avançar nem ocupar fila indevidamente. |

## 8. Regras de Negócio
- **RN01:** Versões de handoff são imutáveis e versionadas incrementalmente por `(card_id, column_key)`.
- **RN02:** A coluna consumidora recebe apenas a versão mais recente produzida por qualquer **outra** coluna do mesmo quadro do card, e **todos** os agentes da cadeia a recebem, com as referências, sem configuração por coluna.
- **RN03:** Nem a retomada `--resume` no runner (Camada 1) nem o normalizador `Instructor`/`LiteLLM` (Camada 2) podem inventar resumos quando a saída bruta for vazia ou sem substância real.
- **RN04:** Um veredito de erro do agente (`<agent_status>{"status":"error","reason":"…"}</agent_status>`) tem **precedência sobre o `<handoff>`**: a produção do handoff é descartada, não há retomada de handoff nem `handoff_unparsed`/"Invalid handoff", e o card falha com `last_error = reason` bloqueando o `auto_advance`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/cards/{card_id}/handoffs`, `GET /api/v1/cards/{card_id}/handoffs/{column_key}/{version}`, `POST /api/v1/cards/{card_id}/handoffs`, MCP `get_card_handoff`, `update_card_handoff`, WS `JOB_DISPATCH`, `AGENT_RUN_FINISHED`, `CARD_HANDOFF`.
- **Modelos / Tabelas Principais:** `card_handoffs`, `agent_runs` (`consumed_handoff_id`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/handoffs.py`, `backend/app/schemas/handoff.py`, `backend/app/services/structured_output.py`, `runner/agentic_runner/handoff.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/runs/CardHandoff.tsx`.
- **Specs e ADRs Relacionados:** `specs/027-kanban-column-handoff/spec.md`, `specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`, `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`, `specs/040-handoff-references/spec.md`, `specs/040-handoff-references/adr-0025-handoff-references.md`.
