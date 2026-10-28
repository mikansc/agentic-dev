# Contract: UI de cards (Board e detalhe)

## Board (`/projects/:id/board`)

- Cabeçalho da página com botão **"+ Novo card"** (ícone `Plus`), sempre visível (inclusive sem Entregas).
- Abre `CardFormDialog` (modo criação):
  - **Título**: obrigatório, `maxLength=300`; salvar desabilitado enquanto vazio após `trim`.
  - **Descrição**: `textarea`, opcional.
  - **Entrega**: `select` com "Nenhuma" (valor `null`, selecionado por padrão) seguido das Entregas ativas do projeto (`api.listDeliveries`), rótulo = título da Entrega.
  - Salvar → `POST /projects/:id/cards`. Sucesso: fecha e o card aparece no fim do Backlog. Erro: mensagem no diálogo (`role="alert"`), campos preservados.
- Card (`components/kanban/Card.tsx`):
  - vinculado: ícone `Package` (12px) com `title` e `aria-label` = `Entrega: <título>`; título da Entrega vem do cache de `queryKeys.deliveries(projectId)`.
  - avulso: sem ícone.

## Detalhe do card (`LogViewer`)

- `canEdit(card) = !card.is_archived && card.column === 'backlog' && !['running', 'queued'].includes(card.status)`.
- Quando `canEdit`: botões **"Editar"** (ícone `Pencil`) e **"Excluir"** (ícone `Trash2`, variante perigo) ao lado das ações atuais.
  - Editar → `CardFormDialog` (modo edição, campos preenchidos, Entrega atual selecionada) → `PATCH /cards/:id` enviando só o que mudou; trocar para "Nenhuma" envia `delivery_id: null`.
  - Excluir → `DeleteCardDialog`: "Excluir o card "<título>"? Esta ação é definitiva e apaga também as execuções e os logs." Botões "Cancelar" e "Excluir". Sucesso fecha diálogo e detalhe.
- Quando não `canEdit`: os botões não são renderizados.
- Conflito `card_not_editable`/`delivery_archived` do servidor: mensagem no diálogo aberto.
- Linha de metadados do detalhe mostra `Entrega: <título>` quando vinculado.

## Tempo real (`applyServerEvent`)

Ver [cards-api.md](cards-api.md#websocket). Card criado/editado/excluído por outro cliente aparece/atualiza/some no Board sem recarregar; o detalhe aberto de um card excluído fecha.

## Testes Vitest

| Arquivo | Cobre |
|---|---|
| `hooks/useWebSocket.test.ts` | `CARD_UPDATED` com `delivery_id: null`; troca de vínculo remove da Entrega antiga; `CARD_DELETED` remove de board/deliveryCards/delivery |
| `components/kanban/Card.test.tsx` (novo) | ícone + tooltip quando vinculado; sem ícone quando avulso |
| `components/kanban/CardFormDialog.test.tsx` (novo) | título obrigatório/trim; opções "Nenhuma" + Entregas ativas; payload de criação e de edição (só campos alterados; `null` ao desvincular); erro do servidor preserva campos |
| `components/terminal/LogViewer.test.tsx` | Editar/Excluir visíveis só quando `canEdit`; exclusão pede confirmação e chama `DELETE` |
| `pages/BoardPage.test.tsx` (novo) ou `Board.test.tsx` | botão "+ Novo card" presente e abre o formulário |
