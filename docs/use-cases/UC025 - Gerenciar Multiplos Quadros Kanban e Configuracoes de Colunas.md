# UC025 - Gerenciar Múltiplos Quadros Kanban e Configurações de Colunas

## 1. Visão Geral
- **ID:** UC025
- **Domínio:** Quadros Kanban e Cards
- **Objetivo:** Criar, editar, definir como padrão e excluir quadros Kanban de um projeto, além de configurar suas colunas (2 a 12 colunas, ordem, nomes, descrições, `auto_advance`, `handoff_produces`, `handoff_consumes`) e cadeias de agentes por coluna com controle de versão otimista.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings/boards`, `/projects/:projectId/settings/boards/:prefix`, `/projects/:projectId/board?board=PREFIXO`), API REST (`GET/POST /api/v1/projects/{project_id}/boards`, `GET .../by-prefix/{prefix}`, `GET/PATCH/DELETE /api/v1/boards/{board_id}`, `GET/PUT /api/v1/boards/{board_id}/columns`, `PUT .../auto-advance`, `PUT .../handoff`, `GET/PUT /api/v1/boards/{board_id}/pipeline`), MCP (`list_boards`, `set_board_default_repository`, `get_pipeline`, `set_pipeline`, `set_column_auto_advance`, `set_column_handoff`), WebSocket (`/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Agentes do projeto, Browser Clients (`BOARDS_UPDATED`, `AGENTS_CHANGED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode configurar quadros e colunas do projeto (escopo `write` em PAT/MCP para mutações).

## 3. Pré-condições
- Projeto existe e possui ao menos um quadro padrão.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Novo quadro criado com prefixo único imutável (2 a 10 letras `A-Z`), 6 colunas padrão (`Backlog`, `To Do`, `Doing`, `Review`, `Staging`, `Production`), `next_card_number = 1` e `auto_advance` herdado de `app_settings.new_project_auto_advance`.
  - Edições em colunas incrementam `columns_version` atomicamente e propagam `BOARDS_UPDATED` (e `AGENTS_CHANGED` se passos ou colunas removidas afetarem pipelines).
  - Exclusão de quadro não padrão sem cards ativos apaga colunas, pipelines e cards arquivados pertencentes a ele.
- **Em caso de falha:**
  - Controle de concorrência otimista (`expected_version`) evita sobrescrever edições simultâneas de colunas (`409 columns_changed`).

## 5. Fluxo Principal
1. O usuário abre **Propriedades → Quadros Kanban** (`/projects/:id/settings/boards`), que lista os quadros do projeto com o padrão em primeiro lugar, exibindo nome, prefixo e descrição.
2. Para criar novo quadro, aciona **Novo quadro**, preenche nome único (até 60 chars, case-insensitive), prefixo imutável (2 a 10 letras `A-Z`, sugerido automaticamente), descrição opcional (até 160 chars) e repositório padrão opcional (`default_repository_id`, entre os vínculos ativos do projeto) → `POST /api/v1/projects/{project_id}/boards`.
3. Ao abrir a edição de um quadro (`/settings/boards/:prefix`), `BoardHeaderForm` permite salvar nome, descrição e **Repositório padrão** (`PATCH /boards/{id}` com `default_repository_id`, ou `null` para remover), **Tornar padrão** (`is_default: true`, desmarcando atomicamente o padrão anterior sob lock do projeto) e **Excluir quadro** (`DELETE /boards/{id}`).
4. Em `BoardColumnsEditor`, o usuário gerencia entre 2 e 12 colunas: pode renomear e descrever todas (incluindo `backlog` e `production`), adicionar novas colunas livres (`c_<8hex>`), reordenar ou remover colunas livres sem cards ativos, configurar `auto_advance` (bloqueado em `production`) e `handoff_produces`/`handoff_consumes` (bloqueados em `backlog`), salvando via `PUT /boards/{id}/columns` com `expected_version`. Ligar `handoff_consumes` faz todos os agentes da coluna receberem o handoff da última coluna que produziu, com as referências (arquivos, commits, PR, testes e lint); a ajuda "Consome handoff" da tela e a descrição de `set_column_handoff` dizem o mesmo.
5. Para cada coluna, o usuário define os passos da cadeia de agentes em ordem e liga opcionalmente `chain_previous` ("usar resposta do passo anterior") nos passos com `step_index > 0`, salvando via `PUT /boards/{id}/pipeline`.

## 6. Fluxos Alternativos
- **FA01 - Sugestão automática do preset `PR writer` na Review:**
  1. Ao ativar `handoff_consumes` na coluna `review`, a UI oferece criar/inserir o preset `"PR writer"` como primeiro passo da cadeia; pelo MCP (`set_column_handoff`), retorna `warning` se a coluna `review` passar a consumir sem o `"PR writer"` como 1º passo.
- **FA02 - Prefixo desconhecido na URL do Kanban:**
  1. Ao abrir `/projects/:id/board?board=INVALIDO`, `BoardPage` exibe o aviso `"Quadro não encontrado; exibindo o padrão"` e limpa o query param para o quadro padrão.

- **FA03 - Atalho para editar o agente da cadeia da coluna:**
  1. No editor de passos da coluna (`StepEditor`), cada passo exibe um atalho (ícone) para `?agent=<uuid>` em `/projects/:projectId/settings/agents`, montado por `agentEditPath(projectId, agentId)` (`frontend/src/routes/paths.ts`) e renderizado por `AgentEditLink` (`frontend/src/components/agents/AgentEditLink.tsx`); passo sem agente válido mostra o atalho desabilitado com a dica `Nenhum agente válido selecionado`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 board_is_default` | Tentativa de excluir o quadro padrão atual | Exige marcar outro quadro como padrão antes. |
| `409 board_has_cards` | Tentativa de excluir quadro com cards ativos (`active_cards > 0`) | Bloqueia exclusão informando a contagem. |
| `409 columns_changed` | `expected_version` desatualizada em `PUT /columns` | Recusa sobrescrita por concorrência otimista. |
| `409 column_has_cards` | Remoção de coluna que ainda possui cards ativos | Bloqueia remoção indicando coluna e contagem. |
| `409 repository_unlinked` | `default_repository_id` aponta para vínculo já desvinculado | Recusa vínculo desvinculado como padrão do quadro. |
| `422 board_name_taken` / `prefix_taken` | Nome ou prefixo já existente no mesmo projeto | Rejeita criação/edição duplicada. |
| `422 columns_invalid` | Menos de 2 ou mais de 12 colunas; `backlog` fora do início ou `production` fora do fim; nomes duplicados; `handoff` em `backlog`; `handoff_produces` sem agentes na coluna | Rejeita com erros por índice/campo. |
| `422 validation_error` | Tentativa em `PUT /pipeline` de remover todos os agentes de coluna com `handoff_produces = true` | Exige desligar `handoff_produces` antes de esvaziar a cadeia. |

## 8. Regras de Negócio
- **RN01:** Todo projeto possui exatamente um quadro padrão (`is_default = true`), garantido por índice único parcial e lock de linha no projeto durante troca.
- **RN02:** O prefixo do quadro é imutável após a criação; números sequenciais de cards são alocados por quadro e nunca reaproveitados.
- **RN03:** `backlog` (`role = initial`) é sempre a primeira coluna e `production` (`role = final`) é sempre a última; nenhuma delas pode ser removida nem movida.
- **RN04:** Colunas criadas manualmente recebem chave `c_<8hex>` e executam apenas seus agentes configurados (sem ações embutidas de `review`/`production`).
- **RN05:** `kanban_boards.default_repository_id` é opcional e deve apontar para um vínculo ativo do projeto (`backend/app/services/boards.py`); ao desvincular esse repositório em `backend/app/services/project_repositories.py`, o campo é limpo automaticamente nos quadros que o utilizavam (D7).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/boards`, `GET .../by-prefix/{prefix}`, `GET/PATCH/DELETE /api/v1/boards/{board_id}`, `GET/PUT /api/v1/boards/{board_id}/columns`, `PUT .../auto-advance`, `PUT .../handoff`, `GET/PUT /api/v1/boards/{board_id}/pipeline`, MCP `list_boards`, `set_board_default_repository`, `get_pipeline`, `set_pipeline`, `set_column_auto_advance`, `set_column_handoff`, WS `BOARDS_UPDATED`, `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `kanban_boards`, `board_columns`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/boards.py`, `backend/app/services/boards.py`, `backend/app/services/board_prefix.py`, `backend/app/schemas/board.py`, `frontend/src/pages/BoardsSettingsPage.tsx`, `frontend/src/pages/BoardEditPage.tsx`, `frontend/src/components/boards/BoardColumnsEditor.tsx`.
- **Specs e ADRs Relacionados:** `specs/026-multiple-kanban-boards/spec.md`, `specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md`, `specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`, `docs/adr/dbea89f9-D5-rota-put-boards-board-columns-key-handof.md`.
