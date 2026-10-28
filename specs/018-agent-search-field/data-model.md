# Data Model: Campo de busca de agentes

**Feature**: `specs/018-agent-search-field` | **Date**: 2026-10-27

A feature não altera o banco, a API nem os tipos compartilhados. Só existe estado transitório no frontend.

## Agent (existente, somente leitura)

Definido em `frontend/src/types/api.ts` (`Agent extends AgentInput`). Campos usados pela busca:

| Campo | Tipo | Pesquisável | Observação |
|---|---|---|---|
| `name` | `string` | ✅ | |
| `description` | `string` | ✅ | pode ser `''` |
| `model` | `string \| null` | ✅ | comparado como exibido: `model ?? 'modelo padrão'` (research R3) |
| `skills` | `string[]` | ✅ | cada skill é comparada individualmente |
| `prompt` | `string` | ❌ | excluído (Assumptions do spec) |
| `command` | `string \| null` | ❌ | excluído (Assumptions do spec) |
| `id` | `string` | — | chave da lista e do estado `blocked` |

## Termo de busca (novo, estado local de UI)

| Atributo | Valor |
|---|---|
| Onde vive | `useState<string>('')` dentro de `AgentCatalog` |
| Valor inicial | `''` |
| Persistência | nenhuma: não vai para a URL, para o storage nem para o servidor |
| Ciclo de vida | reiniciado quando o componente é remontado, o que acontece ao trocar de projeto (`ProjectLayout key={projectId}`) ou ao sair e voltar para a tela |

### Regras de validação e derivação

- `needle = normalize(query.trim())`, onde `normalize` remove diacríticos (NFD + `\p{Diacritic}`) e
  converte para minúsculas.
- `needle === ''`: todos os agentes são exibidos (FR-005).
- Caso contrário, o agente é exibido se `normalize(campo).includes(needle)` para algum campo pesquisável (FR-003, FR-004).
- A ordem da lista filtrada é a mesma da lista carregada.

## Estados de exibição derivados

| `list.length` | `filtered.length` | Campo de busca | Conteúdo |
|---|---|---|---|
| 0 | — | oculto | "Nenhum agente cadastrado ainda." |
| > 0 | > 0 | visível | lista com `filtered` |
| > 0 | 0 | visível | `Nenhum agente encontrado para "<query.trim()>"` |
