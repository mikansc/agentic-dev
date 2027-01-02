# ADR: Ferramentas MCP para rodada complementar e vínculos manuais

## Contexto
Assistentes externos precisam executar as mesmas ações da web, com as mesmas regras. O servidor MCP é um repasse direto para o REST.

## Decisão
Criar as tools `start_complementary_round`, `cancel_complementary_round` e `confirm_technical_changes`. Adicionar `decision_keys` e `requirement_refs` a `create_card` e `update_card`. Toda validação fica no backend.

## Consequências
- Paridade sem duplicar regras.
- O catálogo ganha três tools.
- Testes de contrato novos.

## Alternativas
- Sobrecarregar as tools existentes com parâmetros: semântica ambígua para o assistente.