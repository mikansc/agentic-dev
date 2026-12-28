# UC015 - Refinar Ideia em Conversa com Perguntas Estruturadas

## 1. Visão Geral
- **ID:** UC015
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Conduzir uma conversa iterativa entre usuário e agente sobre todos os repositórios ativos do projeto (em workspace isolado somente leitura com uma worktree destacada por repositório), respondendo a blocos estruturados de perguntas e mensagens livres, com suporte a cancelamento, retomada de sessão (`--resume`) entre máquinas e recuperação de respostas.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/discover/:ideaId`, `IdeaChatPage`), API REST (`GET /api/v1/ideas/{idea_id}`, `GET /api/v1/ideas/{idea_id}/turn-fallbacks`, `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`, `POST /api/v1/ideas/{idea_id}/messages`, `POST /api/v1/ideas/{idea_id}/answers`, `POST /api/v1/ideas/{idea_id}/turns/{turn_id}/cancel`, `POST /api/v1/ideas/{idea_id}/turns/{turn_id}/retry`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/retry`), MCP (`get_idea`, `send_idea_message`, `answer_idea_questions`, `cancel_idea_turn`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner do usuário solicitante, Agente de Discover, Serviço `structured_output` (normalização de blocos JSON quando necessário).
- **Pré-condições de Permissão:** Enviar mensagens, responder perguntas ou tentar novamente exigem acesso ao repositório (`require_dispatch_access`) e runner online do próprio usuário; token `write` em PAT/MCP.

## 3. Pré-condições
- Ideia existe com `status = "refining"` e sem turno ativo (`active_turn_id IS NULL`) para novos envios. A conversa só existe depois de **Iniciar refinamento** (UC014): uma ideia `awaiting` não tem mensagens nem turnos, e o primeiro turno é o do início, não de uma mensagem enviada aqui.
- Agente de Discover configurado (somente leitura, sem comando próprio) e runner do usuário online com o harness do agente.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Turno executado no runner no workspace de planejamento `<data-dir>/workspaces/<project_id>/discover/` (pasta comum sem git, contendo uma worktree destacada por repositório ativo em `<folder>/`, a partir de `origin/<base_branch>`), com cwd na pasta comum e sem ocupar vaga de `max_parallel`. A worktree legada `<data-dir>/worktrees/<id>/discover` é removida na primeira montagem.
  - Resposta do agente gravada como `DiscoverMessage` do tipo `text` ou `questions` (2 a 4 opções, recomendada marcada, única/múltipla escolha), `DiscoverTurn.agent_snapshot` registrando a configuração vigente (incluindo `effort`, exposto em `IdeaTurnRead.effort`), `agent_session_id` atualizado para futuros `--resume` e consumo gravado em `usage_records` (além de possível registro `Plataforma` se houve normalização estruturada).
  - Eventos `DISCOVER_LOG` (streaming de atividade e eventual aviso ao vivo de esforço ignorado em runner `< v12`) e `DISCOVER_UPDATED` enviados aos navegadores.
- **Em caso de falha / cancelamento:**
  - Turno marcado como `failed` ou `cancelled`; mensagem de erro gravada (se falha) e mensagem disparadora marcada como `failed`/`interrupted` para permitir nova tentativa.

## 5. Fluxo Principal
1. O usuário abre a conversa (`/projects/:id/discover/:ideaId`) e acompanha as mensagens em `ChatThread`. A conversa abre com o texto da ideia como primeira mensagem e, quando a ideia tem arquivos ou links, com a linha discreta de contexto lido (`MessageBubble`, mensagem `system`/`context`: "Contexto lido: 2 arquivos e 1 link", nomes e links, nunca o conteúdo dos arquivos).
2. Enquanto o agente trabalha, `ThinkingIndicator` exibe atividade ao vivo via `DISCOVER_LOG`, o badge de `effort` registrado no snapshot do turno (quando configurado) e o botão **Interromper**.
3. Quando o agente envia um envelope `questions`, `QuestionCard` exibe até 4 perguntas estruturadas (opções com descrição, recomendação marcada, seleção única ou múltipla e campo "Outro"). Enquanto houver perguntas pendentes não respondidas, o campo de texto livre (`ChatInput`) fica bloqueado.
4. O usuário preenche todas as perguntas e envia via `POST /api/v1/ideas/{idea_id}/answers`.
5. O backend valida todas as respostas (`_validate_answers`), marca o card de perguntas como `answered: true`, cria uma `DiscoverMessage` (`kind = "answers"`) com o texto renderizado, inicia um `DiscoverTurn` e envia `DISCOVER_DISPATCH` ao runner do usuário (incluindo `repositories` com `repository_id`, `repo_url`, `base_branch`, `label` e `folder`, além de `step` com `effort`, `session_id` e `transcript` completo para fallback, e, numa ideia com arquivos ou links, `idea_context` com o contexto em Markdown, no protocolo 18).
6. No runner, o turno resolve o clone de cada repositório (falhando e reportando `CLONE_MISSING` por repositório quando algum falta), monta `<data-dir>/workspaces/<project_id>/discover/<folder>/`, injeta no prompt a seção `Repositórios do projeto` com rótulo, pasta e branch base, e roda o agente com cwd na pasta comum sob `WorkspaceGuard` em modo workspace (snapshot e restauração de cada worktree filha e remoção do que for criado na pasta comum). Em sessão nova coloca o `idea_context` antes do histórico no prompt. Retoma a sessão (`--resume`) ou usa `transcript` se a sessão não existir naquela máquina/harness (inclusive após migração da worktree legada, uma vez por conversa via `session_reset`), e retorna `DISCOVER_FINISHED`.
7. O backend interpreta a resposta (`text` ou `questions`); se houver tentativa identificável de JSON malformado, aciona `normalize_discover_envelope` (`Instructor` + `LiteLLM`), grava a mensagem final, atualiza `agent_session_id`, registra uso e transmite `DISCOVER_UPDATED`.
8. Quando não há perguntas pendentes, o usuário envia mensagens livres via `POST /api/v1/ideas/{idea_id}/messages` repetindo os passos 5–7.

## 6. Fluxos Alternativos
- **FA01 - Interromper turno em andamento:**
  1. O usuário clica em **Interromper** (`POST /api/v1/ideas/{idea_id}/turns/{turn_id}/cancel`).
  2. Se o turno estava em `waiting_clone`, apenas encerra a espera sem `JOB_CANCEL`; se estava `running`, envia `JOB_CANCEL` por `job_id` ao runner e marca o turno como `cancelled` e a mensagem gatilho como `interrupted`.
- **FA02 - Tentar novamente última mensagem ou turno que falhou:**
  1. Se o último turno `chat` falhou (`retry_turn` ou `retry_message`), o usuário aciona retry sem criar novo histórico duplicado; no `retry_turn`, a mensagem de erro anterior é arquivada (`archived_at`) antes de redisparar.
- **FA03 - Troca de máquina ou de harness entre turnos:**
  1. Como o runner recebe sempre `session_id` e `transcript`, se a sessão não existir na máquina atual (ou se `harness`, `model` ou `provider_profile_id` do agente tiverem mudado), o runner descarta `--resume`, reenvia o histórico salvo (`session_reset = true`) e inicia nova sessão contínua. Alterar apenas `agent.effort` preserva a sessão `--resume`.
- **FA04 - Runner legado (`protocol_version < 12`) com `effort` configurado:**
  1. Quando o turno com `effort` configurado é despachado para runner anterior ao protocolo 12, o turno executa normalmente com o padrão da CLI e o backend transmite apenas ao vivo em `DISCOVER_LOG` a linha `"O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI."` (sem persistência em banco, pois Discover não possui `AgentRun`).
- **FA05 - Fallback automático em turno de Discover (protocolo v22, épico 3d2a411e):**
  1. Em `DISCOVER_DISPATCH`, quando o agente tem fallback configurado, `step.fallback` é enviado e `agent_env` do fallback só é anexado para runners no protocolo 22 ou superior (`DISCOVER_FALLBACK_PROTOCOL_VERSION = 22`). Se a tentativa principal falhar por motivo elegível, o runner executa uma única tentativa com o modelo de fallback em sessão nova (`session_id = None`, com `idea_context` e `transcript` visível completo), sob `WorkspaceGuard` somente leitura, retornando `fallback` e `primary_attempt` em `DISCOVER_FINISHED`. Runners `v19`/`v20`/`v21` continuam rodando turnos saudáveis e gravam `fallback_info.status = "outdated_runner"` em falha elegível.
  2. Os metadados do aviso compacto são servidos em `GET /api/v1/ideas/{idea_id}/turn-fallbacks` (sem uso, custo ou logs; `GET /api/v1/ideas/{idea_id}` e o MCP permanecem inalterados) e os logs redigidos da tentativa principal (até 256 KB) são carregados sob demanda em `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 turn_in_progress` | Novo envio enquanto existe turno ativo | Recusa mantendo apenas um turno ativo por ideia. |
| `409 questions_pending` | Tentativa de enviar texto livre com card de perguntas sem resposta | Recusa exigindo resposta às perguntas pendentes. |
| `409 idea_not_started` | Ideia ainda em `awaiting` (refinamento não iniciado) | Recusa a ação de conversa: "Inicie o refinamento para conversar com o agente". |
| `409 idea_not_refining` | Ideia já fechada ou descartada | Bloqueia modificações na conversa somente leitura. |
| `409 runner_offline` | Sem runner online do usuário no momento do envio | Recusa envio sem enfileirar offline. |
| `409 runner_outdated` | A ideia tem arquivos ou links e nenhum Runner do usuário fala o protocolo 18 (ou o projeto tem mais de um repositório e nenhum fala o 16) | Recusa o turno antes de gravar: "Atualize o Local Runner para usar o contexto da ideia" (com os dois motivos vale a mensagem do contexto). Uma ideia sem contexto não exige o 18. |
| `409 not_retryable` | Tentativa de retry em mensagem/turno que não é o último falho | Recusa operação. |
| `422 answers_invalid` | Alguma pergunta sem resposta, opção desconhecida ou múltipla seleção em pergunta única | Retorna erros de validação por índice. |

## 8. Regras de Negócio
- **RN01:** Cada ideia executa no máximo um turno por vez (`active_turn_id`), sempre nas máquinas do usuário que enviou a mensagem/resposta daquele turno.
- **RN02:** O trabalho roda no workspace `<data-dir>/workspaces/<project_id>/discover/` (pasta comum sem git com uma worktree destacada por repositório ativo em `<folder>/`, atualizada por fetch e checkout destacado quando o workspace está livre; falha de fetch gera apenas aviso e repositório removido do projeto tem sua worktree removida), sem interferir nem disputar vagas (`max_parallel`) com os cards do Kanban. Projetos de um único repositório usam o mesmo layout com uma única pasta filha.
- **RN03:** Respostas em texto livre não disparam `Instructor`/`LiteLLM`; a normalização estruturada só atua quando há tentativa identificável de JSON estruturado (`looks_like_json_attempt`) que falhou na leitura direta.
- **RN04:** `IdeaTurnRead.effort` lê o valor congelado em `DiscoverTurn.agent_snapshot`, mantendo fidelidade ao que foi despachado mesmo após edições posteriores no agente.
- **RN05:** O contexto (arquivos e links) vai ao agente no campo `idea_context` de todo turno de uma ideia de produto com contexto (primeiro turno, mensagens, respostas, nova tentativa, recomeço e fechamento), montado pelo backend, e o Runner o insere no prompt de toda sessão nova (inclusive depois de recomeço ou troca de máquina, harness ou modelo); a conversa técnica nunca o recebe (`backend/tests/test_discover_orchestration.py`, `docs/adr/a3d8de89-D8-contexto-entregue-ao-agente-pelo-campo-i.md`).
- **RN06:** A linha de contexto lido é mensagem de sistema: não entra no `transcript` enviado ao runner nem é arquivada por nova tentativa ou recomeço, que só arquivam a partir de uma resposta do agente (`docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/ideas/{idea_id}`, `GET /api/v1/ideas/{idea_id}/turn-fallbacks`, `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`, `POST /api/v1/ideas/{idea_id}/messages`, `POST /api/v1/ideas/{idea_id}/answers`, `POST /api/v1/ideas/{idea_id}/turns/{turn_id}/cancel`, `POST /api/v1/ideas/{idea_id}/turns/{turn_id}/retry`, `POST /api/v1/ideas/{idea_id}/messages/{message_id}/retry`, MCP `get_idea`, `send_idea_message`, `answer_idea_questions`, `cancel_idea_turn`, WS `DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `DISCOVER_LOG`, `DISCOVER_UPDATED`, `JOB_CANCEL`.
- **Modelos / Tabelas Principais:** `discover_ideas`, `discover_messages`, `discover_turns`, `usage_records`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `backend/app/services/discover_envelope.py`, `runner/agentic_runner/discover_worktree.py`, `runner/agentic_runner/executor.py`, `frontend/src/pages/IdeaChatPage.tsx`, `frontend/src/components/discover/QuestionCard.tsx`, `frontend/src/components/discover/ThinkingIndicator.tsx`, `frontend/src/components/discover/MessageBubble.tsx`, `backend/tests/test_discover_orchestration.py`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `specs/019-product-discover-flow/adr-0012-discover-sessions.md`, `specs/021-discover-two-column-layout/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/07dacfbb-D1-job-vai-para-os-runners-de-quem-o-dispar.md`, `docs/adr/a9894e58-D3-historico-enviado-ao-runner-tambem-em-se.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/a3d8de89-D8-contexto-entregue-ao-agente-pelo-campo-i.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D5-persistencia-em-discover-turns-e-unicida.md`, `docs/adr/3d2a411e-D6-endpoints-rest-dedicados-de-fallback-e-l.md`.
