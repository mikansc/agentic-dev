# US041 - Criar Repositório e Projeto a partir de Template

## 1. Identificação e Enquadramento
- **ID:** US041
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/templates`, aba **Criar projeto** com seletor **Destino: Novo projeto | Projeto existente**; atalho **Criar a partir de um template** no `ProjectForm`), API REST (`GET /api/v1/github/owners`, `GET /api/v1/github/repo-options`, `POST /api/v1/projects/from-template`, `POST /api/v1/projects/{project_id}/repositories/from-template`), MCP (`list_repo_templates`, `create_project_from_template`)
- **Casos de Uso Relacionados:** [UC039](../use-cases/UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md), [UC011](../use-cases/UC011%20-%20Criar%20Projeto%20Vinculado%20ao%20GitHub.md)

## 2. História de Usuário
> **Como** membro ou administrador da plataforma,
> **Quero** criar um repositório privado no GitHub a partir de um template e escolher como destino um projeto novo ou um projeto existente (com rótulo opcional), escolhendo o dono (minha conta pessoal ou uma organização) e preenchendo os parâmetros declarados,
> **Para que** cada repositório nasça com a estrutura de arquivos, branch, diretório de ADRs e comando de setup padronizados, sem criar o repositório manualmente, sem corromper o projeto existente em caso de falha e sem perder o trabalho quando uma etapa parcial falhar.

## 3. Contexto e Motivação
- O fluxo elimina a criação manual do repositório e do projeto em duas etapas, reaproveitando o catálogo global e aplicando os arquivos em um único commit atômico via Git Data API (D4, D5).
- Donos diferentes exigem credenciais diferentes: a conta pessoal usa o PAT do usuário (US042/UC040) e organizações usam o token do GitHub App; a UI unifica a escolha em um único seletor (D3).
- Falhas parciais (commit dos arquivos, renomeação de branch ou acesso do App) não podem descartar o repositório já criado; elas viram avisos acionáveis até o usuário abrir o projeto (RF-09, D4).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criar na conta pessoal usando o PAT
- **Dado** um usuário autenticado com PAT do GitHub configurado e um template selecionado,
- **Quando** escolhe a conta pessoal no `OwnerSelector`, informa o nome do repositório, o nome do projeto (opcional), descrição, `.gitignore`/licença opcionais e os parâmetros, e aciona **Criar projeto**,
- **Então** o backend cria o repositório privado via `POST /user/repos`, aplica os arquivos renderizados em um único commit (`chore: apply repository template`), cria o projeto com quadro Kanban padrão e 3 agentes padrão, e responde `201` com `{project, repository, warnings}`; sem avisos, a UI navega para o projeto.

### CA02 - Criar em uma organização usando o GitHub App
- **Dado** uma organização onde o App está instalado com permissão de criação,
- **Quando** o usuário a seleciona e submete a criação,
- **Então** o repositório é criado via `POST /orgs/{owner}/repos` com o token do App, o template é aplicado com a mesma credencial e o projeto é criado; organizações sem permissão aparecem desabilitadas com **Sem permissão de criação**.

### CA03 - Preservar o projeto e reportar falhas parciais
- **Dado** que o repositório foi criado, mas o commit dos arquivos, a renomeação da branch ou o acesso do App falham,
- **Quando** a operação termina,
- **Então** a resposta continua `201` com o projeto e o repositório criados e `warnings` estruturados (`template_files_commit_failed`, `branch_rename_failed`, `github_app_access_missing`), e a UI exibe **Projeto criado com avisos** com o botão **Abrir projeto** e, quando aplicável, o link para revisar a instalação do App.

### CA04 - Tratar conflito de repositório existente
- **Dado** um nome de repositório já usado pelo dono escolhido,
- **Quando** a criação é submetida,
- **Então** o backend responde `409 repo_already_exists`; a UI mantém o formulário preenchido e, quando `existing_repo` está visível, oferece **Vincular repositório existente** (criando apenas o projeto via `POST /api/v1/projects`); caso contrário, orienta escolher outro nome.

### CA05 - Criar por template via MCP
- **Dado** um assistente conectado com token `write`,
- **Quando** chama `list_repo_templates` e depois `create_project_from_template` com `repo_name`, `template` (nome ou UUID), `write_adrs` opcional (somente para projeto novo; recusado se combinado com `project_id`) e parâmetros (opcionalmente informando `project_id` e `alias` para um projeto existente),
- **Então** sem `project_id` a tool reutiliza `POST /api/v1/projects/from-template` e devolve `{project, repository, warnings, runner_setup}`; com `project_id`, reutiliza `POST /api/v1/projects/{project_id}/repositories/from-template` e devolve `{repository, github, warnings}`, sem expor o PAT pessoal do GitHub.

### CA06 - Criar e vincular repositório por template em projeto existente
- **Dado** um projeto já cadastrado (com um ou mais vínculos ativos),
- **Quando** o usuário seleciona **Destino: Projeto existente** em `/templates`, escolhe o projeto, informa o nome do repositório e opcionalmente **Rótulo** (`alias`), e aciona **Criar e vincular repositório**,
- **Então** o backend cria o repositório privado no GitHub, aplica os arquivos do template (interpolando `{{project_name}}` com o nome do projeto existente), vincula apenas esse repositório ao projeto herdando `project_defaults` somente no novo vínculo, preserva intactos os vínculos anteriores e os metadados do projeto, publica `PROJECT_UPDATED`, e redireciona para `/projects/{id}/settings` (ou exibe **Repositório criado e vinculado com avisos** quando houver avisos não fatais).

## 5. Regras e Restrições de Negócio
- **RN01:** O repositório é sempre privado e o template é resolvido por `template_id` **ou** `template_name` (nunca ambos); omitido, usa o embutido `"em branco"`.
- **RN02:** Dono pessoal (owner omitido ou igual ao login) usa PAT e exige `409 github_pat_required` quando ausente; organização usa o token do GitHub App e exige as permissões de Administração e Conteúdo (`403 github_app_permission_missing`).
- **RN03:** Os arquivos do template são gravados em um único commit atômico; nome de repositório, owner, parâmetros, projeto alvo (`404 not_found`), rótulo (`409 duplicate_alias`) e slug ativo (`409 duplicate_repository`) são pré-validados antes de chamar o GitHub.
- **RN04:** O novo vínculo em `project_repositories` herda `default_branch`, `worktree_setup_command` e `adr_dir` dos `project_defaults` do template, com override opcional no payload; `default_branch` e `adr_dir` não aceitam `null` explícito, enquanto `worktree_setup_command` aceita `null`. No destino a projeto existente, os padrões valem apenas para o novo vínculo e `write_adrs` não se aplica (a escolha pertence ao projeto existente).
- **RN05:** O projeto e o vínculo são persistidos quando a falha após a criação do repositório vira `warning` (`template_files_commit_failed`, `branch_rename_failed` ou `github_app_access_missing`), sem rollback do repositório remoto; exceção: `403 github_app_permission_missing` no commit dos arquivos ou qualquer falha antes do commit do vínculo desfaz a transação, mantém o projeto existente intacto e remove o repositório em best-effort (reportando `repository_leftover` se o `DELETE` falhar).

## 6. Cenários de Borda e Segurança
- **CB01 - PAT ausente ou recusado:** sem PAT configurado, a criação retorna `409 github_pat_required`; um PAT armazenado que o GitHub recusa não produz `422 github_pat_invalid` neste fluxo: a chamada ao GitHub falha e a criação é abortada sem registros (o GitHub 403 vira `403 github_pat_permission_missing`; um 401 de token inválido/revogado não é mapeado e retorna erro interno `500`). Em ambos os casos, a correção é refazer o cadastro em `/settings/tokens#github-pat` (UC040).
- **CB02 - Permissão do App ausente:** `403 github_app_permission_missing` informa as permissões necessárias e o `install_url`; nenhum projeto é criado.
- **CB03 - GitHub indisponível ou rate limit:** `503 github_unavailable` permite tentar novamente sem perder os valores preenchidos.
- **CB04 - Parâmetros inválidos:** Parâmetro desconhecido, obrigatório ausente, tipo incorreto ou opção fora do `select` retorna `422` antes de criar o repositório.
- **CB05 - Template inexistente:** É tratado como `422 validation_error` (não `404`), pois a chamada é uma instanciação, não uma consulta.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Criação ponta a ponta na conta pessoal e em organização, commit atômico do template, branch/ADR/setup herdados, avisos parciais visíveis, conflito `repo_already_exists` tratado e tools MCP funcionais.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/project_templates.py`, `backend/app/services/project_repositories.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/repo_templates.py`, `backend/app/schemas/repo_template.py`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/DestinationSelector.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`, `frontend/src/components/templates/CreationWarnings.tsx`, `frontend/src/components/templates/ExistingRepositoryConflict.tsx`, `frontend/src/components/projects/ProjectForm.tsx`, `mcp-server/agentic_mcp/tools/templates.py`.
- **Specs e ADRs Associados:** `docs/adr/1e9a218d-D16-templates-com-destino-projeto-novo-ou-ex.md`, `docs/adr/1e9a218d-D21-diagnosticos-com-codigos-de-erro-e-repos.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`, `docs/adr/449a84ee-D6-pagina-dedicada-templates-com-editor-hib.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
