# Contract: UI

## Rotas (`frontend/src/routes/paths.ts`, `AppRoutes.tsx`)

| URL | Tela |
|---|---|
| `/projects/:id/board[?board=PREFIX]` | Kanban com seletor (R13) |
| `/projects/:id/settings` | Propriedades › Geral |
| `/projects/:id/settings/usage` | Propriedades › Consumo |
| `/projects/:id/settings/pipelines[/discover]` | Propriedades › Pipelines (abas Fases da entrega · Discover) |
| `/projects/:id/settings/boards` | Propriedades › Quadros Kanban (lista) |
| `/projects/:id/settings/boards/:prefix` | Edição do quadro; um prefixo inexistente leva à lista com o aviso "Quadro não encontrado" |

A seção `pipelines` sai de `Section`, de `SECTION_LABELS` e da sidebar do projeto. `/projects/:id/pipelines` não é redirecionada e cai no fallback genérico.

## Sidebars (`AppShell` → `Sidebar`)

- **Dashboard do projeto**: Kanban · Discover · Entregas · Agentes · Propriedades. "Pipelines" não aparece mais.
- **Propriedades** (`section === 'settings'`), na mesma estrutura de `SettingsSidebar`:
  1. ← Voltar ao dashboard (`projectPath(id)`)
  2. Geral
  3. Consumo
  4. Pipelines
  5. Quadros Kanban

  "Geral" usa `end` para não ficar ativo nas sub-rotas.

## Kanban (`BoardPage`, `Board`)

- Um seletor (`<select>` estilizado ou um menu) no cabeçalho do quadro mostra o nome dos quadros, com a marca "Padrão". `aria-label="Quadro"`.
- Os cards exibem um chip com `card.key` acima do título, em fonte mono pequena e cor `textMuted`. O detalhe do card mostra a chave no cabeçalho.
- O aviso de quadro inválido usa um `Notice` com `role="status"`, que pode ser fechado.
- As colunas são renderizadas a partir de `GET /boards/{id}/columns`, e não mais de uma constante.
- "Novo card" envia `board_id` do quadro exibido.

## Quadros Kanban — lista (`BoardsSettingsPage`)

- Cabeçalho "Quadros Kanban" com o botão primário "Novo quadro".
- Cada linha é um link para a edição e mostra: nome, chip com o prefixo, tag "Padrão" quando for o caso e a descrição (ou nada).
- **Modal "Novo quadro"**:
  - Campos: Nome (obrigatório), Prefixo (obrigatório, maiúsculas automáticas, sugerido a partir do nome até o usuário editá-lo) e Descrição (opcional, contador até 160).
  - Os erros do servidor (`board_name_taken`, `prefix_taken`, `prefix_invalid`) aparecem no campo correspondente.
  - Ao criar, navega para `/settings/boards/:prefix`.

## Edição do quadro (`BoardEditPage`)

- **Título e descrição**: inline, com autosave no blur e no Enter. Esc desfaz. O estado "Salvando…/Salvo" aparece como nas fases.
- **Prefixo**: exibido somente para leitura.
- **Checkbox "Tornar padrão"**: no padrão aparece marcado e desabilitado, com o hint "Este é o quadro padrão". Marcar abre a confirmação "Novas idas à Execução criarão cards em '<nome>'. Os cards existentes ficam onde estão.".
- **"Excluir quadro"**:
  - Botão de perigo, desabilitado no padrão (tooltip: "Torne outro quadro padrão antes de excluir este") ou com cards ativos (tooltip: "Há N cards ativos neste quadro").
  - O modal de confirmação avisa que os cards arquivados também serão apagados.
- **Colunas**: a mesma linha horizontal de cards de `DeliveryPhasesTab`/`PhaseCardRow`, com arrastar para reordenar, o lápis que abre o modal de nome e descrição, o menu ⋯ › Remover e "+ Passo".
  - O modal da coluna ganha o toggle "Avançar automaticamente", ausente na coluna final.
  - As colunas `initial` e `final` não têm alça de arrastar nem "Remover", e mostram o selo "Fixa".
  - "Adicionar coluna" insere a nova coluna antes da final. Fica desabilitado com 12 colunas, com o hint "Máximo de 12 colunas".
  - Remover uma coluna com cards ativos mostra o erro "Há N cards ativos nesta coluna. Mova-os antes de remover.".

## Ida à Execução (`StageEditor`)

Quando a fase atual é `task_breakdown`, o botão de avançar:

1. busca `execution-preview`;
2. abre o `Modal` "Ir para Execução" com o texto: "Os {N} cards serão criados no quadro '{nome}'." e as ações Cancelar e "Ir para Execução" (primária).

Cancelar fecha o modal sem efeito. Os links "Ver no Kanban" das telas de entrega apontam para `projectPath(id, 'board')`, sem query, ou seja, para o quadro padrão.

## Agentes

Na lista de usos de um agente, os usos de coluna aparecem como "{Quadro} · {Coluna}".
