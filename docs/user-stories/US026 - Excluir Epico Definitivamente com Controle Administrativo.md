# US026 - Excluir Épico Definitivamente com Controle Administrativo

## 1. Identificação e Enquadramento
- **ID:** US026
- **Épico / Domínio:** Ciclo de Vida de Épicos
- **Prioridade:** P2
- **Superfícies:** Interface Web (`EpicActions` → `DeleteDialog`), API REST (`DELETE /api/v1/projects/{project_id}/epics/{epic_id}`), WebSocket (`EPIC_DELETED`, `WORKTREE_RELEASE`) *(Não exposto no MCP na v1.)*
- **Casos de Uso Relacionados:** [UC024](../use-cases/UC024%20-%20Excluir%20Epico%20Definitivamente.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** excluir definitivamente um épico (ativo ou arquivado) confirmando exatamente seu título e bloqueando caso haja jobs ativos,
> **Para que** épicos criados por engano ou obsoletos possam ser removidos sem perder a trilha de auditoria da exclusão nem os registros históricos de consumo e custos financeiros.

## 3. Contexto e Motivação
- Remoção física de um épico impacta múltiplos cards, logs e worktrees; portanto exige permissão dedicada `epic.delete`, dupla confirmação nominal e preservação contabilística de `usage_records` (`specs/004`, `specs/029`, `docs/adr/293c413e-*`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Ocultação para membros e restrição por `epic.delete`
- **Dado** um usuário com papel `member` visualizando um épico ou chamando `DELETE .../epics/{epic_id}`,
- **Quando** renderiza `EpicActions` ou envia a requisição à API,
- **Então** o botão **Excluir** não aparece para membros na interface e chamadas diretas à API retornam `403 forbidden`.

### CA02 - Exclusão definitiva com confirmação pelo título exato
- **Dado** um administrador em um épico ativo ou arquivado sem execuções em curso (`_ensure_idle`),
- **Quando** clica em **Excluir**, digita exatamente o título do épico em `DeleteDialog` e confirma,
- **Então** o sistema grava auditoria permanente em `epic_deletions`, exclui épico, rodadas/decisões/versões técnicas, conversas `kind = "technical"`, cards, execuções, logs e `report_snapshot`, transmite `EPIC_DELETED` e `WORKTREE_RELEASE` aos Runners e redireciona para `/projects/:id/epics`.

### CA03 - Preservação da ideia de produto e da contabilidade de tokens
- **Dado** um épico excluído que nasceu no Discover e possui registros de consumo em `usage_records`,
- **Quando** a exclusão é concluída,
- **Então** a conversa original de produto no Discover (`kind = "product"`) permanece preservada (desvinculada) e todos os `usage_records` sobrevivem com `epic_id = NULL` (`ON DELETE SET NULL`).

## 5. Regras e Restrições de Negócio
- **RN01:** Exige permissão `Permission.EPIC_DELETE` (`epic.delete`) e confirmação nominal exata (`confirm_title.strip() == epic.title.strip()`).
- **RN02:** Não está disponível via MCP na v1 por ser ação destrutiva irreversível de escopo amplo.
- **RN03:** Bloqueia com `409 epic_busy` caso qualquer card ou job do épico esteja em `running`, `queued`, `waiting_slot` ou `pending`.

## 6. Cenários de Borda e Segurança
- **CB01 - Título de confirmação divergente:** `DeleteDialog` e o backend (`422 validation_error`) impedem exclusão acidental.
- **CB02 - Exclusão de épico já arquivado:** Permitida ao administrador seguindo as mesmas checagens.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Gate `epic.delete`, validação de `confirm_title`, gravação em `epic_deletions`, preservação de `usage_records` e ideia de produto, limpeza de worktrees e broadcast `EPIC_DELETED`.
- **Referências no Código:** `backend/app/api/v1/epics.py`, `backend/app/services/epic_archive.py`, `backend/app/models/epic_archive.py`, `backend/app/core/permissions.py`, `frontend/src/components/epic/DeleteDialog.tsx`, `frontend/src/components/epic/EpicActions.tsx`.
- **Specs e ADRs Associados:** `specs/004-archive-delete-deliveries/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `docs/adr/293c413e-D1-coluna-epic-id-em-usagerecord-com-fk-set.md`, `docs/adr/293c413e-D2-registro-de-consumo-sobrevive-a-exclusao.md`.
