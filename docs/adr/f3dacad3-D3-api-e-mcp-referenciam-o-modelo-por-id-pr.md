# ADR: Referência ao modelo por ID na API e no MCP

## Contexto

O PRD deixou em aberto se os agentes referenciam o modelo pelo ID ou pelo identificador. O identificador pode ser editado, e o cliente MCP remove campos nulos.

## Decisão

REST e MCP usam `model_id` na escrita. A leitura traz `model_id` e o objeto `model`. A tool `list_models` expõe os valores, e `update_agent` ganha `clear_model` para voltar ao padrão.

## Consequências

Referências sobrevivem à edição do identificador. A mudança é incompatível para clientes que usam `model` como texto.

## Alternativas

- Referência pelo identificador: mais legível, mas instável.
- Aceitar ambos: mais validação e documentação.