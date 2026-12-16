# ADR: Persistência isolada, fronteira session-only e validação do PAT pessoal do GitHub

## Contexto
Usuários precisam armazenar um Personal Access Token do GitHub para criar repositórios na conta pessoal (`RF-04`, `US-03`) com garantia de cifra em repouso e ausência total de exposição em respostas, erros `422`, logs ou MCP (`RNF-01`).

## Decisão
Criar a tabela dedicada `user_github_pats` (cifrada com Fernet via `app.core.crypto`), desacoplada do ciclo de vida de `github_authorizations`. Restringir `/api/v1/me/github-pat` a sessão por cookie em `AuthMiddleware`, redigir erros `422` em `main.py`, limpar o PAT em `users.deactivate()` e validar no `PUT` via `GET /user` (suportando Classic com checagem de `X-OAuth-Scopes: repo` e Fine-grained com validação de identidade + feedback acionável em `403`).

## Consequências
- **Positivas**: Ciclo de vida independente do OAuth do App; clientes MCP/tokens `agd_pat_` nunca manipulam nem vazam o PAT; compatível com Classic e Fine-grained.
- **Negativas**: Permissões insuficientes em PAT Fine-grained só são detectadas na tentativa de criação do repositório, exigindo tratamento claro de `403`.

## Alternativas
- **Coluna em `github_authorizations`**: Mais simples no schema, mas acoplaria a exclusão do PAT a qualquer erro de refresh do GitHub App.
- **Suportar apenas PAT Classic**: Permite validar escopo `repo` antecipadamente, mas impede o uso por desenvolvedores/empresas que adotam Fine-grained PATs.