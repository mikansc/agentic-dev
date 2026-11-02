# Research: Épicos no lugar de Entregas

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Fatos do código levantados antes das decisões:

- `Delivery` + `DeliveryStageData` (conteúdo por fase) + `DeliveryPhaseConfig` (fases por projeto) + `PipelineStep` com escopo de fase. `advance_delivery` gera cards a partir da fase `task_breakdown` via `task_parser.parse_tasks`.
- `DiscoverIdea` / `DiscoverMessage` / `DiscoverTurn` implementam o chat (texto + perguntas estruturadas, envelope JSON validado em `discover_envelope.py`, turno `close` gera o PRD). O job de Discover roda na worktree de Discover do projeto e não ocupa vaga (ADR-0018).
- O runner já faz `git push` + `gh pr create` na ação embutida `ensure_pull_request` (coluna `review`), usando o `base_branch` do `JOB_DISPATCH`. Os agentes com escrita **não** podem dar push (`tool_flags`).
- Entrar na coluna final sem agentes arquiva o card direto; com agentes, o sucesso arquiva.
- Protocolo do runner na v6 (028); última migração `0015_runner_worktrees`.
- `GitHubAuthorization` guarda tokens de usuário só para listar/checar repositórios.

---

## R1 — Emenda à constituição (v2.0.0)

- **Decision**: emendar a constituição como parte da feature (MAJOR, 1.4.0 → 2.0.0). Princípio III passa a "Epic Lifecycle & Spec-Driven Workflow": PRD aprovado (Discover) → épico técnico com decisões ligadas a requisitos, aprovadas uma a uma → aprovação do épico cria feature branch com ADRs → cards no Backlog → PR de feature para a main. Princípio II: cards vinculados a um épico podem estar em qualquer quadro; cards de épico com feature branch executam a partir dela e mergeiam nela ao chegar à coluna final.
- **Rationale**: o Princípio III atual exige fases configuráveis; a feature as remove. Sem emenda o gate falha.
- **Alternatives**: manter fases como "modo legado" — rejeitado na sessão de grilling (Q8: migrar e remover).

## R2 — Renomear em vez de criar tabela nova

- **Decision**: a migração `0016_epics` renomeia `deliveries` → `epics`, `delivery_archive_events` → `epic_archive_events`, `delivery_deletions` → `epic_deletions`, `task_cards.delivery_id` → `epic_id`, `discover_ideas.delivery_id` → `epic_id`. Remove `delivery_stage_data`, `delivery_phase_configs` e os `pipeline_steps` de escopo `phase`. API (`/epics`), schemas, serviços, eventos WS e tools MCP usam o nome novo; nenhum alias antigo.
- **Rationale**: preserva IDs, FKs, histórico de arquivamento e relatórios; o rename é barato e a remoção de nomes antigos evita a referência mental ao stepper (Q14).
- **Alternatives**: tabela nova + cópia — mais código de migração e risco de perder vínculos.

## R3 — Chat técnico reaproveita o Discover

- **Decision**: `discover_ideas` ganha `kind` (`product` | `technical`). Uma conversa técnica é uma linha `kind=technical` ligada 1:1 ao épico (`epic_id`), com as mesmas mensagens, turnos, envelope, cancelamento e worktree de Discover. Novo `DiscoverTurnKind.TECH_CLOSE`. A lista do Discover filtra `kind=product`. O pipeline de escopo `discover` ganha um irmão `technical` (um agente, alvo `technical`), com preset "Arquiteto técnico".
- **Rationale**: a UI e o backend do Discover já resolvem chat, perguntas estruturadas, retomada de sessão do agente e interrupção (Q5). Duplicar seria manter dois chats iguais.
- **Alternatives**: tabelas próprias `tech_messages/turns` — duplicação; entidade genérica `conversation` — refatoração maior do Discover sem ganho para o usuário.

## R4 — Decisões versionadas e revisão de escopo reduzido

- **Decision**: `tech_decisions` (chave estável `D1`, `D2`…, posição, estado `approved`/`review`, comentário, `removed_at`) + `tech_decision_versions` (versão, rodada, título, descrição, `requirement_refs`, `cross_cutting`, trade-offs, impactos, ADR opcional). `tech_rounds` registra cada rodada (`initial` | `review`), o escopo (chaves + comentários) e as chaves alteradas fora do escopo. O épico guarda `technical_revision` (incrementa a cada rodada fechada) e `technical_summary`.
- Rodada de revisão: o backend adiciona ao chat uma mensagem de sistema `review_scope` com as decisões marcadas e os comentários; o agente conversa e, no `TECH_CLOSE`, devolve só as decisões que mudou (envelope `decisions` com `key`) e `removed` opcional. Chaves fora do escopo que voltarem alteradas recebem o selo "alterada nesta rodada"; a diferença é calculada no front entre a versão atual e a anterior.
- Ao fechar qualquer rodada, todas as decisões voltam a `approved` (padrão).
- **Rationale**: atende FR-012, FR-016–FR-018 com histórico consultável e diff barato.
- **Alternatives**: guardar só o texto completo do épico técnico por rodada — perde a granularidade por decisão.

