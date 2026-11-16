# ADR: Token do runner como escopo de token pessoal

## Contexto
O runner deixa de usar o token por projeto (`runner_tokens`) e passa a usar um token do usuário, um por máquina, com o mesmo controle de expiração dos tokens MCP (ADR-0007). Revogar o token precisa desconectar o runner na hora (CA-06).

## Decisão
O token do runner é um `PersonalAccessToken` com o novo escopo `runner`. Ele só vale em `/ws/runners` e em `GET /api/v1/runner/whoami`; as rotas REST e o MCP o recusam, e o WebSocket recusa os escopos `read`/`write`. Revogar ou expirar o token fecha a conexão ativa com o código `1008`.

## Consequências
- A tela, o armazenamento por hash e a expiração são reaproveitados.
- Um token gravado no disco da máquina não dá acesso à API REST.
- O serviço de revogação passa a depender do `ConnectionManager`.

## Alternativas
- **Tabela dedicada de tokens de runner:** rejeitada por duplicar o mecanismo existente.
- **Reaproveitar tokens `write`:** rejeitada por excesso de privilégio.