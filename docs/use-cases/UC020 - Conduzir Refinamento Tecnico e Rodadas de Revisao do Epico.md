# UC020 - Conduzir Refinamento Técnico e Rodadas de Revisão do Épico

## 1. Visão Geral
- **ID:** UC020
- **Domínio:** Ciclo de Vida de Épicos
- **Objetivo:** Refinar tecnicamente o PRD aprovado em uma conversa iterativa com o agente técnico (com rodada inicial e rodadas de revisão), gerando resumo arquitetural e decisões numeradas (`D1`, `D2`…) versionadas, avaliadas individualmente (`Aprovado` ou `Revisar`) com detecção de alterações fora de escopo.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/epics/:epicId/tecnico`), API REST (`POST /api/v1/projects/{project_id}/epics/{epic_id}/technical/start`, `POST .../technical/close`, `POST .../technical/review`, `GET .../decisions/{key}/versions`, além de `/api/v1/ideas/{technical_conversation_id}/*`), MCP (`start_technical_refinement`, `send_technical_message`, `answer_technical_questions`, `close_technical_refinement`, `submit_technical_review`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Agente do pipeline **Técnico** (preset `Arquiteto técnico`), Local Runner do solicitante, Serviço `structured_output`.
- **Pré-condições de Permissão:** Iniciar, conversar, fechar e abrir revisão exigem acesso ao repositório (`require_dispatch_access`), agente técnico compatível (somente leitura e sem comando próprio) e runner online do solicitante; token `write` via PAT/MCP.

## 3. Pré-condições
- Épico está ativo (não arquivado) e sem produto em revisão (`product_in_review = false`).
- Para iniciar (`technical/start`): épico em `status = "planning"` e sem conversa técnica ativa ainda.
- Para abrir rodada de revisão (`technical/review`): épico em estado revisável (`planning`, `executing`, `prepare_failed`), nenhuma rodada aberta e `revision` enviada igual a `epic.technical_revision`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - `technical/start` cria conversa `DiscoverIdea` (`kind = "technical"`), rodada `TechRound` (`kind = "initial"`, `seq = technical_revision + 1`) e despacha o primeiro turno no runner.
  - `technical/close` solicita ao agente o envelope `decisions` (recuperável via `Instructor` + `LiteLLM`), grava `technical_summary`, cria/atualiza `TechDecision` e `TechDecisionVersion`, incrementa `technical_revision`, fecha a rodada e marca alterações fora do escopo da revisão com diff visível.
  - `technical/review` cria nova rodada `review`, marca decisões escolhidas como `review`, invalida aprovação técnica prévia (se havia) retornando o épico para `planning` sem alterar cards existentes, adiciona mensagem `REVIEW_SCOPE` e inicia turno no runner.
- **Em caso de falha:**
  - Concorrência otimista (`technical_changed`) bloqueia envio baseado em revisão desatualizada sem corromper decisões.

## 5. Fluxo Principal
1. Na aba **Técnico** do épico (`TechnicalTab`), o usuário clica em **Iniciar refinamento técnico** (`POST .../technical/start`).
2. O backend garante o pipeline `technical` (auto-semeando `"Arquiteto técnico"` se vazio), valida runner/repositório, cria a conversa técnica e a rodada inicial e envia `DISCOVER_DISPATCH` com `conversation_kind = "technical"`, `repositories` ativos do projeto (`repository_id`, `repo_url`, `base_branch`, `label`, `folder`) e `context = {prd, technical_summary, repositories, decisions}` (em que `context.repositories` traz `label`, `slug`, `folder` e `base_branch`, e cada decisão inclui seus repositórios resolvidos `{id, label, unlinked}`).
3. O usuário interage com o agente no `TechnicalChat` usando os mesmos mecanismos do Discover (mensagens livres, perguntas estruturadas, `--resume` no workspace `<data-dir>/workspaces/<project_id>/discover/` com cwd na pasta comum e uma worktree destacada por repositório ativo — preservado mesmo ao ajustar apenas `effort`, com `session_reset` via histórico se a sessão não existir após migração da worktree legada —, `ThinkingIndicator` exibindo eventual badge de `effort` do snapshot e atividade `DISCOVER_LOG` com aviso ao vivo em runner `< v12`, cancelamento e retry; UC015).
4. Quando satisfeito, o usuário clica em **Fechar refinamento** (`POST .../technical/close`), disparando turno `TECH_CLOSE` com `TECH_DECISIONS_FORMAT`.
5. Ao receber a resposta, o backend aplica as decisões: cada decisão referencia requisitos (`RF-NN`, `RNF-NN`, `US-NN`) ou possui `cross_cutting = true`, declara em `repositories` os repositórios alterados (resolvidos contra vínculos ativos por apelido, `owner/repo` ou pasta, ou vazio para decisão conceitual de nível do projeto), traz `tradeoffs`, `impacts`, `adr` opcional em Markdown e gera nova versão imutável em `tech_decision_versions` (incluindo a coluna JSON `repository_ids`).
6. Com a rodada fechada, a interface exibe o resumo arquitetural e cada decisão (`DecisionList` / `DecisionRow`) com o seletor **Aprovado | Revisar** (padrão `Aprovado` após fechamento; campo opcional de comentário ao marcar `Revisar`), chips de repositório (`RepositoryChips`: rótulo, `<rótulo> (desvinculado)` ou `Projeto` quando vazia) e histórico de versões (`GET .../decisions/{key}/versions`, também com os chips de cada versão).
7. Se o usuário marcar uma ou mais decisões como **Revisar**, o botão principal muda para **Enviar N para revisão** (`POST .../technical/review` com `revision` e `items`), abrindo uma nova rodada focada apenas nessas decisões.
8. Ao fechar a rodada de revisão, decisões no escopo ganham nova versão; se o agente alterar alguma decisão **fora do escopo**, ela recebe sinalização `"alterada nesta rodada"` e o diff (`DecisionDiff`) para ciência do revisor.

## 6. Fluxos Alternativos
- **FA01 - Revisão em épico já aprovado/em execução (`executing`, `prepare_failed`):**
  1. Enviar decisões para revisão quando o épico já tinha aprovação limpa `approved_at`/`approved_by`/`approved_revision`, retorna `epic.status` para `planning` e mantém os cards existentes no Kanban intactos.
- **FA02 - Recomeçar conversa técnica (UC016):**
  1. Enquanto o épico está em `planning` e sem `product_in_review`, o usuário pode expandir **Ver conversa** e recomeçar a partir de uma resposta do agente, revertendo rodadas e versões posteriores àquele ponto.
- **FA03 - Épico legado migrado:**
  1. Épicos migrados das antigas entregas exibem `technical_summary` sob `"Texto técnico anterior"` antes de iniciar a conversa técnica.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 technical_started` | Tentativa de iniciar refinamento quando já existe conversa técnica ativa | Recusa duplicação. |
| `409 round_open` / `409 round_not_open` | Abrir revisão com rodada aberta, ou enviar mensagem/fechar sem rodada aberta | Bloqueia respeitando máquina de estados da rodada. |
| `409 product_in_review` | Ação técnica enquanto o produto do épico está reaberto no Discover | Bloqueia até o novo PRD ser confirmado. |
| `409 technical_changed` | `revision` enviada no review não bate com `epic.technical_revision` | Recusa e UI exibe banner com botão **Recarregar**. |
| `422 validation_error` | Chaves de decisão desconhecidas ou repetidas no review, ou envelope sem resumo/decisões/vínculo a requisitos | Recusa payload ou falha o turno de fechamento com diagnóstico claro. |
| Falha no turno `tech_close` | `decisions[].repositories` cita apelido, `owner/repo` ou pasta desconhecida ou de vínculo desvinculado | `apply_decisions` recusa atomicamente antes de gravar qualquer decisão com `"Resposta de fechamento cita repositório desconhecido: <ref>"` e mantém a rodada aberta (`backend/app/services/epic_technical.py`). |

## 8. Regras de Negócio
- **RN01:** Toda decisão técnica ativa deve citar pelo menos um requisito do PRD em `requirement_refs` ou possuir `cross_cutting = true`.
- **RN02:** Uma rodada de revisão reescreve somente as decisões do escopo; alterações fora do escopo são permitidas apenas se justificadas e são destacadas explicitamente com selo e diff.
- **RN03:** Em reconfirmação de PRD (UC016/UC017), o refinamento técnico anterior é arquivado logicamente (`archived_at`) preservando histórico e consumo, e a numeração de `technical_revision` continua crescente.
- **RN04:** Cada versão em `tech_decision_versions` persiste de forma imutável a coluna JSON `repository_ids` (preenchida na migração `0051` com o vínculo legado do projeto para versões existentes). Em projeto de um único repositório, omitir `repositories` no envelope grava o único vínculo ativo; em projeto multi-repositório, lista vazia `[]` (ou campo omitido) representa decisão conceitual de nível do projeto, exibida como chip `"Projeto"`. Vínculos desvinculados posteriormente permanecem no histórico marcados como `"<rótulo> (desvinculado)"`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/{project_id}/epics/{epic_id}/technical/start`, `POST .../technical/close`, `POST .../technical/review`, `GET .../decisions/{key}/versions`, endpoints `/api/v1/ideas/{technical_conversation_id}/*`, MCP `start_technical_refinement`, `send_technical_message`, `answer_technical_questions`, `close_technical_refinement`, `submit_technical_review`, WS `DISCOVER_DISPATCH`, `DISCOVER_FINISHED`, `EPIC_UPDATED`.
- **Modelos / Tabelas Principais:** `epics`, `tech_rounds`, `tech_decisions`, `tech_decision_versions`, `discover_ideas`, `discover_messages`, `discover_turns`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_technical.py`, `backend/app/models/tech_decision.py`, `backend/app/schemas/tech_decision.py`, `backend/alembic/versions/0051_tech_decision_repositories.py`, `runner/agentic_runner/executor.py`, `frontend/src/components/epic/TechnicalTab.tsx`, `frontend/src/components/epic/TechnicalChat.tsx`, `frontend/src/components/epic/DecisionList.tsx`, `frontend/src/components/epic/DecisionRow.tsx`, `frontend/src/components/epic/DecisionDiff.tsx`, `frontend/src/components/epic/RepositoryChips.tsx`, `frontend/src/components/epic/ApprovalBar.tsx`.
- **Specs e ADRs Relacionados:** `specs/029-epics-replace-deliveries/spec.md`, `specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`, `specs/030-default-epic-agents/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/a9894e58-D8-arquivar-o-tecnico-preservando-a-unicida.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`.
