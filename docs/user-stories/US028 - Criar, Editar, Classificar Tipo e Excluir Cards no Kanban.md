# US028 - Criar, Editar, Classificar Tipo e Excluir Cards no Kanban

## 1. Identificação e Enquadramento
- **ID:** US028
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`BoardPage` → `CardFormDialog`, `Card.tsx` + `CardTypeChip`, `LogViewer`), API REST (`GET .../board`, `GET .../cards/by-key/{key}`, `POST /api/v1/projects/{project_id}/cards`, `POST /api/v1/epics/{epic_id}/cards`, `GET/PATCH/DELETE /api/v1/cards/{card_id}`), MCP (`get_kanban_board`, `get_card`, `create_card`, `update_card`, `delete_card`), WebSocket (`CARD_UPDATED`, `CARD_DELETED`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC026](../use-cases/UC026%20-%20Criar,%20Editar,%20Classificar%20Tipo%20e%20Excluir%20Card%20no%20Kanban.md)

## 2. História de Usuário
> **Como** membro operando tarefas no Kanban,
> **Quero** criar cards avulsos ou vinculados a épico escolhendo seu tipo (`Tarefa`, `Épico`, `Bug` ou `Estudo`), reclassificar o tipo a qualquer momento sem interromper execuções e editar/excluir cards inativos no Backlog,
> **Para que** demandas pontuais, correções e pesquisas convivam organizadas com os cards de épicos com identificação visual clara e controle seguro de disparo.