## R5 — Identificadores de requisito no PRD

- **Decision**: o prompt de fechamento do Discover passa a exigir requisitos numerados (`RF-01`, `RNF-01`, `US-01`). `requirement_refs` é uma lista de strings; o envelope aceita identificadores nesse padrão ou um trecho citado do PRD (para PRDs migrados sem IDs). Decisão sem refs exige `cross_cutting=true`.
- **Rationale**: SC-003 mede a ligação decisão↔requisito; IDs tornam a rastreabilidade verificável sem parser de PRD.
- **Alternatives**: PRD estruturado em JSON — muda o Discover inteiro e a edição do PRD.

## R6 — Rascunho das escolhas de aprovação

- **Decision**: as escolhas (Aprovado/Revisar + comentário) ficam no `localStorage` do navegador, por épico e `technical_revision`, até o envio. Os envios carregam `technical_revision`; um envio com revisão desatualizada recebe `conflito/technical_changed`.
- **Rationale**: o rascunho é por pessoa e efêmero; a concorrência é resolvida no envio (edge case de duas pessoas).
- **Alternatives**: persistir rascunho no backend — estado compartilhado que ninguém pediu.

## R7 — Job de épico no runner substitui o job de fase

- **Decision**: `JobKind.STAGE` sai; entra `JobKind.EPIC` com `EPIC_DISPATCH` / `EPIC_FINISHED` e worktree `<data_dir>/worktrees/<project>/epics/<epic>` com o branch do épico em checkout. Ações:
  - `prepare`: cria `epic/<short>-<slug>` a partir de `origin/<base>`, grava as ADRs recebidas no dispatch, commita, faz push e garante um PR **draft** para a base. Devolve `pr_url`.
  - `update_adrs`: regrava as ADRs alteradas, commita e faz push.
  - `generate_cards`: roda o agente gerador de cards na worktree do épico (lê PRD, decisões e código) e devolve o envelope `cards`.
  - `finalize_pr`: atualiza o corpo do PR com o relatório e o marca como pronto (`gh pr ready`).
  - `check_pr`: consulta o estado do PR (`gh pr view --json state,mergedAt`).
  - `prepare`, `update_adrs` e `generate_cards` ocupam vaga; `finalize_pr` e `check_pr` não (como o Discover).
- As ADRs são escritas pelo runner, não por um agente: o conteúdo vem pronto do backend (versões aprovadas), o que garante FR-022 e respeita o bloqueio de push dos agentes.
- **Rationale**: reaproveita worktrees, fila e `gh` já existentes; push e PR continuam ações embutidas do runner (Princípio I).
- **Alternatives**: backend criar branch/PR pela API do GitHub — exige permissão de escrita no GitHub App e quebra a regra de que git roda no runner.

## R8 — Cards executam a partir da feature branch

- **Decision**: `JOB_DISPATCH.base_branch` passa a ser `epic.feature_branch` quando o card tem épico com feature branch; senão `project.default_branch`. O card ganha `pr_url`. `ensure_pull_request` (coluna `review`) já usa `base_branch`, então o PR do card aponta para a feature branch sem mudança no runner.
- Worktrees de card já existentes não mudam de base: o branch do card é criado uma vez a partir da base vigente.
- **Rationale**: mudança mínima no caminho de despacho (FR-026, FR-027).

## R9 — Merge automático na coluna final e conflito

- **Decision**: nova ação embutida `merge_pull_request`, executada antes dos agentes da coluna final (chave fixa `production`) **apenas** para cards de épico com feature branch. Entrar na coluna final passa a despachar job para esses cards mesmo sem agentes. A ação garante o PR (`ensure_pull_request`), escolhe o método permitido no repositório (merge commit → squash → rebase, via `gh repo view`) e roda `gh pr merge`. Branch sem diferença para a feature branch: sucesso sem PR.
- Conflito/não mergeável: `JOB_FINISHED` com `status=failed` e `error_code=merge_conflict`. O backend move o card para a última coluna com agentes antes da final (mesmo quadro), grava no handoff uma pendência "resolver conflito com a feature branch `<branch>`" e dispara a coluna. O prompt do card já inclui o handoff.
- **Rationale**: FR-028 sem nova coluna nem agente dedicado.
- **Alternatives**: `gh pr merge --auto` — depende de branch protection e não detecta conflito de forma síncrona.

