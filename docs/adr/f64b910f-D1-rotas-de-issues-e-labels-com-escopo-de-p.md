# ADR: Rotas de issues e labels com escopo de projeto

## Contexto

O Discover precisa ler issues e labels do repositório do projeto com o acesso de cada pessoa, sem runner online e sem expor tokens.

## Decisão

Expor `GET /api/v1/projects/{project_id}/github/issues` e `GET /api/v1/projects/{project_id}/github/labels`. O repositório vem de `project.repo_url`, e o token vem de `github_auth.call_as`.

## Consequências

O cliente não escolhe o repositório. Falhas de autorização reaproveitam `github_authorization_required`. As rotas de GitHub passam a existir em dois routers.

## Alternativas

- Rota em `/github` recebendo o repositório como parâmetro: permite consultar repositórios fora do projeto.
- Consulta pelo runner com `gh`: exige runner online e usa a identidade da máquina, não a do usuário.