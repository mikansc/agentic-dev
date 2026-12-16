# ADR: Listagem unificada de donos e roteamento híbrido App vs PAT

## Contexto
A UI precisa apresentar um seletor unificado com a conta pessoal e as organizações instaladas no GitHub App (`RF-05`), e o backend deve usar o GitHub App para organizações e o PAT pessoal para a conta pessoal (`RF-06`), tratando permissões ausentes do App de forma acionável (`RNF-02`).

## Decisão
Enriquecer a leitura de `GET /user/installations` em `GitHubClient` e expor `GET /api/v1/github/owners` agregando a conta pessoal (`CurrentUser` + status em `user_github_pats`) e as instalações de organizações, além de `install_url`. No provisionamento, rotear `owner` ausente ou igual ao `github_login` do usuário para `POST /user/repos` (PAT) e organizações para `POST /orgs/{owner}/repos` (App), traduzindo `403`/`404` em erros de domínio acionáveis.

## Consequências
- **Positivas**: Lista rápida (uma única chamada paginada a `/user/installations`, sem listar todos os repositórios); inclui organizações ainda vazias; contrato simples para UI e MCP.
- **Negativas**: Requer que o usuário possua autorização GitHub ativa para listar organizações (em caso de `GitHubAuthorizationRequiredError`, a UI oferece o componente existente `GitHubReauthorize` mantendo a conta pessoal visível quando aplicável).