# ADR: Herança de referências em edições e recusa de referências enviadas

## Contexto
As edições à mão (tela) e por assistentes (MCP) criam versões novas por `POST /cards/{id}/handoffs` → `create_human`. Elas precisam manter as referências da versão anterior (RF-25, RF-26) sem permitir alterá-las.

Hoje `CardHandoffCreate` usa `extra="forbid"`, o que devolve um 422 genérico, enquanto `HandoffContent` usa `extra="ignore"` e descarta em silêncio. O QO-11 estava em aberto.

## Decisão
- A nova versão humana copia `refs` da última versão da mesma coluna. Sem versão anterior, nasce sem referências.
- `refs` enviado no topo do corpo ou dentro de `content` é recusado com 422 `handoff_refs_read_only` e mensagem em pt-BR.
- O MCP lê as referências e não as aceita como parâmetro.

## Consequências
- As edições não apagam apontadores.
- Clientes recebem um erro claro, em vez de um descarte silencioso.
- O contrato REST ganha um código de erro novo, documentado e coberto pelos gates de documentação.

## Alternativas
- **Ignorar em silêncio:** rejeitada pela clareza (RNF-06).
- **Permitir edição:** rejeitada, porque está fora do escopo e o servidor não vê o código.