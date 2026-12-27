# ADR: Protocolo do Runner v16 com repositório como chave

## Contexto
O protocolo v15 identifica clone, worktrees (`<home>/worktrees/<project_id>`), medições e pedidos de clone pelo `project_id`, e há runners v14/v15 em uso. Com vários repositórios por projeto, a unidade isolada de execução passa a ser o repositório do card (RF-19). Só o planejamento precisa de vários repositórios juntos.

## Decisão
- `RUNNER_PROTOCOL_VERSION = 16`, mínimo 14.
- Mensagens de escopo de repositório levam `repository_id`. O Runner v16 usa esse id como chave para clone, `JobWorktrees`, travas, marcadores, medições e jobs ativos (`<home>/worktrees/<repository_id>`), com a trava de git por pasta de clone.
- O vínculo legado tem o UUID do projeto (D1), então os caminhos em disco não mudam.
- Para runners v14/v15, o backend manda no campo `project_id` o valor do `repository_id` e lê o `project_id` recebido como repositório. Esses runners continuam rodando cards e preparações por repositório.
- Jobs multi-repo (planejamento e geração de projetos multi-repo) exigem v16. Sem máquina v16 online, o disparo falha com `runner_outdated`.
- Backend: `RunnerConnection.repositories`, `ActiveJob.repository_ids` e escolha de máquina pelo conjunto de repositórios exigido.

## Consequências
- Os runners podem ser atualizados aos poucos; projetos de um repositório não percebem a mudança.
- A camada de protocolo do backend mantém duas leituras de `project_id`, cobertas por testes v15 e v16.
- O planejamento multi-repo depende de runner atualizado, com diagnóstico explícito.

## Alternativas
- Subpasta por repositório dentro do projeto: exige migrar pastas de cards em andamento.
- Chave global pelo slug: acopla projetos que compartilham clone.
- Exigir v16 de todos: atualização forçada e simultânea.