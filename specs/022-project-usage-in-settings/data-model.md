# Data Model: Consumo dentro das Propriedades do projeto

Nenhuma entidade persistida nova ou alterada. O backend (`usage_records`, ADR-0013) e os schemas `UsageSummary` /
`UsageAgentOption` continuam iguais. O que muda é o estado de UI derivado do endereço.

## SettingsTab (frontend, `routes/paths.ts`)

| Valor | Endereço | Conteúdo |
|-------|----------|----------|
| `general` (padrão) | `/projects/:projectId/settings` | `ProjectSettingsForm` (sem mudanças) |
| `usage` | `/projects/:projectId/settings/usage` | `ProjectUsagePanel` |

- `parseSettingsTab(raw)`: `'usage'` → `'usage'`; qualquer outro valor → `'general'`.
- Segmento presente e inválido (ex.: `/settings/xyz`, `/settings/general`) → `Navigate replace` para `/projects/:id/settings`.

## UsageFilters (frontend, `hooks/useUsageFilters.ts`) — alterado

| Campo | Antes (020) | Agora |
|-------|-------------|-------|
| `period` (`7d`/`30d`/`month`/`custom`, padrão `30d`) | igual | igual |
| `from`, `to` (`YYYY-MM-DD`, só com `custom`) | igual | igual |
| `project` | `?project=` | **removido**: vem do parâmetro `projectId` do hook |
| `agent` | `?agent=` | igual (chave de `UsageAgentOption`, só agentes do projeto) |
| `source` (`card`/`stage`/`discover`) | igual | igual |
| `status` (lista `success`/`failed`/`cancelled`) | igual | igual |

`UsageQuery` gerada: `{ from, to, tz, project_id: projectId, agent?, source?, status? }` — `project_id` sempre presente.

`setProject` sai do hook. `?project=` que aparecer no endereço da aba é ignorado (e some na próxima mudança de filtro).

## Query keys (`hooks/useWebSocket.ts`)

- `usageSummary(query)` — inalterada (a query já inclui `project_id`).
- `usageAgents` → `usageAgents(projectId)` = `['usage', 'agents', projectId]`.

## Redirecionamento legado (`/usage`)

Entrada: `?project`, `?period`, `?from`, `?to`, `?agent`, `?source`, `?status` (formato da 020).

| Situação | Destino |
|----------|---------|
| `project` existe na lista de projetos | `/projects/<project>/settings/usage` + filtros (com `agent`) |
| `project` ausente/inexistente, há projeto recente válido | `/projects/<recente>/settings/usage` + filtros (sem `agent`) |
| nenhum dos dois | `/` (HomeRedirect decide) |
| erro ao listar projetos | `/` |

Os filtros são copiados como vieram; valores inválidos já são normalizados por `useUsageFilters` no destino.
