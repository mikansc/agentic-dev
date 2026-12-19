# Contract: MCP — `get_phases` / `update_phases` (removido)

> **Removido pela feature 029:** `get_phases` e `update_phases` não existem mais no MCP nem no REST; as antigas fases de entrega foram substituídas por colunas de quadro. A edição de colunas usa `PUT /boards/{board_id}/columns`, com conflitos `conflito/columns_changed` (versão desatualizada) e `conflito/column_has_cards` (remoção com cards ativos). O restante deste arquivo é histórico da feature 023.

Pacote `mcp-server/agentic_mcp` (servidor stdio e endpoint remoto `/mcp` do backend).

## `get_phases(project_id)`

Devolve o JSON de `GET /phases` ([rest-api.md](rest-api.md)). Cada fase traz `description` (`string | null`). Não há mudança de código além do que a API devolve.

## `update_phases(project_id, version, phases)`

`Phase` (modelo de entrada):

| Campo | Tipo | Descrição exposta à ferramenta |
|---|---|---|
| `key` | `str \| None` | Chave de uma fase existente; omitida para criar uma fase nova. |
| `name` | `str` | Nome exibido da fase (1 a 60 caracteres). |
| **`description`** | **`str \| None`** | **Descrição curta (até 80 caracteres). Omitida numa fase existente, mantém a atual; null limpa.** |

- **Serialização**: `phase.model_dump(exclude_unset=True)`, que substitui `exclude_none=True`. Assim o `null` explícito chega à API e o campo omitido continua omitido.

**Descrição da ferramenta** (histórica): a tool foi removida na feature 029 junto com as fases de entrega; a edição atual de colunas está descrita em `specs/026-multiple-kanban-boards/contracts/mcp-tools.md`.

## Testes

- Testes históricos (removidos com as tools na 029): o schema de `update_phases` expõe `description` (opcional, nullable); o corpo enviado preserva o omitido e envia o `null` explícito.
- Testes históricos: renomear e descrever com entrega ativa → sucesso; reordenar com entrega ativa → conflito. O equivalente atual é o contrato de colunas do quadro.
