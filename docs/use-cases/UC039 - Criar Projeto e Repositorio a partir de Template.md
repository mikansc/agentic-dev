# UC039 - Criar Projeto e Repositório a partir de Template

## 1. Visão Geral
- **ID:** UC039
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Criar um repositório privado no GitHub a partir de um template do catálogo e cadastrar automaticamente o projeto correspondente, aplicando os arquivos renderizados em um único commit atômico, respeitando o dono escolhido (conta pessoal via PAT ou organização via GitHub App) e reportando falhas parciais como avisos sem perder o projeto.
- **Superfícies de Acesso:** Interface Web (`/templates`, aba **Criar projeto**; atalho **Criar a partir de um template** no `ProjectForm`), API REST (`GET /api/v1/github/owners`, `GET /api/v1/github/repo-options`, `POST /api/v1/projects/from-template`), MCP (`list_repo_templates`, `create_project_from_template`).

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
  - Projeto persistido em `projects` com `repo_url` canônica, `default_branch`, `worktree_setup_command` e `adr_dir` derivados do template e dos overrides enviados.
  - Quadro Kanban padrão (`is_default = true`, 6 colunas, `auto_advance` herdado de `app_settings`) e os 3 agentes/pipelines padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`) criados na mesma transação do projeto.
  - Resposta `201 Created` (`ProjectFromTemplateRead`) com `{project, repository, warnings}`; sem avisos, a UI navega direto para o projeto.
- **Em caso de falha:**
  - Se a criação do repositório falhar, nenhum projeto é persistido.
  - Se o repositório já existir, a operação é abortada com `409 repo_already_exists` e nenhum projeto é criado.
  - O projeto é persistido somente quando a falha após a criação do repositório gera `warnings` (`template_files_commit_failed`, `branch_rename_failed` ou `github_app_access_missing`); não há rollback do repositório remoto (D4, RF-09).
  - Falhas no commit dos arquivos que não são `GitHubUnavailableError` — `403 github_app_permission_missing` (App), `403 github_pat_permission_missing` (dono pessoal), `422 validation_error` e token recusado (401 não mapeado, retorna `500`) — não viram aviso: não criam o projeto, desfazem a transação e removem o repositório criado em best-effort (RF-08, D22).

## 5. Fluxo Principal
1. O usuário abre **Templates** pela navegação do shell, pela paleta de comandos ou pelo atalho **Criar a partir de um template** no `ProjectForm`; o rascunho do formulário é preservado ao navegar (D10).
2. Na aba **Criar projeto**, o frontend consulta `GET /api/v1/repo-templates` e `GET /api/v1/github/owners`; a lista de donos traz a conta pessoal (com status `pat_configured`) e as organizações onde o App está instalado, além de `install_url` e `github_authorization_required`.
3. O usuário escolhe o template no `TemplateCatalog` (o embutido `"em branco"` é o padrão) e o dono no `OwnerSelector` (conta pessoal ou organização).
4. O usuário preenche o nome do repositório, o nome do projeto (opcional; padrão igual ao do repositório), a descrição, `.gitignore` e licença opcionais, e os parâmetros declarados pelo template; o frontend consulta `GET /api/v1/github/repo-options` para popular `.gitignore` e licenças.
5. O frontend valida o nome do repositório (`[A-Za-z0-9_.-]`, sem `.`/`..`) e os parâmetros obrigatórios, e envia `POST /api/v1/projects/from-template` com `template_id` (ou `template_name`), `owner`, `repo_name`, `project_name`, `description`, `gitignore_template`, `license_template` e `parameters`; a UI web não envia `project_defaults` e herda os padrões do template. O backend aceita `project_defaults` opcional como override apenas em chamadas diretas à API REST; a tool MCP `create_project_from_template` não expõe nem envia esse campo e herda os padrões do template.
6. O backend resolve o template por `template_id` ou `template_name` (mutuamente exclusivos; omitidos, usa `"em branco"`), renderiza `files` e `project_defaults` com as variáveis `{{repo_name}}`, `{{owner}}`, `{{project_name}}`, `{{description}}`, `{{default_branch}}` e os parâmetros declarados.
7. O backend roteia a criação pelo dono: conta pessoal (owner omitido ou igual ao login do usuário) usa o PAT em `POST /user/repos`; organização usa o token user-to-server do GitHub App em `POST /orgs/{owner}/repos`.
8. O backend aplica a branch padrão e grava todos os arquivos do template em um único commit pela Git Data API (`ref -> commit -> tree(base_tree) -> commit -> update ref`), com retry curto para a propagação do `auto_init`.
9. O backend cria o projeto (`projects`), o quadro Kanban padrão e os 3 agentes/pipelines padrão, aplicando `adr_dir` e `worktree_setup_command` do template; em seguida verifica o acesso do App ao repositório e pré-aquece o cache de acesso quando concedido.
10. O backend responde `201 Created` com `{project, repository, warnings}`; sem avisos, o frontend invalida a lista de projetos e navega para o projeto criado. Com avisos, exibe a tela **Projeto criado com avisos** até o usuário acionar **Abrir projeto**.

## 6. Fluxos Alternativos
- **FA01 - Dono é uma organização:**
  1. O usuário seleciona uma organização no `OwnerSelector`; organizações sem permissão de criação aparecem desabilitadas com o selo **Sem permissão de criação**.
  2. O backend usa o token do GitHub App para criar o repositório em `POST /orgs/{owner}/repos` e aplica o template com o mesmo token.
  3. Se o App não enxergar o repositório recém-criado, o projeto é mantido e a resposta inclui o aviso `github_app_access_missing` com `install_url` para revisar a instalação.
- **FA02 - Template padrão "em branco":**
  1. Sem seleção explícita, o backend resolve o template embutido `"em branco"` e usa seus arquivos base (`README.md`, `AGENTS.md`, `.agents/rules/graphify.md`, `.agents/rules/rtk.md`) e `project_defaults` (`default_branch = main`, `adr_dir = docs/adr`).
- **FA03 - Falha parcial após a criação do repositório:**
  1. Se o commit dos arquivos falhar por indisponibilidade do GitHub, a resposta `201` inclui `template_files_commit_failed` com o detalhe do erro.
  2. Se a renomeação da branch falhar, a resposta inclui `branch_rename_failed` e o projeto mantém a branch inicial do repositório.
  3. A UI mantém os avisos visíveis (`CreationWarnings`) até o usuário abrir o projeto.
- **FA04 - Conflito com repositório existente:**
  1. Em `409 repo_already_exists`, a UI mantém o formulário preenchido e exibe **Já existe um repositório com esse nome**.
  2. Quando o token consegue ver o repositório, a resposta traz `existing_repo` e a UI oferece **Vincular repositório existente**, que cria apenas o projeto via `POST /api/v1/projects` com a URL canônica; caso contrário, orienta escolher outro nome.
- **FA05 - Criação via MCP:**
  1. O assistente chama `list_repo_templates` para descobrir nomes, IDs, parâmetros e `project_defaults`.
  2. Em seguida chama `create_project_from_template` com `repo_name`, `template` (nome ou UUID), `owner`, `project_name`, `description`, `gitignore_template`, `license_template` e `parameters`.
  3. O resultado inclui `project`, `repository`, `warnings` e `runner_setup`, com orientação para gerar o token de runner na interface.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `409 repo_already_exists` | O dono já possui repositório com o nome informado | Aborta sem criar projeto; inclui `existing_repo` quando o token consegue vê-lo. |
| `409 github_pat_required` | Dono pessoal sem PAT configurado | Retorna "Configure um token pessoal do GitHub para criar repositórios na sua conta"; a UI oferece **Configurar token pessoal**. |
| `403 github_app_permission_missing` | Instalação do App sem permissão de criar repositórios ou gravar arquivos | Retorna `install_url` para revisar as permissões; nenhum projeto é criado. |
| `200` com `github_authorization_required=true` | Autorização OAuth do GitHub ausente ou revogada ao listar donos | `GET /api/v1/github/owners` não falha: devolve a conta pessoal e o flag `github_authorization_required=true` para a UI solicitar reautorização. |
| `409 github_authorization_required` | Criação em organização sem autorização OAuth válida | Solicita reautorização (`GitHubReauthorize`); nenhum repositório nem projeto é criado. |
| `422 validation_error` | Template inexistente, `template_id` e `template_name` simultâneos, parâmetro desconhecido/obrigatório ausente, tipo/opção inválido, `repo_name`, `owner` ou `default_branch` fora do padrão | Rejeita o payload sem criar repositório nem projeto; erros por campo em `loc`/`msg`. |
| `503 github_unavailable` | Falha, rate limit ou indisponibilidade da API do GitHub | Informa indisponibilidade temporária; a UI permite tentar novamente sem perder o formulário. |
| `201` com `warnings` | Falha parcial após criar o repositório (`template_files_commit_failed`, `branch_rename_failed`, `github_app_access_missing`) | Projeto e repositório permanecem criados; a UI exibe **Projeto criado com avisos** antes do redirect. |

## 8. Regras de Negócio
- **RN01:** O repositório é sempre criado **privado** (`private = true`).
- **RN02:** O dono decide a credencial: `owner` omitido ou igual ao `github_login` do usuário usa o PAT pessoal em `POST /user/repos`; qualquer outro `owner` é tratado como organização e usa o token do GitHub App em `POST /orgs/{owner}/repos` (D3).
- **RN03:** Todos os arquivos do template são gravados em um único commit atômico via Git Data API; falhas intermediárias não deixam o repositório com arquivos parcialmente aplicados (D4).
- **RN04:** A branch padrão final é `project_defaults.default_branch`, sobreponível por `project_defaults` no payload; se a renomeação falhar, o projeto é criado com a branch inicial e o aviso `branch_rename_failed`.
- **RN05:** O projeto é persistido somente quando a falha após a criação do repositório vira `warning` (`template_files_commit_failed`, `branch_rename_failed` ou `github_app_access_missing`); falhas no commit dos arquivos que não são `GitHubUnavailableError` — `403 github_app_permission_missing`, `403 github_pat_permission_missing`, `422 validation_error` e token recusado (401 não mapeado, retorna `500`) — abortam sem criar o projeto e desfazem a transação, com remoção best-effort do repositório (RF-08, RF-09, D22).
- **RN06:** O template é resolvido por `template_id` **ou** `template_name`, nunca ambos; ausência de ambos usa o embutido `"em branco"`. Template inexistente é `422 validation_error`, não `404`.
- **RN07:** Parâmetros desconhecidos, obrigatórios ausentes, valores de tipo incorreto ou fora das opções de um `select` são recusados com `422` antes de qualquer chamada ao GitHub.
- **RN08:** O `repo_name` segue as regras do GitHub (`[A-Za-z0-9_.-]`, até 100 caracteres) e o `owner` precisa ser um login válido (`[A-Za-z0-9-]`, até 100 caracteres).
- **RN09:** O PAT pessoal é write-only, nunca retornado e nunca exposto ao MCP; o provisionamento apenas o recupera decifrado para a chamada ao GitHub (D2).
- **RN10:** O projeto criado por template recebe o mesmo tratamento de `POST /api/v1/projects`: quadro Kanban padrão com 6 colunas e 3 agentes/pipelines padrão (UC011), além de `worktree_setup_command` e `adr_dir` do template.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `POST /api/v1/projects/from-template`, `GET /api/v1/github/owners`, `GET /api/v1/github/repo-options`, `GET /api/v1/repo-templates`, MCP `list_repo_templates`, MCP `create_project_from_template`.
- **Modelos / Tabelas Principais:** `repo_templates`, `user_github_pats`, `projects`, `kanban_boards`, `board_columns`, `agents`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/api/v1/github_pat.py`, `backend/app/services/project_templates.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/repo_templates.py`, `backend/app/services/repo_access.py`, `backend/app/services/projects.py`, `backend/app/schemas/repo_template.py`, `backend/app/schemas/github.py`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`, `frontend/src/components/templates/RepositoryFields.tsx`, `frontend/src/components/templates/CreationWarnings.tsx`, `frontend/src/components/templates/ExistingRepositoryConflict.tsx`, `frontend/src/components/projects/ProjectForm.tsx`, `mcp-server/agentic_mcp/tools/templates.py`.
- **Specs e ADRs Relacionados:** `docs/adr/449a84ee-D2-tabela-dedicada-user-github-pats-rota-se.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`, `docs/adr/449a84ee-D6-pagina-dedicada-templates-com-editor-hib.md`, `docs/adr/449a84ee-D7-novas-tools-mcp-list-repo-templates-e-cr.md`.
