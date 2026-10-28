# UI Contract: Busca no catálogo de agentes

**Componente**: `AgentCatalog` (`frontend/src/components/agents/AgentCatalog.tsx`)
**Rota**: `/projects/:projectId/agents`

Este contrato define o que os testes podem consultar e o que não pode mudar. Não há contratos de
API: nenhum endpoint é criado ou alterado.

## Função pura

```ts
// frontend/src/components/agents/agentSearch.ts
export function filterAgents(agents: Agent[], query: string): Agent[];
```

- Devolve o mesmo array (por referência) quando `query.trim()` é vazio.
- Caso contrário, devolve um novo array com os agentes que correspondem, na ordem original.
- Os campos comparados e a normalização estão descritos em [data-model.md](../data-model.md).

```ts
// frontend/src/utils/text.ts  (extraído de AllProjectsModal)
export const normalize: (s: string) => string;
```

## Campo de busca

| Atributo | Valor |
|---|---|
| Elemento | `<input type="search">` (componente `Input` de `styles/ui`) |
| Nome acessível | `Buscar agentes` (`aria-label`) → `getByRole('searchbox', { name: 'Buscar agentes' })` |
| Placeholder | `Buscar por nome, descrição, modelo ou skill…` |
| Posição | entre o cabeçalho (título + "Novo agente") e a lista |
| Visibilidade | renderizado apenas quando o projeto tem ≥ 1 agente carregado |
| Tecla `Esc` | limpa o termo |
| Rede | digitar não chama `api.listAgents` nem nenhum outro método de `api` |

## Resultados

| Situação | Saída consultável |
|---|---|
| Agente corresponde | `getByTestId('agent-<name>')` presente (testid existente, inalterado) |
| Agente não corresponde | `queryByTestId('agent-<name>')` ausente |
| Nenhum corresponde | elemento `role="status"` com o texto exato `Nenhum agente encontrado para "<termo aparado>"` |
| Projeto sem agentes | texto `Nenhum agente cadastrado ainda.`; `queryByRole('searchbox')` ausente |

## Invariantes

- Os botões `Editar <nome>` / `Excluir <nome>`, o alerta de exclusão bloqueada e o botão "Novo agente"
  continuam com os mesmos nomes acessíveis e o mesmo comportamento quando o filtro está ativo.
- Depois de criar, editar ou excluir um agente, a lista recarregada pela invalidação existente é
  filtrada de novo com o termo atual.
