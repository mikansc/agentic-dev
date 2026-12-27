# ADR: Ajuste do título por assistentes conectados

## Contexto
O PRD exige que assistentes conectados ajustem o título com as mesmas regras da tela (RF-15, RNF-05), que o agente de Discover não ganhe essa capacidade e que ações novas comecem desligadas para os agentes. O catálogo `contracts/agent-actions.json` define as ações que podem ser liberadas. O Runner nega ao agente de Discover as ferramentas MCP `*idea*`.

## Decisão
Criar a ferramenta MCP `update_idea_title(idea_id, title, expected_title)`, anotada como `WRITE`, que chama `PUT /ideas/{id}/title` e repassa as recusas sem alteração. Registrá-la no grupo `discover` do catálogo como ação que pode ser liberada. Manter `idea` no nome para que a regra de negação do Runner já a exclua do agente de Discover.

## Consequências
- Os assistentes têm os mesmos resultados e recusas da tela.
- Nenhum agente recebe a ação por padrão, porque as listas de ações são explícitas.
- O Runner não muda, e um teste trava o casamento com a regra de negação.
- A spec 019, o README do MCP e os testes de contrato são atualizados.

## Alternativas
- **Ação bloqueada.** Impediria liberá-la de forma deliberada.
- **Campo título em `update_idea_text`.** Mistura regras.
- **Adiar para outra entrega.** Deixaria RF-15 de fora.

## Notas de implementação
- Tool `update_idea_title` em `mcp-server/agentic_mcp/tools/discover.py`, chamando `PUT /ideas/{id}/title`; ação registrada no grupo `discover` de `contracts/agent-actions.json`, fora das bloqueadas e selecionável (`backend/tests/test_agent_actions_catalog.py`, `test_update_idea_title_is_a_discover_action_outside_blocked`).
- A negação ao agente de Discover está travada em `runner/tests/test_agent_actions_contract.py`, `test_update_idea_title_is_denied_to_the_discover_agent_in_both_harnesses`. Testes de contrato da tool: `mcp-server/tests/contract/test_tools.py`, `test_update_idea_title_*`; o catálogo tem 81 operações (`test_catalog_has_81_operations`).
- Documentação: `specs/019-product-discover-flow/contracts/mcp-tools.md`, `mcp-server/README.md` e a nota de versão.
