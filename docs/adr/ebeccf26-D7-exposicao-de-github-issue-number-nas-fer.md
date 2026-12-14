# ADR: Parâmetros de issue do GitHub nas ferramentas MCP `create_card` e `update_card`

## Contexto
O PRD deixou como questão em aberto confirmar se `create_card` e `update_card` no servidor MCP (`mcp-server/agentic_mcp/tools/kanban.py`) devem expor o novo campo de issue. No Agentic Dev, o servidor MCP espelha as operações da REST API de cards (inclusive `type`, `epic_id`, `unlink` e `agentic_execution`), e agentes frequentemente criam ou refinam cards via MCP a partir de issues.

## Decisão
1. Em `create_card`: adicionar `github_issue_number: int | str | None = None` (aceitando número positivo, `#123` ou URL da issue do GitHub, repassado à REST API que valida e normaliza).
2. Em `update_card`: adicionar `github_issue_number: int | str | None = None` e `clear_github_issue: bool = False`, espelhando o padrão `epic_id` + `unlink`:
   - recusar `clear_github_issue=True` combinado com `github_issue_number is not None` via `ToolError("validacao", ...)`;
   - quando `clear_github_issue=True`, incluir `"github_issue_number"` em `keep_null` ao chamar `PATCH /cards/{card_id}` com `github_issue_number=None`;
   - atualizar a verificação de payload vazio e a descrição das tools.

## Consequências
- **Positivas**: paridade completa entre UI, REST API e MCP; agentes MCP podem vincular e desvincular issues sem ambiguidade entre valor omitido e remoção explícita.
- **Negativas**: acrescenta mais dois parâmetros opcionais à assinatura de `update_card` e testes de contrato adicionais.

## Alternativas
- **Não expor no MCP**: descartada por criar lacuna de funcionalidade para fluxos automatizados via MCP.
- **Limpar com string vazia `""` sem flag booleana**: descartada por divergir do padrão `unlink` já consolidado na própria ferramenta `update_card`.