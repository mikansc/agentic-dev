# ADR: Histórico no prompt de sessões novas do runner

## Contexto
O backend envia `transcript` em todo `DISCOVER_DISPATCH`, mas o runner só o usa quando a retomada falha (`SessionNotFound`). Um recomeço zera `agent_session_id`, então o turno sai sem `session_id` e o agente não receberia o histórico que sobrou.

## Decisão
`build_discover_prompt` inclui o histórico sempre que `session_id` é nulo e `transcript` não está vazio. O backend continua enviando só mensagens ativas.

## Consequências
O recomeço gera a resposta com o contexto correto. Runners antigos regeneram sem histórico, então é preciso atualizar o runner junto. O primeiro turno de uma ideia não muda, pois o `transcript` é vazio.

## Alternativas
- Embutir o histórico em `message` no backend: muda a semântica do campo e dos testes de `turn_content`.
- Novo campo no dispatch: redundante com `transcript`.
- Manter o fallback como único caminho e forçar `SessionNotFound`: frágil e gera log enganoso.