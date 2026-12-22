# ADR: Vínculos de repositório do projeto

## Contexto
Hoje o repositório é um atributo do projeto (`projects.repo_url`, `default_branch`, `worktree_setup_command`, `adr_dir`). O épico Projetos Multi-Repositório exige uma lista editável de um ou mais repositórios por projeto, sem repositório principal e com configuração própria por repositório (RF-01). Exige também a conversão transparente dos projetos atuais (RF-06). Os runners em campo guardam worktrees, medições e pedidos de clone identificados pelo `project_id`.

## Decisão
- Nova tabela `project_repositories` (vínculo): `project_id`, `repo_url` canônica, `repo_slug`, `alias` opcional, `default_branch`, `worktree_setup_command`, `adr_dir`, `position`, `unlinked_at`, `unlinked_by_id`.
- Único (projeto, `repo_slug`); apelido único entre vínculos ativos; mínimo de um vínculo ativo garantido pelo serviço.
- `projects` perde os quatro campos.
- A migração `0049` cria um vínculo por projeto existente com o mesmo UUID do projeto.

## Consequências
- Cards, decisões, épicos, clones e consumo passam a referenciar o vínculo.
- Worktrees, medições e pedidos de clone já existentes nos runners continuam válidos sem migração em disco.
- Todo código que lia os campos do projeto passa a ler o vínculo.
- O downgrade restaura só o primeiro vínculo de cada projeto.

## Alternativas
- Coluna JSON em `projects`: sem integridade referencial nem unicidade parcial.
- Manter as colunas como repositório padrão: cria a hierarquia que o PRD exclui.
- UUID novo para o vínculo legado: perde as worktrees de cards em andamento.