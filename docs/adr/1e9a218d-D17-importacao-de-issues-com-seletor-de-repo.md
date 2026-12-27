# ADR: Importação de issues por repositório

## Contexto
As rotas `/projects/{id}/github/issues` e `/github/labels` leem o repositório do projeto. O PRD exige escolher o repositório antes de carregar labels e issues, e preservar repositório e issue no texto importado (RF-10).

## Decisão
- Parâmetro `repository_id`, obrigatório quando o projeto tem mais de um vínculo ativo e implícito quando tem um; precisa ser vínculo ativo do projeto.
- `GitHubIssueRead.repository`, com `owner/repo`.
- O modal mostra o seletor antes de labels e issues, e `formatIssueIdea` grava `owner/repo#N` e a URL.

## Consequências
- Um passo a mais em projetos multi-repo; clientes de projetos de um repositório não mudam.

## Alternativas
- Lista agregada de todos os repositórios: busca, paginação e labels misturadas.