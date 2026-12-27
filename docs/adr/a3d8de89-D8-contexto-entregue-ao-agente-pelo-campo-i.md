# ADR: Protocolo do Runner v18 com contexto da ideia

## Contexto
`build_discover_prompt` só manda o prompt completo em sessão nova; a sessão retomada recebe só a mensagem. Sessões novas surgem no meio da conversa: ao recomeçar, ao trocar harness, modelo ou perfil, e no fallback de `SessionNotFound`. O transcript é cortado em 200 mil caracteres. O cliente WebSocket do Runner usa o limite padrão de 1 MiB.

## Decisão
- `DISCOVER_DISPATCH.idea_context` (texto Markdown montado pelo backend), enviado em todo turno de ideia de produto com contexto.
- O Runner v18 insere esse texto antes do histórico em toda sessão nova e aceita mensagens de até 8 MiB.
- O backend exige protocolo 18 para ideias com contexto (`runner_outdated` caso contrário); ideias sem contexto não exigem.

## Consequências
- O agente recebe o contexto completo desde o 1º turno e depois de qualquer recomeço ou troca de sessão.
- O texto enviado ao agente pode mudar sem nova versão do Runner.
- Usuários com Runner antigo precisam atualizar para usar o contexto.

## Alternativas
- Injeção só no backend, dentro de `message` e `transcript`.
- Campo estruturado montado pelo Runner.
- Envio só no 1º turno.