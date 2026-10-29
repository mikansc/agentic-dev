# Contract: MCP — `get_phases` / `update_phases`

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

**Descrição da ferramenta** (nova redação):

> Salva a lista de fases do projeto: envie a lista completa e ordenada e a version lida em get_phases. Fases omitidas são removidas; as fases de refinamento podem ser reordenadas; task_breakdown e execution são fixas e ficam no fim. Com entregas ativas, só é aceito renomear e editar descrições (mesmas chaves, mesma ordem); adicionar, remover ou reordenar dá conflito/phases_locked. Com version desatualizada, a resposta é conflito/phases_changed (leia de novo e repita).

**Erros**: as categorias atuais (`validacao`, `conflito/phases_locked`, `conflito/phases_changed`) não mudam.

## Testes

- `mcp-server/tests/contract/test_tools.py`: o schema de `update_phases` expõe `description` (opcional, nullable); o corpo enviado preserva o omitido e envia o `null` explícito.
- `mcp-server/tests/integration/test_flows.py`: renomear e descrever com entrega ativa → sucesso; reordenar com entrega ativa → `conflito/phases_locked`.
