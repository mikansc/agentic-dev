# Contrato: repositórios do GitHub

**Feature**: [../spec.md](../spec.md) | Research: R6, R7

Códigos comuns às rotas desta página:

| Código | Status | Quando |
|---|---|---|
| `github_authorization_required` | 409 | o usuário não tem autorização GitHub válida (refresh falhou, revogou o App, autenticou só por PAT e nunca logou de novo) |
| `github_unavailable` | 503 | GitHub fora, timeout, 5xx ou rate limit |

## `GET /api/v1/github/repositories`

Repositórios acessíveis ao usuário dentro das instalações do App.

```json
{
  "repositories": [
    {
      "full_name": "acme/demo",
      "html_url": "https://github.com/acme/demo",
      "default_branch": "main",
      "private": true,
      "owner": "acme"
    }
  ],
  "install_url": "https://github.com/apps/agentic-dev/installations/new",
  "truncated": false
}
```

Ordenado por `full_name`. No máximo 1.000 itens (`truncated: true` acima disso). Sem cache no servidor (o botão
"atualizar" do seletor precisa refletir uma instalação recém-feita).

## `POST /api/v1/projects` (alterado)

Body inalterado (`repo_url` continua no contrato, para API e MCP). Antes de criar, o servidor verifica o acesso
do usuário pelo GitHub:

| Resultado | Resposta |
|---|---|
| acesso | **201**; `repo_url` gravado é o `html_url` canônico do GitHub |
| sem acesso / não visível ao App | **403** `repo_access_denied` |
| sem autorização GitHub | **409** `github_authorization_required` |
| GitHub indisponível | **503** `github_unavailable` |

## `PATCH /api/v1/projects/{id}` (alterado)

Se o body troca `repo_url`, aplica a mesma verificação e os mesmos códigos. Outros campos, inalterados.

## `GET /api/v1/projects/{id}/repository-access` (novo)

```json
{"access": "granted"}
```

`access`: `granted` | `denied` | `unknown`. Nunca falha por causa do GitHub: indisponibilidade ou falta de
autorização → `unknown`. Cache em memória de 5 min por (usuário, repositório). Projeto inexistente → 404.