## 3. Contexto e Motivação
- Cards avulsos suportam bugs e tarefas independentes de épicos (`specs/014-standalone-cards`).
- A iniciativa `0e59abf6` introduziu a taxonomia fixa de tipos (`task`, `epic`, `bug`, `study`) com chip categórico no cartão, seletor na criação/detalhe e edição isolada segura de `type` em qualquer estágio sem interromper jobs ou desarquivar cards (`docs/adr/0e59abf6-*`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criação no Backlog com classificação de tipo e chave sequencial
- **Dado** um projeto e quadro Kanban ativos,
- **Quando** o usuário cria um card por `+ Novo card` (com rascunho preservado localmente), `POST /projects/{id}/cards`, `POST /epics/{id}/cards` ou MCP `create_card`, informando título (1–300 chars), descrição Markdown, tipo (`task` padrão, `epic`, `bug` ou `study`) e épico ativo (opcional para `task`/`bug`/`study`; obrigatório e não `completed` para `type = "epic"`),
- **Então** o sistema aloca atomicamente `<PREFIXO>-<N>` no fim de `backlog`, avalia `orchestrator.trigger_column` conforme `agentic_execution`, exibe `CardTypeChip` no cartão e emite `CARD_UPDATED`.

### CA02 - Reclassificação isolada do tipo em qualquer coluna, status ou arquivo
- **Dado** um card existente em qualquer coluna/status (inclusive `running`), ou mesmo já arquivado (via API/MCP),
- **Quando** recebe `PATCH /api/v1/cards/{id}` (ou MCP `update_card`) contendo **apenas** `{type}`,
- **Então** o tipo é atualizado sem exigir que esteja em `backlog` nem parado, sem interromper execução em voo, sem desarquivar o card e emitindo `CARD_UPDATED`; para `type = "epic"`, força `agentic_execution = false`, exige que o card tenha `epic_id` válido vinculado (`422 validation_error` caso contrário, com a opção `Épico` desabilitada no `LogViewer` para cards avulsos) e bloqueia a conversão se o card estiver arquivado ou com job ativo/em fila (`409 card_not_editable`), além de bloquear vínculo a épico arquivado (`409 epic_archived`), `completed` (`409 epic_state`) ou que já possua card `epic` (`409 epic_card_already_exists`).

### CA03 - Edição completa e exclusão restritas ao Backlog ocioso
- **Dado** um card no Backlog sem job ativo/em fila e não arquivado,
- **Quando** o usuário edita título/descrição/vínculo de épico ou confirma exclusão (`DELETE /cards/{id}` ou MCP `delete_card` com `confirm=true`),
- **Então** campos são atualizados ou card/runs/logs removidos permanentemente emitindo `CARD_DELETED` + `WORKTREE_RELEASE`; fora do Backlog ou com job ativo, payloads mistos ou de edição retornam `409 card_not_editable` atomicamente (cards `type = "epic"` mantêm edição e exclusão livres no Backlog sem recriação automática, mas nunca podem assumir `epic_id = null` / `"Nenhum"` enquanto permanecerem como `epic`).

## 5. Regras e Restrições de Negócio
- **RN01:** Os 4 tipos válidos são fixos (`task`, `epic`, `bug`, `study`), sendo `task` o padrão inclusive em criações sem `type` explícito.
- **RN02:** Na criação manual via REST/MCP, `requested_by_id` inicia `NULL` para evitar disparo inesperado em Runner de terceiros caso `backlog` tenha agentes; o primeiro `run`/`retry`/`move` humano assume a posse.
- **RN03:** `agentic_execution = false` na criação impede disparos automáticos no Backlog e em futuras movimentações até execução manual ou reativação da flag; cards `type = "epic"` sempre nascem ou são convertidos com `agentic_execution = false` e nunca disparam agentes (`US030`).
- **RN04:** Cada `epic_id` pode ter no máximo um card `type = "epic"` vinculado (índice único parcial `uq_task_cards_epic_controller` + validação de serviço), e cards `type = "epic"` exigem obrigatoriamente um `epic_id` ativo não concluído (`status != "completed"`) tanto na criação quanto na edição/reclassificação (`422 validation_error` se ausente ou desvinculado sem mudar de tipo).
- **RN05:** Todo card comum mira exatamente um repositório (`repository_id`), resolvido por informado → padrão do quadro → único vínculo ativo → `422 repository_required` (`409 repository_unlinked` para vínculo desvinculado), editável apenas no Backlog; o controlador `type = "epic"` fica sem repositório e exibe apenas o chip «Épico». Issue numérica resolve no repositório do card, URL divergente retorna `422 issue_repository_mismatch`, e trocar o repositório de um card com issue exige decidir `github_issue_number` na mesma requisição (o `CardFormDialog` avisa e limpa a issue). No MCP, `create_card` e `update_card` aceitam `repository_id` por UUID ou rótulo.

## 6. Cenários de Borda e Segurança
- **CB01 - Payload misto fora do Backlog (`{type, title}`):** Rejeitado atomicamente com `409 card_not_editable` sem aplicar o `type` isoladamente.
- **CB02 - Vínculo a épico arquivado (`409 epic_archived`), concluído (`409 epic_state`) ou duplicidade de card `epic` (`409 epic_card_already_exists`):** Recusado na criação e edição, inclusive sob concorrência via `IntegrityError`.
- **CB03 - Reclassificação para `epic` em card arquivado ou com job ativo/em fila (`409 card_not_editable`):** Recusada no fluxo `type_only` para evitar card `epic` em execução ou arquivado sem concluir épico.
- **CB04 - `type` nulo/desconhecido ou `type = "epic"` sem `epic_id` válido:** Recusado com `422 validation_error` (na UI, `CardFormDialog` remove `"Nenhum"` e desabilita épicos `completed`, e `LogViewer` desabilita a opção `Épico` para cards avulsos).

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Criação avulsa/épico com rascunho local, `CardTypeChip` no board/filtro, reclassificação isolada de `type` sem efeitos colaterais, trava `card_not_editable` e exclusão limpa.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/cards.py`, `backend/app/services/errors.py`, `backend/app/models/task_card.py`, `backend/app/schemas/task_card.py`, `frontend/src/components/kanban/CardFormDialog.tsx`, `frontend/src/components/kanban/Card.tsx`, `frontend/src/components/kanban/CardTypeChip.tsx`.
- **Specs e ADRs Associados:** `specs/014-standalone-cards/spec.md`, `specs/014-standalone-cards/adr-0010-standalone-cards.md`, `docs/adr/0e59abf6-D1-modelo-de-dados-e-migracao-do-tipo-do-ca.md`, `docs/adr/0e59abf6-D2-contrato-rest-do-tipo-e-edicao-isolada-n.md`, `docs/adr/0e59abf6-D4-contrato-mcp-de-criacao-edicao-e-leitura.md`, `docs/adr/fefb9785-D2-unicidade-do-card-epico-por-epico-e-regr.md`, `docs/adr/fefb9785-D3-bloqueio-total-de-agentes-automatico-e-m.md`.
