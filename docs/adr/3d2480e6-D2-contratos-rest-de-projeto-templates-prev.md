# ADR: Contratos REST de configuração de ADRs no projeto e estado de publicação no épico

## Contexto
A escolha «Gravar ADRs nos repositórios» precisa estar disponível na criação manual de projeto (`POST /projects`), na criação de projeto novo a partir de template (`POST /projects/from-template`) e na edição de propriedades gerais (`PATCH /projects/{id}`), sem afetar templates em si nem vínculos adicionados a projetos existentes (`RF-03` a `RF-07`). Além disso, a janela de aprovação e a aba Tarefas precisam saber o modo efetivo do épico, quantas ADRs se aplicam a cada repositório, o estado do comentário no PR e ter uma rota dedicada para «Publicar de novo» (`RF-22`, `RF-23`, `RF-25`).

## Decisão
- Adicionar `write_adrs: bool = True` em `ProjectCreate` e `ProjectFromTemplateCreate`, `write_adrs: bool | None = None` (recusando `null` explícito com `422`) em `ProjectUpdate` e `write_adrs: bool` em `ProjectRead`.
- Manter `TemplateDefinition`, `TemplateProjectDefaults`, `ProjectRepositoryCreate`, `ProjectRepositoryUpdate` e `ProjectRepositoryFromTemplateCreate` sem `write_adrs`.
- Expor em `EpicRead` o booleano efetivo `write_adrs` (`epic.write_adrs` quando fixado, senão `project.write_adrs`) e estender `EpicRead.job_action` com `"comment_adrs"`.
- Expor em `EpicRepositoryRead` os campos `adr_count`, `adr_comment_status`, `adr_comment_error` e `adr_comment_url`.
- Criar `POST /api/v1/projects/{project_id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish`, exigindo `require_dispatch_access` e retornando `EpicRead`.

## Consequências
- Clientes existentes que omitem `write_adrs` continuam criando projetos com a opção ligada (`true`).
- Os fixtures compartilhados de templates (`contracts/repo-template-cases.json` e `templateDraft.ts`) permanecem intactos.
- A prévia de aprovação e a aba Tarefas obtêm todos os dados necessários do próprio `EpicRead`.

## Alternativas
- Reaproveitar `POST /epics/{epic_id}/prepare/retry` para republicar o comentário: `prepare/retry` exige `status == "prepare_failed"`, enquanto a falha do comentário mantém o épico em `executing` (`RF-21`).
- Incluir `write_adrs` em `TemplateProjectDefaults`: explicitamente fora de escopo no PRD.