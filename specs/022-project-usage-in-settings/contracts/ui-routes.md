# Contract: rotas e navegação do Consumo em Propriedades

Contrato de interface do frontend (endereços, navegação e chamadas de API). Nenhum endpoint REST ou mensagem
WebSocket muda.

## Rotas

| Endereço | Resultado |
|----------|-----------|
| `/projects/:id/settings` | Propriedades, aba **Geral** selecionada |
| `/projects/:id/settings/usage[?filtros]` | Propriedades, aba **Consumo** selecionada, filtros do endereço |
| `/projects/:id/settings/<outro>` | `replace` → `/projects/:id/settings` |
| `/usage[?project=&filtros]` | `replace` → aba Consumo do projeto (ver data-model, "Redirecionamento legado") ou `/` |
| `/usage/<qualquer>` | `*` global → `/` |

Em todas as rotas `/projects/:id/settings*`: `ProjectSidebar` visível com o item **Propriedades** com
`aria-current="page"` (o `NavLink` de `/projects/:id/settings` casa os subcaminhos); navbar mostra o projeto `:id`.

## Filtros no endereço (aba Consumo)

`period` (omitido quando `30d`), `from` e `to` (só com `period=custom`), `agent`, `source`, `status` (separado por
vírgula). Mudanças de filtro usam `replace` (não criam entradas de histórico), como na 020. Sem `project`.

## Abas (acessibilidade)

`RouteTabs` com `label="Propriedades"`, `panelId="settings-panel"`:

- `role="tablist"` com dois `role="tab"`: "Geral" (`href=/projects/:id/settings`) e "Consumo"
  (`href=/projects/:id/settings/usage`); `aria-selected` na ativa; setas ←/→ alternam.
- Painéis com `role="tabpanel"` e `aria-labelledby` da aba; o painel Geral fica montado com `hidden` quando inativo.

## Barra lateral do projeto

Itens, em ordem: Kanban, Discover, Entregas, Pipelines, Agentes, Propriedades. Nenhum link para `/usage`.

## Troca de projeto pela navbar

`switchProjectPath('/projects/a/settings/usage', 'b')` → `/projects/b/settings/usage` (sem query string).

## Chamadas de API (inalteradas no servidor)

| Momento | Chamada |
|---------|---------|
| Aba Consumo montada | `GET /api/v1/usage/agents?project_id=<id>` |
| Aba Consumo montada / filtros mudam | `GET /api/v1/usage/summary?from&to&tz&project_id=<id>[&agent][&source][&status…]` |
| Aba Geral | nenhuma chamada de consumo |
