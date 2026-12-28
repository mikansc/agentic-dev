# US013 - Editar Propriedades do Projeto e Tratar Repositório Sem Acesso

## 1. Identificação e Enquadramento
- **ID:** US013
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings`, seção **Repositórios** em `ProjectSettingsForm`, cabeçalho do projeto `ProjectLayout`), API REST (`GET/PATCH /api/v1/projects/{project_id}`, `GET/POST /api/v1/projects/{project_id}/repositories`, `PATCH/DELETE /api/v1/projects/{project_id}/repositories/{repository_id}`, `GET /api/v1/projects/{project_id}/repository-access`), MCP (`get_project`, `update_project`, `list_project_repositories`, `add_project_repository`, `update_project_repository`, `unlink_project_repository`)
- **Casos de Uso Relacionados:** [UC012](../use-cases/UC012%20-%20Configurar%20Propriedades%20Gerais%20e%20Pipelines%20de%20Estagio%20do%20Projeto.md)

## 2. História de Usuário
> **Como** membro operando um projeto,
> **Quero** atualizar nome e descrição, gerenciar os vínculos de repositório (adicionar, editar rótulo, branch base, setup e ADRs, desvincular com segurança e reativar) e saber quando minha conta não tem acesso a algum repositório vinculado,
> **Para que** o projeto reflita vários repositórios com configurações próprias e a equipe identifique rapidamente problemas de permissão no GitHub sem bloquear o restante da navegação.

## 3. Contexto e Motivação
- Projetos podem ter um ou mais repositórios vinculados; cada vínculo em `project_repositories` tem rótulo opcional (`alias`, único ativo sem diferenciar maiúsculas), branch base (`default_branch`), comando de preparação de worktree (`worktree_setup_command`) e diretório de ADRs (`adr_dir`, padrão `docs/adr`) (`specs/006`, `specs/008`, `specs/012` US5, `specs/028`).
- Como projetos existentes não possuem ACL isolada na instância, membros podem abrir um projeto cujo repositório privado ainda não foi liberado para sua conta GitHub.
- Desvincular um repositório é lógico e reversível, preservando histórico; porém precisa proteger o trabalho ativo e impedir que o projeto fique sem nenhum vínculo.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Edição das propriedades gerais na aba Geral
- **Dado** um usuário autenticado em **Propriedades → Geral** (`/projects/:id/settings`),
- **Quando** altera nome (1–200 chars), descrição ou o switch **Gravar ADRs nos repositórios** (`write_adrs`) e clica em **Salvar**,
- **Então** `PATCH /api/v1/projects/{project_id}` valida e persiste `name`, `description` e `write_adrs` em `projects` (emitindo `project_write_adrs_changed` e `PROJECT_UPDATED` quando `write_adrs` muda), refletindo no cabeçalho e sem alterar épicos já aprovados; campos de repositório são rejeitados nesse endpoint.

### CA02 - Gestão de vínculos na seção Repositórios
- **Dado** um projeto com um ou mais vínculos ativos,
- **Quando** o usuário usa **Adicionar repositório**, **Editar** ou **Desvincular** na seção **Repositórios**,
- **Então**:
  - **Adicionar** escolhe um repositório via `RepoPicker` em seleção única, com rótulo opcional, branch base, setup e ADR, envia `POST /api/v1/projects/{project_id}/repositories` e valida acesso ao novo repositório via GitHub App (`403 repo_access_denied` sem acesso; `409 duplicate_repository` se slug já ativo). O mesmo slug de um vínculo desvinculado reativa o registro existente com o mesmo id/posição/histórico.
  - **Editar** mostra a URL do repositório somente leitura (imutável) e envia `PATCH /api/v1/projects/{project_id}/repositories/{repository_id}` com apenas `alias`, `default_branch`, `worktree_setup_command` e `adr_dir`; alias repetido entre vínculos ativos retorna `409 duplicate_alias`; campos inválidos retornam `422 validation_error` e a UI associa o erro ao campo, limpa o erro ao editar e permite tentar novamente.
  - **Desvincular** pede confirmação nomeando o vínculo e envia `DELETE /api/v1/projects/{project_id}/repositories/{repository_id}`; o sucesso (`204`) remove o vínculo da lista/caches e registra desvinculação lógica (`unlinked_at`, `unlinked_by_id`), mantendo rótulo, configuração e histórico.
- **Então** toda mutação bem-sucedida publica WS `PROJECT_UPDATED` (`{ type: "PROJECT_UPDATED", project_id }`), e a tela atualiza os caches de projeto, lista de projetos e acesso.

### CA03 - Aviso não bloqueante para repositório sem acesso
- **Dado** um usuário abrindo qualquer seção de um projeto cujo algum vínculo ativo não é acessível via GitHub App da sua conta,
- **Quando** `ProjectLayout` verifica `GET /api/v1/projects/{project_id}/repository-access`,
- **Então** a resposta traz `access` agregado (`denied` > `unknown` > `granted`) e `repositories` com `repo_url`, `label` e `access` por vínculo; `ProjectLayout` exibe aviso claro nomeando exatamente os repositórios negados (`Você não tem acesso no GitHub a: ...`), permitindo consultar informações do projeto normalmente e bloqueando qualquer disparo manual sem permissão (`403 repo_access_denied` com `repositories`, auditoria `DISPATCH_ACCESS_DENIED` e log `dispatch_access_denied`, mapeado por `dispatchErrorMessage` nas superfícies de disparo). `unknown` não bloqueia e `github_authorization_required` continua exigindo reautorização.

### CA04 - Desvincular com segurança
- **Dado** um usuário tentando desvincular um vínculo,
- **Quando** é o último vínculo ativo, existem cards não arquivados ou épicos não concluídos/arquivados no projeto, ou o vínculo já está desvinculado,
- **Então** o backend responde, respectivamente, `409 last_repository`, `409 repository_unlink_blocked` com `blockers.cards` (`card_id`, `key`) e `blockers.epics` (`epic_id`, `title`), ou `409 repository_unlinked`; o diálogo de confirmação lista cards e épicos bloqueadores e oferece **Tentar novamente**, sem alterar o vínculo.

### CA05 - Vínculo desvinculado somente leitura e reativação
- **Dado** um vínculo já desvinculado,
- **Quando** um cliente tenta editá-lo ou desvinculá-lo novamente,
- **Então** recebe `409 repository_unlinked`, mantendo o registro somente leitura; incluindo de novo o mesmo repositório (`POST /projects/{id}/repositories`, ou `add_project_repository` no MCP) com rótulo compatível, o vínculo é reativado preservando id, posição e histórico, com os campos editáveis atualizados.

## 5. Regras e Restrições de Negócio
- **RN01:** `adr_dir` deve ser estritamente um caminho relativo do repositório, proibindo caminho absoluto, `..`, `\` ou `~` (padrão `docs/adr`), e permanece obrigatório e preservado mesmo quando `projects.write_adrs` está desligado.
- **RN02:** Alterar `worktree_setup_command` de um vínculo sinaliza reexecução do comando de setup (timeout 30 min, com `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO`) nas worktrees no próximo job; enquanto a execução por repositório não existe, o runner usa o primeiro vínculo ativo para branch base, setup e ADRs.
- **RN03:** Na UI, a URL do repositório é imutável e exibida somente leitura com atalho para abrir no GitHub; para trocar de repositório é preciso desvincular e incluir outro.
- **RN04:** Rótulos ativos são únicos por projeto sem diferenciar maiúsculas; em branco, o vínculo usa `owner/repo` como `label`. O índice único parcial cobre `(project_id, lower(alias))` apenas quando `unlinked_at IS NULL AND alias IS NOT NULL`.
- **RN05:** Desvincular nunca apaga o registro; preserva `label`, configuração e histórico e remove o vínculo apenas das leituras ativas (`GET /projects/{id}/repositories` e `ProjectRead.repositories`). O último vínculo ativo não pode ser removido.
- **RN06:** O bloqueio de desvinculação é conservador e considera o projeto inteiro (todos os cards não arquivados e épicos não arquivados com status diferente de `COMPLETED`), pois cards e épicos ainda não guardam repositório próprio.

## 6. Cenários de Borda e Segurança
- **CB01 - Prevenção de path traversal em `adr_dir`:** Valores como `/etc`, `../fora`, `~` ou `default_branch` vazio retornam `422 validation_error` específico no campo.
- **CB02 - Falha no comando de setup:** Se `worktree_setup_command` retornar erro ou exceder 30 min em um job, o job falha imediatamente sem invocar agentes.
- **CB03 - Campo repositório em `PATCH /projects/{id}`:** Enviar `repo_url`, `default_branch`, `adr_dir` ou `worktree_setup_command` em `ProjectUpdate` retorna `422` (campo extra proibido); `update_project` no MCP também não aceita esses campos.
- **CB04 - Desvinculação concorrente/repetida:** Uma segunda tentativa sobre o vínculo já desvinculado retorna `409 repository_unlinked`; o vínculo nunca é apagado fisicamente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Edição geral de nome/descrição, seção **Repositórios** com listar/adicionar/editar/desvincular, validação de alias único, URL imutável, erros `422`/`409` com bloqueios exibidos, reativação do mesmo slug, verificação de acesso agregada em `ProjectLayout` e suporte completo REST/MCP.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/services/projects.py`, `backend/app/services/project_repositories.py`, `backend/app/services/errors.py`, `backend/app/schemas/project.py`, `backend/app/models/project.py`, `backend/app/models/project_repository.py`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/components/projects/ProjectSettingsForm.tsx`, `frontend/src/components/projects/ProjectRepositories.tsx`, `frontend/src/components/projects/repositoryErrors.ts`, `frontend/src/services/projectRepositories.ts`.
- **Specs e ADRs Associados:** `specs/006-project-settings-page/spec.md`, `specs/008-header-project-description/spec.md`, `specs/012-github-login/spec.md`, `specs/028-runner-worktree-jobs/spec.md`.
