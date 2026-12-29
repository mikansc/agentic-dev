# US017 - Refinar Ideia em Conversa com Perguntas Estruturadas do Agente

## 1. Identificação e Enquadramento
- **ID:** US017
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/discover/:ideaId`, `IdeaChatPage`, `QuestionCard`), API REST (`GET /api/v1/ideas/{idea_id}`, `GET /api/v1/ideas/{idea_id}/turn-fallbacks`, `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`, `POST /api/v1/ideas/{idea_id}/messages`, `POST /api/v1/ideas/{idea_id}/answers`, `POST /api/v1/ideas/{idea_id}/turns/{turn_id}/cancel`), MCP (`get_idea`, `send_idea_message`, `answer_idea_questions`, `cancel_idea_turn`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `DISCOVER_LOG`, `DISCOVER_UPDATED`, `JOB_CANCEL`)
- **Casos de Uso Relacionados:** [UC015](../use-cases/UC015%20-%20Refinar%20Ideia%20em%20Conversa%20com%20Perguntas%20Estruturadas.md)

## 2. História de Usuário
> **Como** membro refinando uma ideia de produto,
> **Quero** conversar iterativamente com o agente de Discover sobre o código real do repositório, respondendo perguntas estruturadas (opções + opção "Outro") ou mensagens livres com acompanhamento em tempo real e opção de interromper,
> **Para que** decisões de escopo e requisitos fiquem claras antes de consolidar o PRD, mesmo alternando máquinas de Runner ou harnesses CLI entre turnos.

## 3. Contexto e Motivação
- Perguntas livres dispersas prolongam sessões de *grilling*; cartões estruturados (`questions`) tornam escolhas de produto rápidas e explícitas, mantendo o agente estritamente somente leitura numa worktree dedicada (`specs/019`, `specs/021`, `docs/adr/a9894e58-D3`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Resposta estruturada do agente e bloqueio guiado do chat livre
- **Dado** um turno do agente concluído com envelope `questions` (até 4 perguntas, 2 a 4 opções com recomendação marcada e seleção única/múltipla),
- **Quando** `QuestionCard` é exibido na conversa,
- **Então** o campo de texto livre (`ChatInput`) fica bloqueado (`409 questions_pending` na API) até o usuário responder a todas as perguntas e submeter via `POST /api/v1/ideas/{idea_id}/answers`.

### CA00 - A conversa começa no início do refinamento, com o contexto
- **Dado** uma ideia registrada em **Aguardando refinamento** (UC014/US016), que ainda não tem conversa,
- **Quando** alguém confirma **Iniciar refinamento**,
- **Então** a conversa abre com o texto da ideia, a linha discreta "Contexto lido: …" (só com arquivos ou links, sem o conteúdo) e o primeiro turno do agente, que recebe o contexto no `idea_context`; antes disso, mensagens e respostas são recusadas com `409 idea_not_started` ("Inicie o refinamento para conversar com o agente").

### CA02 - Execução em tempo real com streaming de logs e cancelamento
- **Dado** um turno ativo em andamento no Runner do usuário no workspace `<data-dir>/workspaces/<project_id>/discover/` (pasta comum sem git com uma worktree destacada em `<folder>/` por repositório ativo, e seção `Repositórios do projeto` no prompt),
- **Quando** o usuário acompanha o indicador `ThinkingIndicator` via `DISCOVER_LOG` (exibindo eventual badge de `effort` do snapshot do turno) e opcionalmente clica em **Interromper**,
- **Então** o sistema envia `JOB_CANCEL` (ou encerra `waiting_clone` diretamente), marca o turno como `cancelled` e marca a mensagem disparadora como `interrupted` liberando nova tentativa.

### CA03 - Portabilidade de sessão entre máquinas e harnesses e normalização estruturada
- **Dado** troca de máquina de Runner, alteração do harness do agente entre turnos, migração da worktree legada `<data-dir>/worktrees/<id>/discover` (removida na primeira montagem), ou saída JSON malformada com tentativa identificável de estrutura (`looks_like_json_attempt`),
- **Quando** o próximo turno executa ou conclui,
- **Então** o Runner utiliza `transcript` completo quando `--resume` local não existe (`session_reset = true`, uma vez por conversa), mantém `--resume` intacto se apenas `agent.effort` mudou entre turnos, e o backend aciona `normalize_discover_envelope` via `Instructor` + `LiteLLM` sem perder respostas válidas.

## 5. Regras e Restrições de Negócio
- **RN01:** Cada ideia executa no máximo um turno ativo por vez (`409 turn_in_progress`), sempre nas máquinas de Runner do usuário que disparou o turno.
- **RN02:** O workspace `/discover/` é estritamente somente leitura (`WorkspaceGuard` em modo workspace restaura cada worktree filha e remove arquivos criados na pasta comum) e não disputa vagas de `max_parallel` com cards Kanban. Projetos com um único repositório usam o mesmo layout com uma pasta filha.
- **RN04:** O contexto vai ao agente em todo turno (`idea_context`) e a linha de contexto lido é só histórico visível: não entra no `transcript` do agente (`docs/adr/a3d8de89-D8`, `D9`).
- **RN03:** Respostas naturais em texto livre nunca disparam o custo de `Instructor`/`LiteLLM`; a normalização só ocorre em falhas de parse com indício de tentativa JSON.

## 6. Cenários de Borda e Segurança
- **CB01 - Respostas inválidas em `QuestionCard` (`422 answers_invalid`):** Pergunta sem resposta, opção inexistente ou múltiplas opções em pergunta única retornam erros por índice.
- **CB04 - Runner desatualizado (`409 runner_outdated`):** Uma ideia com arquivos ou links só roda em Runner de protocolo 18, e um projeto com mais de um repositório exige o protocolo 16; sem o protocolo exigido, o turno de qualquer mensagem, resposta ou nova tentativa é recusado antes de gravar ("Atualize o Local Runner para usar o contexto da ideia"; só com o motivo dos repositórios, a mensagem pede o protocolo v16). Uma ideia sem contexto não exige o 18. Sem nenhum Runner online a recusa é outra, `409 runner_offline`, e não depende do protocolo.
- **CB02 - Ideia já fechada ou descartada (`409 idea_not_refining`):** Qualquer envio de mensagem ou resposta é bloqueado preservando a trilha somente leitura.
- **CB03 - Runner legado (`protocol_version < 12`) com `effort` configurado:** O turno executa com o padrão da CLI e o backend transmite aviso apenas ao vivo via `DISCOVER_LOG` (`"O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI."`).
- **CB05 - Fallback automático em turno de Discover (protocolo v22):** Em falha elegível do modelo principal, runners com protocolo `>= 22` executam uma única tentativa com o modelo de fallback em sessão nova (`session_id = None`, com `idea_context` e `transcript`), retornando `fallback` e `primary_attempt` em `DISCOVER_FINISHED`. A UI exibe aviso compacto consultando `GET /api/v1/ideas/{idea_id}/turn-fallbacks` e carrega logs redigidos sob demanda em `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs` (sem alterar `GET /api/v1/ideas/{idea_id}` nem o MCP). Runners `v19`/`v20`/`v21` gravam `fallback_info.status = "outdated_runner"` em falha elegível.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Loop completo mensagem/perguntas, bloqueio de chat com perguntas abertas, badge de `effort` em `ThinkingIndicator`, streaming `DISCOVER_LOG`, cancelamento, fallback via `transcript`, preservação de `--resume` ao mudar apenas `effort` e normalização estruturada.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/services/discover.py`, `backend/app/services/discover_envelope.py`, `runner/agentic_runner/discover_worktree.py`, `frontend/src/pages/IdeaChatPage.tsx`, `frontend/src/components/discover/QuestionCard.tsx`, `frontend/src/components/discover/ThinkingIndicator.tsx`, `frontend/src/components/discover/MessageBubble.tsx`, `backend/tests/test_discover_orchestration.py`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `specs/021-discover-two-column-layout/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/07dacfbb-D1-job-vai-para-os-runners-de-quem-o-dispar.md`, `docs/adr/a9894e58-D3-historico-enviado-ao-runner-tambem-em-se.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/a3d8de89-D8-contexto-entregue-ao-agente-pelo-campo-i.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`, `docs/adr/3d2a411e-D2-execucao-do-fallback-em-discover-e-refin.md`, `docs/adr/3d2a411e-D6-endpoints-rest-dedicados-de-fallback-e-l.md`.
