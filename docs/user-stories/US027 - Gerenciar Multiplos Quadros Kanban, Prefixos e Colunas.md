# US027 - Gerenciar Múltiplos Quadros Kanban, Prefixos e Colunas

## 1. Identificação e Enquadramento
- **ID:** US027
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings/boards`, `/projects/:projectId/settings/boards/:prefix`, `/projects/:projectId/board?board=PREFIXO`), API REST (`GET/POST /api/v1/projects/{project_id}/boards`, `GET .../by-prefix/{prefix}`, `GET/PATCH/DELETE /api/v1/boards/{board_id}`, `GET/PUT /api/v1/boards/{board_id}/columns`, `PUT .../auto-advance`, `PUT .../handoff`, `GET/PUT /api/v1/boards/{board_id}/pipeline`), MCP (`list_boards`, `set_board_default_repository`, `get_pipeline`, `set_pipeline`, `set_column_auto_advance`, `set_column_handoff`), WebSocket (`BOARDS_UPDATED`, `AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC025](../use-cases/UC025%20-%20Gerenciar%20Multiplos%20Quadros%20Kanban%20e%20Configuracoes%20de%20Colunas.md)

## 2. História de Usuário
> **Como** membro organizando fluxos de engenharia no projeto,
> **Quero** criar múltiplos quadros Kanban com prefixos próprios, definir o quadro padrão, personalizar colunas (2 a 12), regras de avanço automático/handoff e cadeias ordenadas de agentes com encadeamento opcional (`chain_previous`),
> **Para que** times ou frentes distintas (ex.: backend, bugs, plataforma) operem fluxos sob medida sem conflito de numeração nem sobrescrita acidental de colunas.

## 3. Contexto e Motivação
- Um único quadro fixo limitava projetos maiores (`specs/026-multiple-kanban-boards`, `specs/027-kanban-column-handoff`).
- Cada quadro garante prefixo imutável (ex.: `SPEC-7`), concorrência otimista em edições de colunas (`columns_version`) e transparência de cadeia e `auto_advance` diretamente nas colunas do Kanban (`specs/037`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criação, seleção padrão e exclusão segura de quadros
- **Dado** um usuário em **Propriedades → Quadros Kanban**,
- **Quando** cria um novo quadro informando nome único (até 60 chars), prefixo imutável (2–10 letras `A-Z`) e descrição, ou altera qual quadro é padrão, ou exclui um quadro não padrão sem cards ativos,
- **Então** o novo quadro inicia com as 6 colunas padrão (`Backlog`..`Production`) herdando `auto_advance` de `app_settings`, a troca de `is_default` é atômica sob lock do projeto, e a exclusão remove colunas/pipelines/arquivados do quadro sem afetar os demais.

### CA02 - Edição de 2 a 12 colunas com controle de versão otimista
- **Dado** o editor `BoardColumnsEditor` em `/settings/boards/:prefix`,
- **Quando** o usuário renomeia/descreve colunas, cria colunas livres (`c_<8hex>`), reordena ou remove colunas livres sem cards ativos, ativa `auto_advance` (exceto em `production`) ou configura `handoff_produces`/`handoff_consumes` (exceto em `backlog`) e salva enviando `expected_version`,
- **Então** o backend valida invariantes, incrementa `columns_version` e transmite `BOARDS_UPDATED` (`409 columns_changed` caso alguém tenha editado antes).

### CA03 - Cadeias de agentes por coluna e sugestão de `PR writer`
- **Dado** configuração de cadeia em uma coluna via `PUT /boards/{id}/pipeline` ou MCP `set_pipeline`,
- **Quando** define múltiplos passos ordenados e habilita `chain_previous` em passos com `step_index > 0`, ou habilita `handoff_consumes` na coluna `review`,
- **Então** passos subsequentes recebem a saída do anterior conforme configurado, e a coluna `review` sugere na UI (ou avisa no MCP via `warning`) o uso de `"PR writer"` como 1º passo.

### CA04 - Atalho para editar o agente de um passo da coluna
- **Dado** uma coluna com cadeia de agentes,
- **Quando** o usuário usa o atalho do passo,
- **Então** abre `?agent=<uuid>` em Propriedades → Agentes; sem UUID válido o atalho fica desabilitado.

## 5. Regras e Restrições de Negócio
- **RN01:** Todo projeto mantém exatamente um quadro `is_default = true`; excluir o quadro padrão (`409 board_is_default`) ou quadro com cards ativos (`409 board_has_cards`) é bloqueado.
- **RN02:** `backlog` (`role = initial`) é sempre a 1ª coluna e `production` (`role = final`) é sempre a última; colunas livres não podem ser removidas enquanto tiverem cards ativos (`409 column_has_cards`).
- **RN02a:** Ligar `handoff_consumes` faz todos os agentes da coluna receberem o handoff da última coluna que produziu, com as referências (arquivos, commits, PR, testes e lint); a ajuda "Consome handoff" da tela e a descrição de `set_column_handoff` dizem o mesmo.
- **RN03:** Coluna com `handoff_produces = true` exige pelo menos 1 agente configurado na cadeia (`422 validation_error` / `columns_invalid`).
- **RN04:** O repositório padrão do quadro (`default_repository_id`) é opcional, configurável na UI (`BoardHeaderForm`, `NewBoardDialog`), API (`PATCH /boards/{id}`) e MCP (`set_board_default_repository` por ID ou rótulo), e é limpo automaticamente quando o vínculo correspondente é desvinculado do projeto (D7).

## 6. Cenários de Borda e Segurança
- **CB01 - Prefixo desconhecido na URL `/board?board=INVALIDO`:** `BoardPage` exibe o aviso `"Quadro não encontrado; exibindo o padrão"` e limpa o parâmetro para o quadro padrão.
- **CB02 - Prefixo e nome duplicados no projeto:** Recusados com `422 prefix_taken` / `board_name_taken`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD de quadros, troca atômica de padrão, edição de 2–12 colunas com `expected_version`, configuração de cadeias/handoff/auto-advance e aviso `review`/`PR writer`.
- **Referências no Código:** `backend/app/api/v1/boards.py`, `backend/app/services/boards.py`, `backend/app/services/board_prefix.py`, `frontend/src/pages/BoardsSettingsPage.tsx`, `frontend/src/pages/BoardEditPage.tsx`, `frontend/src/components/boards/BoardColumnsEditor.tsx`.
- **Specs e ADRs Associados:** `specs/026-multiple-kanban-boards/spec.md`, `specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md`, `specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`, `docs/adr/dbea89f9-D5-rota-put-boards-board-columns-key-handof.md`.
