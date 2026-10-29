# UI Contract: tela da ideia (`/projects/:projectId/discover/:ideaId`)

Sem contratos de API ou WebSocket novos. Este contrato descreve a estrutura da página que os testes
e o QA verificam.

## Regiões

```text
Page (max-width 1200px)
├── IdeaHeader  <header>           link "Ideias" + <h2> título            (topo, largura total)
└── Layout (grid)
    ├── IdeaSideCard <aside aria-label="Detalhes da ideia">   area "side"
    └── ChatColumn                                             area "chat"
        ├── Banner "PRD gerado" (role=status)
        ├── ChatThread (+ ThinkingIndicator)
        ├── ErrorText de ações do chat (role=alert)
        └── ChatInput | aviso somente leitura (data-testid="read-only-banner")
```

| Largura da viewport | `grid-template-areas` | Colunas | Card |
|---------------------|----------------------|---------|------|
| > 900 px | `"chat side"` | `minmax(0, 1fr) 280px` | `position: sticky; top: 0; align-self: start`, `max-height` limitado à viewport, `overflow-y: auto` |
| ≤ 900 px | `"side" "chat"` | `minmax(0, 1fr)` | estático, largura total, sem `max-height` |

## `IdeaHeader` (reduzido)

- Props: `{ idea: Idea }`.
- Renderiza apenas o link "Ideias" (para `projectPath(project_id, 'discover')`) e o título.
- NÃO renderiza status nem botões de ação (FR-010).

## `IdeaSideCard` (novo)

- Props: `{ idea, runnerOnline, onClose, closing?, onDiscard, discarding?, discardError? }` — as mesmas
  que o `IdeaHeader` recebe hoje, sem mudança de semântica.
- Conteúdo, nesta ordem:
  1. `IdeaStatusBadge` com o status.
  2. `<dl>`: "Criada em" → `<time dateTime={created_at}>`; "Atualizada em" → `<time dateTime={updated_at}>`,
     ambos com `formatDate`. Exibidos mesmo quando iguais.
  3. Ações conforme a matriz em [data-model.md](../data-model.md): link "Revisar PRD", botão
     "Fechar ideia" (com `title` "Runner offline" / "Aguarde o agente terminar" quando desabilitado),
     botão "Descartar", link "Ver Entrega". Labels, ícones e variantes iguais aos atuais.
  4. `ErrorText role="alert"` com o erro de descarte quando o diálogo está fechado.
- O `ConfirmDialog` de descarte ("Descartar ideia?") é renderizado pelo card e continua sobrepondo a
  tela inteira (é modal).

## Garantias

- Nenhum componente do chat é desmontado ao cruzar 900 px (troca puramente CSS).
- Nenhuma rolagem horizontal entre 360 px e 1920 px.
- O aviso de somente leitura (com "Ver Entrega") continua na coluna do chat (FR-012).
