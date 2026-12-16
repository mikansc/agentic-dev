# UC011 - Criar Projeto Vinculado ao GitHub

## 1. Visão Geral
- **ID:** UC011
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Criar um novo projeto na instância associado a um repositório GitHub acessível ao criador, inicializando automaticamente seu quadro Kanban padrão e seus agentes/pipelines padrão de Discover, Refinamento Técnico e Geração de Cards. Inclui o fluxo alternativo de criação a partir de um template, que também cria o repositório GitHub no dono selecionado (UC039).
- **Superfícies de Acesso:** Interface Web (Botão **Novo projeto** na Home, navbar ou paleta de comandos → `ProjectForm` + `RepoPicker`; atalho **Criar a partir de um template** para `/templates`), API REST (`GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`), MCP (`create_project`, `create_project_from_template`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (administrador ou membro).
- **Atores Secundários:** GitHub App API (ou Simulador Local), Sistema de Quadros e Agentes Padrão.
- **Pré-condições de Permissão:** Exige usuário autenticado com token de escopo `write` (quando via PAT/MCP) e autorização GitHub válida com visibilidade sobre o repositório escolhido através das instalações do GitHub App.

## 3. Pré-condições
- Usuário possui autorização GitHub válida e o GitHub App está instalado na conta ou organização dona do repositório alvo.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Projeto criado em `projects` com URL canônica (`repo.html_url`) e `adr_dir = "docs/adr"` (padrão).
  - Quadro Kanban inicial criado (`is_default = true`, prefixo derivado do nome, 6 colunas padrão e `auto_advance` copiado de `app_settings.new_project_auto_advance`).
  - Agentes padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`) criados e vinculados aos respectivos pipelines de projeto (`discover`, `technical`, `card_generation`).
  - Na criação a partir de template: repositório privado criado no GitHub no dono escolhido, arquivos do template aplicados em commit atômico, `worktree_setup_command` e `adr_dir` derivados dos `project_defaults` do template, com avisos parciais devolvidos sem rollback (UC039).
- **Em caso de falha:**
  - Transação revertida; nenhum projeto, quadro ou agente parcial é persistido.

## 5. Fluxo Principal
1. O usuário aciona **Novo projeto** na página inicial, navbar ou `CommandPalette`, abrindo o modal `ProjectForm`.
2. O componente `RepoPicker` consulta `GET /api/v1/github/repositories` (sem cache no backend, com até 1000 repositórios das instalações acessíveis ao usuário e link de instalação do GitHub App caso necessário).
3. O usuário seleciona o repositório desejado, preenche nome, descrição opcional e branch padrão (`main` por padrão) e submete o formulário.
4. O frontend envia `POST /api/v1/projects`.
5. O backend valida formato de `repo_url` (HTTPS ou SSH GitHub) e chama `repo_access.require_access`, confirmando que o usuário enxerga o repositório nas instalações do GitHub App e normalizando `repo_url` para a URL canônica `repo.html_url`.
6. O serviço `projects.create_project` insere o projeto em `projects`, cria o quadro Kanban padrão (`kanban_boards` + `board_columns`) herdando `new_project_auto_advance` de `app_settings`, executa `default_agents.ensure_default_agents` para criar e ligar `Discover`, `Arquiteto técnico` e `Gerador de cards`, comita e retorna `201 Created` (`ProjectRead`).
7. O frontend atualiza a lista de projetos e navega para o quadro Kanban do novo projeto.

## 6. Fluxos Alternativos
- **FA01 - Atualizar lista de repositórios no seletor:**
  1. Caso o usuário tenha acabado de instalar o GitHub App em um repositório no GitHub, aciona o botão de atualizar em `RepoPicker` para refazer `GET /api/v1/github/repositories` em tempo real.
- **FA02 - Criação via API REST ou MCP (`create_project`):**
  1. Clientes externos enviam `name`, `repo_url`, `description` e `default_branch` diretamente a `POST /api/v1/projects` (ou tool `create_project`), passando pelas mesmas validações de acesso ao repositório.
- **FA03 - Criação a partir de um template (UC039):**
  1. O usuário aciona **Criar a partir de um template** no `ProjectForm` (rascunho preservado) ou a entrada **Templates** na navegação, abre `/templates` e escolhe o dono no `OwnerSelector`, alimentado por `GET /api/v1/github/owners` (conta pessoal com status do PAT + organizações do App).
  2. O frontend envia `POST /api/v1/projects/from-template`; o backend cria o repositório privado (PAT para a conta pessoal, token do App para organizações), aplica os arquivos do template em um commit atômico e cria o projeto com quadro Kanban e agentes padrão.
  3. O fluxo completo, incluindo avisos parciais, conflito de nome e parâmetros do template, está documentado em [UC039](./UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 repo_access_denied` | Usuário não tem acesso ao repositório informado através das instalações do GitHub App | Recusa criação sem criar projeto. |
| `409 github_authorization_required` | Token OAuth GitHub do usuário ausente ou revogado | Solicita reautorização (`GitHubReauthorize`). |
| `409 repo_already_exists` | Criação por template com nome de repositório já usado pelo dono | Aborta sem criar projeto e devolve `existing_repo` quando o token consegue vê-lo (UC039). |
| `409 github_pat_required` | Criação por template na conta pessoal sem PAT do GitHub configurado | Solicita o cadastro do token pessoal (UC040). |
| `403 github_app_permission_missing` | Instalação do App sem permissão de criar repositórios/gravar arquivos na criação por template | Informa `install_url` para revisar as permissões do App. |
| `422 validation_error` | `name` vazio ou > 200 chars, ou `repo_url` fora do padrão GitHub | Rejeita payload inválido. |
| `503 github_unavailable` | Falha ou rate limit da API do GitHub | Informa indisponibilidade temporária do GitHub. |

## 8. Regras de Negócio
- **RN01:** Todo projeto armazena sua `repo_url` na forma canônica `html_url` devolvida pelo GitHub após confirmação de acesso.
- **RN02:** Todo projeto nasce automaticamente com 1 quadro Kanban padrão (`is_default = true`) e 3 agentes/pipelines de estágio configurados (`Discover`, `Arquiteto técnico`, `Gerador de cards`).
- **RN03:** A listagem de repositórios é limitada a 1000 itens (`MAX_REPOSITORIES = 1000`), sinalizando `truncated = true` caso ultrapasse.
- **RN04:** Na criação por template, o dono decide a credencial (PAT para a conta pessoal; token do GitHub App para organizações), o repositório nasce privado e o projeto herda `default_branch`, `worktree_setup_command` e `adr_dir` dos `project_defaults` do template, sobreponíveis no payload (UC039).
- **RN05:** O endpoint unificado de donos retorna a conta pessoal mesmo sem autorização OAuth válida, sinalizando `github_authorization_required` para a UI oferecer reautorização, e inclui organizações ainda vazias onde o App está instalado.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`, MCP `create_project`, MCP `create_project_from_template`.
- **Modelos / Tabelas Principais:** `projects`, `kanban_boards`, `board_columns`, `agents`, `pipeline_steps`, `repo_templates`, `user_github_pats`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/projects.py`, `backend/app/services/project_templates.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/repo_access.py`, `backend/app/services/default_agents.py`, `backend/app/schemas/project.py`, `backend/app/schemas/repo_template.py`, `frontend/src/components/projects/ProjectForm.tsx`, `frontend/src/components/projects/RepoPicker.tsx`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/012-github-login/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`.
