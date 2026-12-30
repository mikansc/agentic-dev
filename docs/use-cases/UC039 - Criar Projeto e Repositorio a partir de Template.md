# UC039 - Criar Projeto e Repositório a partir de Template

## 1. Visão Geral
- **ID:** UC039
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Criar um repositório privado no GitHub a partir de um template do catálogo para um **novo projeto** ou para um **projeto existente**, aplicando os arquivos renderizados em um único commit atômico, respeitando o dono escolhido (conta pessoal via PAT ou organização via GitHub App), mantendo o projeto intacto em falhas pré-commit e reportando falhas parciais como avisos sem perder o vínculo.
- **Superfícies de Acesso:** Interface Web (`/templates`, aba **Criar projeto** com seletor **Destino: Novo projeto | Projeto existente**; atalho **Criar a partir de um template** no `ProjectForm`), API REST (`GET /api/v1/github/owners`, `GET /api/v1/github/repo-options`, `POST /api/v1/projects/from-template`, `POST /api/v1/projects/{project_id}/repositories/from-template`), MCP (`list_repo_templates`, `create_project_from_template`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** GitHub (repositórios, Git Data API, organizações e instalações do GitHub App), `user_github_pats` (PAT pessoal), serviço de projetos (quadro Kanban e agentes padrão).
- **Pré-condições de Permissão:**
  - Sessão web autenticada ou token pessoal com escopo `write` (REST/MCP).
  - Dono pessoal: exige PAT do GitHub cadastrado e válido (UC040); sua ausência retorna `409 github_pat_required`.
  - Organização: exige instalação do GitHub App com permissão de criar repositórios (`Administration: Read & Write` e `Contents: Read & Write`); a ausência retorna `403 github_app_permission_missing`.
  - O PAT pessoal nunca é exposto ao MCP; as tools não leem nem gerenciam o token (D2, D7).

## 3. Pré-condições
- Usuário autenticado.
- Catálogo de templates disponível; na ausência de escolha explícita, o template embutido `"em branco"` é usado.
- Nome de repositório válido e ainda não utilizado pelo dono escolhido.
- Autorização GitHub válida para listar organizações (quando o dono for uma organização) e PAT configurado (quando o dono for a conta pessoal).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Repositório privado criado no GitHub com `auto_init: true`, `.gitignore` e licença opcionais.
  - Arquivos do template renderizados e gravados em **um único commit atômico** via Git Data API, com mensagem `chore: apply repository template`.
  - Branch padrão ajustada para `project_defaults.default_branch` quando diferente da branch inicial (renomeação best-effort).
  - **Destino Novo projeto:** projeto persistido em `projects` e primeiro vínculo ativo persistido em `project_repositories` (`repo_url`, `repo_slug`, `default_branch`, `worktree_setup_command`, `adr_dir`, `position = 0`); quadro Kanban padrão (`is_default = true`, 6 colunas, `auto_advance` herdado de `app_settings`) e os 3 agentes/pipelines padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`) criados na mesma transação. Resposta `201 Created` (`ProjectFromTemplateRead`) com `{project, repository, warnings}`; sem avisos, a UI navega para o quadro do projeto (`/projects/{id}/board`).
  - **Destino Projeto existente:** novo vínculo ativo persistido em `project_repositories` (`repo_url`, `repo_slug`, `alias`, `default_branch`, `worktree_setup_command`, `adr_dir`, `position`) no projeto alvo, sem alterar os demais vínculos nem metadados (`name`, `description`) do projeto; evento WS `PROJECT_UPDATED` publicado para o projeto. Resposta `201 Created` (`ProjectRepositoryFromTemplateRead`) com `{repository, github, warnings}`; sem avisos, a UI navega para `/projects/{id}/settings`.
- **Em caso de falha:**
  - Se a criação do repositório falhar ou ocorrer erro antes do commit do vínculo/projeto, nenhum registro parcial é persistido; quando o repositório já foi criado no GitHub, a compensação tenta removê-lo em best-effort (reportando `repository_leftover` se o `DELETE` falhar, ex.: PAT classic sem escopo `delete_repo`).
  - Se o repositório já existir, a operação é abortada com `409 repo_already_exists` e nenhum projeto ou vínculo é criado.
  - O projeto e o vínculo são persistidos quando a falha após a criação do repositório gera apenas `warnings` (`template_files_commit_failed`, `branch_rename_failed` ou `github_app_access_missing`); não há rollback do repositório remoto (D4, RF-09).
  - Falhas de permissão do App durante o commit dos arquivos (`403 github_app_permission_missing`) abortam antes do registro: a transação é desfeita e o repositório criado é removido em best-effort (RF-08, D22).

## 5. Fluxo Principal
1. O usuário abre **Templates** pela navegação do shell, pela paleta de comandos ou pelo atalho **Criar a partir de um template** no `ProjectForm`; o rascunho do formulário é preservado ao navegar (D10).
2. Na aba **Criar projeto**, o frontend consulta `GET /api/v1/repo-templates` e `GET /api/v1/github/owners`; a lista de donos traz a conta pessoal (com status `pat_configured`) e as organizações onde o App está instalado, além de `install_url` e `github_authorization_required`.
3. O usuário escolhe o template no `TemplateCatalog` (o embutido `"em branco"` é o padrão), o **Destino** no `DestinationSelector` (**Novo projeto** por padrão, ou **Projeto existente** com seleção do projeto em `GET /api/v1/projects` carregado sob demanda) e o dono no `OwnerSelector` (conta pessoal ou organização).
4. O usuário preenche o nome do repositório, o nome do projeto e o switch **Gravar ADRs nos repositórios** (`write_adrs`, padrão `true`, no modo **Novo projeto**) ou **Rótulo** (`alias` opcional, até 200 caracteres, no modo **Projeto existente** — `write_adrs` não se aplica porque pertence ao projeto existente), a descrição, `.gitignore` e licença opcionais, e os parâmetros declarados pelo template; o frontend consulta `GET /api/v1/github/repo-options` para popular `.gitignore` e licenças.
5. O frontend valida os campos obrigatórios (incluindo o projeto selecionado no modo **Projeto existente**), o nome do repositório (`[A-Za-z0-9_.-]`, sem `.`/`..`) e os parâmetros obrigatórios, e envia `POST /api/v1/projects/from-template` (modo **Novo projeto**) ou `POST /api/v1/projects/{project_id}/repositories/from-template` (modo **Projeto existente**). A UI web não envia `project_defaults` e herda os padrões do template; o backend aceita `project_defaults` opcional como override para chamadas de API.
6. O backend pré-valida projeto existente (`404 not_found`), template (`422`), parâmetros (`422`), `alias` livre (`409 duplicate_alias`) e `repo_slug` não ativo no projeto (`409 duplicate_repository`) antes de chamar o GitHub; em seguida renderiza `files` e `project_defaults` com `{{repo_name}}`, `{{owner}}`, `{{project_name}}` (no modo existente, o `name` do projeto alvo), `{{description}}`, `{{default_branch}}` e os parâmetros declarados.
7. O backend roteia a criação pelo dono: conta pessoal (owner omitido ou igual ao login do usuário) usa o PAT em `POST /user/repos`; organização usa o token user-to-server do GitHub App em `POST /orgs/{owner}/repos`.
8. O backend aplica a branch padrão e grava todos os arquivos do template em um único commit pela Git Data API (`ref -> commit -> tree(base_tree) -> commit -> update ref`). Como o `auto_init` publica a branch alguns segundos depois da criação, a leitura da branch é repetida por cerca de 10 s com intervalos crescentes (`REF_RETRY_DELAYS_SECONDS` em `backend/app/services/github_client.py`).
9. Dentro da mesma fronteira de compensação de `provision_repository`, o backend executa a etapa de registro parametrizada: cria o projeto + primeiro vínculo (modo novo) ou adiciona/reativa o vínculo em `project_repositories` no projeto existente (aplicando `project_defaults` somente ao novo vínculo). Em seguida verifica o acesso do App ao repositório e pré-aquece o cache de acesso quando concedido.
10. No modo **Novo projeto**, responde `201 Created` com `{project, repository, warnings}`; sem avisos, o frontend navega para `/projects/{id}/board`, e com avisos exibe **Projeto criado com avisos** até **Abrir projeto**. No modo **Projeto existente**, publica `PROJECT_UPDATED` e responde `201 Created` com `{repository, github, warnings}`; sem avisos, o frontend invalida os caches do projeto e navega para `/projects/{id}/settings`, e com avisos exibe **Repositório criado e vinculado com avisos** até **Abrir projeto**.

## 6. Fluxos Alternativos
- **FA01 - Dono é uma organização:**
  1. O usuário seleciona uma organização no `OwnerSelector`; organizações sem permissão de criação aparecem desabilitadas com o selo **Sem permissão de criação**.
  2. O backend usa o token do GitHub App para criar o repositório em `POST /orgs/{owner}/repos` e aplica o template com o mesmo token.
  3. Se o App não enxergar o repositório recém-criado, o projeto é mantido e a resposta inclui o aviso `github_app_access_missing` com `install_url` para revisar a instalação.
- **FA02 - Template padrão "em branco":**
  1. Sem seleção explícita, o backend resolve o template embutido `"em branco"` e usa seus arquivos base (`README.md`, `AGENTS.md`, `.agents/rules/graphify.md`, `.agents/rules/rtk.md`) e `project_defaults` (`default_branch = main`, `adr_dir = docs/adr`).
- **FA03 - Falha parcial após a criação do repositório:**
  1. Se o commit dos arquivos falhar por indisponibilidade do GitHub, ou se a branch ainda não existir depois da espera pelo `auto_init` (`404`/`409`, inclusive em organização), a resposta `201` inclui `template_files_commit_failed` com o detalhe do erro e o repositório é mantido. Em organização, a leitura da branch só vira `403 github_app_permission_missing` quando o GitHub responde `403`; nas chamadas seguintes do commit, `403`/`404` continuam virando esse erro.
  2. Se a renomeação da branch falhar, a resposta inclui `branch_rename_failed` e o projeto mantém a branch inicial do repositório.
  3. A UI mantém os avisos visíveis (`CreationWarnings`) até o usuário abrir o projeto.
- **FA04 - Conflito com repositório existente:**
  1. Em `409 repo_already_exists`, a UI mantém o formulário preenchido e exibe **Já existe um repositório com esse nome**.
  2. Quando o token consegue ver o repositório, a resposta traz `existing_repo` e a UI oferece **Vincular repositório existente**, que cria apenas o projeto via `POST /api/v1/projects` (no modo **Novo projeto**) ou vincula via `POST /api/v1/projects/{project_id}/repositories` (no modo **Projeto existente**, usando o rótulo informado); caso contrário, orienta escolher outro nome.
- **FA05 - Criação via MCP:**
  1. O assistente chama `list_repo_templates` para descobrir nomes, IDs, parâmetros e `project_defaults`.
  2. Em seguida chama `create_project_from_template` com `repo_name`, `template` (nome ou UUID), `owner`, `project_name` e `write_adrs` opcional (para projeto novo; omitido, o backend aplica `true`) ou `project_id` e `alias` opcional (para projeto existente — informar `write_adrs` junto com `project_id` é recusado antes de chamar a API), `description`, `gitignore_template`, `license_template` e `parameters`.
  3. Sem `project_id`, devolve `{project, repository, warnings, runner_setup}`; com `project_id`, delega a `POST /api/v1/projects/{project_id}/repositories/from-template` e devolve `{repository, github, warnings}`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Projeto alvo inexistente ao usar `POST /api/v1/projects/{project_id}/repositories/from-template` | Aborta antes de chamar o GitHub; nenhum repositório é criado (`backend/app/services/project_templates.py:121`). |
| `409 duplicate_alias` | Rótulo (`alias`) já em uso por outro vínculo ativo do projeto (comparação case-insensitive) | Aborta antes de chamar o GitHub (ou desfaz o repositório na compensação em concorrência) sem alterar o projeto (`backend/app/services/project_repositories.py:107`). |
| `409 duplicate_repository` | Repositório (`repo_slug`) já vinculado ativo no projeto de destino | Aborta antes de chamar o GitHub (ou compensa em concorrência) sem alterar vínculos existentes (`backend/app/services/project_repositories.py:116`). |
| `409 repo_already_exists` | O dono já possui repositório com o nome informado | Aborta sem criar projeto nem vínculo; inclui `existing_repo` quando o token consegue vê-lo. |
| `409 github_pat_required` | Dono pessoal sem PAT configurado | Retorna "Configure um token pessoal do GitHub para criar repositórios na sua conta"; a UI oferece **Configurar token pessoal**. |
| `403 github_pat_permission_missing` | PAT sem permissão para criar repositório ou gravar arquivos | Retorna orientação sobre escopos (`repo` / `delete_repo`); nenhum projeto ou vínculo é criado (`backend/app/services/errors.py:316`, `backend/app/services/github_client.py:471`). |
| `403 github_app_permission_missing` | Instalação do App sem permissão de criar repositórios ou gravar arquivos | Retorna `install_url` para revisar as permissões; nenhum projeto ou vínculo é criado. |
| `200` com `github_authorization_required=true` | Autorização OAuth do GitHub ausente ou revogada ao listar donos | `GET /api/v1/github/owners` não falha: devolve a conta pessoal e o flag `github_authorization_required=true` para a UI solicitar reautorização. |
| `409 github_authorization_required` | Criação em organização sem autorização OAuth válida | Solicita reautorização (`GitHubReauthorize`); nenhum repositório, projeto ou vínculo é criado. |
| `422 validation_error` | Template inexistente, `template_id` e `template_name` simultâneos, `project_name` enviado na rota de projeto existente, `default_branch` ou `adr_dir` nulos em `project_defaults`, parâmetro desconhecido/obrigatório ausente, tipo/opção inválido, `repo_name` ou `owner` fora do padrão | Rejeita o payload sem criar repositório, projeto nem vínculo; erros por campo em `loc`/`msg` (`backend/app/schemas/repo_template.py:276`). |
| `503 github_unavailable` | Falha, rate limit ou indisponibilidade da API do GitHub | Informa indisponibilidade temporária; a UI permite tentar novamente sem perder o formulário. |
| `500 provisioning_failed` | Falha interna no registro do projeto/vínculo quando a remoção compensatória no GitHub também falha | Encapsula o erro com `repository_leftover` nomeando o repositório deixado no GitHub (`backend/app/services/repo_provisioning.py:200`); projeto existente permanece intacto. |
| `201` com `warnings` | Falha parcial após criar o repositório (`template_files_commit_failed`, `branch_rename_failed`, `github_app_access_missing`) | Projeto e vínculo permanecem criados; a UI exibe **Projeto criado com avisos** ou **Repositório criado e vinculado com avisos** antes do redirect. |

## 8. Regras de Negócio
- **RN01:** O repositório é sempre criado **privado** (`private = true`).
- **RN02:** O dono decide a credencial: `owner` omitido ou igual ao `github_login` do usuário usa o PAT pessoal em `POST /user/repos`; qualquer outro `owner` é tratado como organização e usa o token do GitHub App em `POST /orgs/{owner}/repos` (D3).
- **RN03:** Todos os arquivos do template são gravados em um único commit atômico via Git Data API; falhas intermediárias não deixam o repositório com arquivos parcialmente aplicados (D4).
- **RN04:** A branch padrão final é `project_defaults.default_branch`, sobreponível por `project_defaults` no payload (`default_branch` e `adr_dir` não aceitam `null` explícito; `worktree_setup_command` aceita `null`); se a renomeação falhar, o vínculo é criado com a branch inicial e o aviso `branch_rename_failed`. No destino a projeto existente, `project_defaults` aplica-se somente ao novo vínculo em `project_repositories`, mantendo os vínculos existentes e metadados do projeto inalterados.
- **RN05:** O projeto/vínculo é persistido quando a falha após a criação do repositório vira `warning` (`template_files_commit_failed`, `branch_rename_failed` ou `github_app_access_missing`); exceção: `403 github_app_permission_missing` no commit dos arquivos ou qualquer erro antes do commit do vínculo desfaz a transação e remove o repositório em best-effort (RF-08, RF-09, D22).
- **RN06:** O template é resolvido por `template_id` **ou** `template_name`, nunca ambos; ausência de ambos usa o embutido `"em branco"`. Template inexistente é `422 validation_error`, não `404`.
- **RN07:** Parâmetros desconhecidos, obrigatórios ausentes, valores de tipo incorreto ou fora das opções de um `select` são recusados com `422` antes de qualquer chamada ao GitHub.
- **RN08:** O `repo_name` segue as regras do GitHub (`[A-Za-z0-9_.-]`, até 100 caracteres) e o `owner` precisa ser um login válido (`[A-Za-z0-9-]`, até 100 caracteres).
- **RN09:** O PAT pessoal é write-only, nunca retornado e nunca exposto ao MCP; o provisionamento apenas o recupera decifrado para a chamada ao GitHub (D2).
- **RN10:** O projeto criado por template recebe o mesmo tratamento de `POST /api/v1/projects`: quadro Kanban padrão com 6 colunas e 3 agentes/pipelines padrão (UC011), com o primeiro vínculo em `project_repositories`. No destino a projeto existente, apenas o novo vínculo é criado em `project_repositories`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/from-template`, `POST /api/v1/projects/{project_id}/repositories/from-template`, `GET /api/v1/github/owners`, `GET /api/v1/github/repo-options`, `GET /api/v1/repo-templates`, WS `PROJECT_UPDATED`, MCP `list_repo_templates`, MCP `create_project_from_template`.
- **Modelos / Tabelas Principais:** `repo_templates`, `user_github_pats`, `projects`, `project_repositories`, `kanban_boards`, `board_columns`, `agents`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/api/v1/github_pat.py`, `backend/app/services/project_templates.py`, `backend/app/services/project_repositories.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/repo_templates.py`, `backend/app/services/repo_access.py`, `backend/app/services/projects.py`, `backend/app/services/errors.py`, `backend/app/services/github_client.py`, `backend/app/schemas/repo_template.py`, `backend/app/schemas/github.py`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/DestinationSelector.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`, `frontend/src/components/templates/RepositoryFields.tsx`, `frontend/src/components/templates/CreationWarnings.tsx`, `frontend/src/components/templates/ExistingRepositoryConflict.tsx`, `frontend/src/components/projects/ProjectForm.tsx`, `mcp-server/agentic_mcp/tools/templates.py`.
- **Specs e ADRs Relacionados:** `docs/adr/1e9a218d-D16-templates-com-destino-projeto-novo-ou-ex.md`, `docs/adr/1e9a218d-D21-diagnosticos-com-codigos-de-erro-e-repos.md`, `docs/adr/449a84ee-D2-tabela-dedicada-user-github-pats-rota-se.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`, `docs/adr/449a84ee-D6-pagina-dedicada-templates-com-editor-hib.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