## R10 — Conclusão: PR de feature pronto e merge detectado

- **Decision**: quando o último card ativo do épico é arquivado (ou excluído), o backend despacha `finalize_pr` com o relatório (o atual `delivery_report`, renomeado) e o épico vai para `ready_for_merge`. Enquanto estiver em `ready_for_merge`, um laço no backend despacha `check_pr` a cada 30 s para um runner online do projeto (sem ocupar vaga) e na conexão do runner. `merged` → `completed`; `closed` → mantém `ready_for_merge` com `feature_pr_state=closed` (FR-030).
- **Rationale**: SC-007 (≤ 1 min) sem permissão nova no GitHub App nem webhook público; o `gh` do runner já está autenticado.
- **Alternatives**: webhook do GitHub App — exige permissão `pull_requests` e endpoint público de eventos; polling no backend com token de usuário — tokens hoje são só para listagem e expiram com o usuário.

## R11 — Geração de cards e rastreabilidade

- **Decision**: envelope `cards` (ver [agent-envelope.md](contracts/agent-envelope.md)) com `title`, `description`, `requirement_refs`, `decision_keys`. `task_cards` ganha `requirement_refs` e `decision_keys` (JSON). Os cards entram no Backlog do quadro escolhido (`epic.target_board_id`), com numeração do quadro. A restrição "card de entrega só no quadro padrão" sai de `create_card` e do serviço.
- "Gerar cards para as mudanças" (FR-024): `generate_cards` com `scope=changed`, passando as decisões cuja versão aprovada mudou desde `epic.cards_generated_revision`, e os cards existentes (título + refs) para evitar duplicação.
- **Rationale**: o agente vê o código (melhor quebra que um parser), e os refs viabilizam SC-002.

## R12 — Estado do épico

- **Decision**: `EpicStatus`: `planning` → `preparing` → (`prepare_failed`) → `executing` → `ready_for_merge` → `completed`. Arquivamento continua por `archived_at`. Enviar revisão num épico aprovado volta para `planning` (invalida `approved_at`/`approved_by`, mantém branch e PR). Reaprovar com branch existente → `preparing` (`update_adrs`) → `executing`.
- Épicos migrados: `executing` se têm cards ativos, `completed` se todos arquivados, senão `planning`; sem feature branch.
- Ver [data-model.md](data-model.md#estados-do-épico).

## R13 — Migração de dados

- **Decision**: na `0016`, para cada entrega: `prd` = conteúdo da fase `discovery`; `technical_summary` = concatenação, com `## <nome da fase>`, de todas as demais fases exceto `task_breakdown` e `execution`; `prd_approved_at` = `created_at` (ou o `closed_at` da ideia de origem); sem decisões estruturadas. `report_snapshot` preservado. A migração é irreversível no `downgrade` para os conteúdos de fase (documentado).
- **Rationale**: FR-007 e SC-006; o texto técnico legado fica legível e o usuário pode iniciar o refinamento técnico para estruturar.

## R14 — Protocolo v7

- **Decision**: `RUNNER_PROTOCOL_VERSION = 7`: remove `STAGE_DISPATCH`/`STAGE_FINISHED`; adiciona `EPIC_DISPATCH`/`EPIC_FINISHED`; `JOB_FINISHED.error_code` opcional; ação `merge_pull_request`; `WORKTREE_RELEASE`/`WORKTREE_SYNC` com `kind=epic`; `DISCOVER_DISPATCH` ganha `conversation_kind` e `context` (PRD e decisões). Runners v6 são recusados. Ver [runner-protocol.md](contracts/runner-protocol.md).

## R15 — Frontend

- **Decision**: rotas `/projects/:id/epics` (abas Ativos/Arquivo) e `/projects/:id/epics/:epicId/:tab` (`produto`, `tecnico`, `tarefas`). A aba Técnico reaproveita `ChatThread`, `ChatInput`, `QuestionCard`, `ThinkingIndicator` do Discover. Diff de decisões por um util de diff por linha (LCS) local, sem dependência nova. O Kanban aceita `?epic=<id>` para filtrar. Configurações: sai `DeliveryPhasesTab`; entram diretório de ADRs e os pipelines `technical` e `card_generation`.
- Ver [ui.md](contracts/ui.md).
