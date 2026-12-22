# ADR: Contrato REST e MCP de projetos com lista de repositórios

## Contexto
O projeto deixa de ter um único repositório (D1). `ProjectRead`, `ProjectCreate` e `ProjectUpdate` expõem hoje `repo_url`, `default_branch`, `worktree_setup_command` e `adr_dir`. Esses campos são usados pelo frontend, pelo servidor MCP e por clientes externos do endpoint MCP remoto.

## Decisão
- `ProjectRead.repositories` (vínculos ativos) substitui os quatro campos, sem espelhos legados.
- `ProjectCreate` exige `repositories`: no mínimo um, sem repetição, com acesso validado por repositório. `ProjectUpdate` fica com nome e descrição.
- Rotas novas: `GET`/`POST /projects/{id}/repositories`, `PATCH`/`DELETE /projects/{id}/repositories/{repository_id}` e `POST /projects/{id}/repositories/from-template`.
- Evento `PROJECT_UPDATED` para os sockets do projeto quando os vínculos mudam.
- MCP: `create_project` com `repositories`, tools de repositório e leitura do projeto com a lista.
- Um item que mira um repositório pode omiti-lo quando o projeto tem um único vínculo ativo.

## Consequências
- Frontend e MCP mudam no mesmo release.
- Clientes externos precisam atualizar as chamadas; o README registra a mudança.
- Validação e erros passam a ser por repositório, com os códigos de D21.

## Alternativas
- Espelhos legados somente leitura: não há valor fiel quando há mais de um repositório.
- Aceitar o `repo_url` legado na criação: duas formas de contrato.
- PATCH aninhado de repositórios em `/projects/{id}`: semântica de diff e erros por item piores.