# ADR: Esforço do agente como campo de execução

## Contexto
O esforço só faz sentido com modelo e precisa acompanhar o agente no snapshot. A troca de modelo não pode deixar um valor inválido.

## Decisão
`Agent.effort` nullable; validação no create/update contra `available_efforts`; limpeza automática quando o modelo muda e o valor não pertence à nova lista; inclusão em `EXECUTION_FIELDS` e em `snapshot()`.

## Consequências
Mudar o esforço sobe `version` e preserva a sessão do Discover. Um PATCH que só troca o modelo pode devolver `effort = null`. A API mantém o invariante mesmo fora do formulário.

## Alternativas
Exigir que o cliente limpe o campo, deixando estado inválido; rejeitar a troca de modelo com 422, bloqueando uma operação válida por causa de campo derivado.