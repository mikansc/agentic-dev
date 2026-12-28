# UC011 - Criar Projeto Vinculado ao GitHub

## 1. Visão Geral
- **ID:** UC011
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Criar um novo projeto na instância associado a um ou mais repositórios GitHub acessíveis ao criador, inicializando automaticamente seu quadro Kanban padrão e seus agentes/pipelines padrão de Discover, Refinamento Técnico e Geração de Cards. Inclui o fluxo alternativo de criação a partir de um template, que também cria o repositório GitHub no dono selecionado (UC039).
- **Superfícies de Acesso:** Interface Web (Botão **Novo projeto** na Home, navbar ou paleta de comandos → `ProjectForm` + `RepoPicker` com seleção múltipla e chips; campos de rótulo e branch base por repositório; atalho **Criar a partir de um template** para `/templates`), API REST (`GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`), MCP (`create_project`, `create_project_from_template`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (administrador ou membro).
- **Atores Secundários:** GitHub App API (ou Simulador Local), Sistema de Quadros e Agentes Padrão.
- **Pré-condições de Permissão:** Exige usuário autenticado com token de escopo `write` (quando via PAT/MCP) e autorização GitHub válida com visibilidade sobre **todos** os repositórios escolhidos através das instalações do GitHub App.

## 3. Pré-condições
- Usuário possui autorização GitHub válida e o GitHub App está instalado na conta ou organização dona de cada repositório alvo.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Projeto criado em `projects` (nome, descrição e `write_adrs`, padrão `true`) e um vínculo ativo por repositório em `project_repositories`, com `repo_url` canônica (`repo.html_url`), `repo_slug`, `alias` opcional, `default_branch` (padrão `main`, ou o informado por vínculo), `worktree_setup_command` opcional e `adr_dir = "docs/adr"` (padrão; continua obrigatório e preservado mesmo se `write_adrs = false`).
  - Quadro Kanban inicial criado (`is_default = true`, prefixo derivado do nome, 6 colunas padrão e `auto_advance` copiado de `app_settings.new_project_auto_advance`).
  - Agentes padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`) criados e vinculados aos respectivos pipelines de projeto (`discover`, `technical`, `card_generation`).
  - Na criação a partir de template: repositório privado criado no GitHub no dono escolhido, arquivos do template aplicados em commit atômico, `worktree_setup_command`, `adr_dir` e branch derivados dos `project_defaults` do template gravados no vínculo criado, com avisos parciais devolvidos sem rollback (UC039).
- **Em caso de falha:**
  - Transação revertida; nenhum projeto, vínculo, quadro ou agente parcial é persistido.

## 5. Fluxo Principal
1. O usuário aciona **Novo projeto** na página inicial, navbar ou `CommandPalette`, abrindo o modal `ProjectForm`.
2. O componente `RepoPicker` consulta `GET /api/v1/github/repositories` (sem cache no backend, com até 1000 repositórios das instalações acessíveis ao usuário e link de instalação do GitHub App caso necessário) e permite selecionar **um ou mais** repositórios; os selecionados viram chips removíveis, na ordem de escolha.
3. Para cada repositório selecionado, o formulário mostra um cartão com **Rótulo** (opcional; em branco, usa `owner/repo`) e **Branch base** (padrão a `default_branch` do repositório). O usuário preenche nome, descrição opcional, o switch **Gravar ADRs nos repositórios** (`write_adrs`, ligado por padrão) e submete; o botão **Criar projeto** fica desabilitado com a lista vazia ou com branch em branco.
4. O frontend envia `POST /api/v1/projects` com `{ name, description?, write_adrs, repositories: [{ repo_url, alias?, default_branch }] }`, espelhando rascunho preservado no navegador.
5. O backend valida o schema (`repositories` com ao menos um item, `repo_url` HTTPS/SSH GitHub, `alias`, `default_branch`, `worktree_setup_command`, `adr_dir`), rejeita slugs ou rótulos repetidos no mesmo payload (`409 duplicate_repository` / `409 duplicate_alias`, alias sem diferenciar maiúsculas) antes de consultar o GitHub e chama `repo_access.require_access` para cada repositório, em sequência, normalizando cada `repo_url` para a URL canônica `repo.html_url`. Se algum repositório estiver sem acesso, responde `403 repo_access_denied` com a lista em `repositories` (`repo_url`, `label`).
6. O serviço `projects.create_project` insere o projeto em `projects`, cria os vínculos ativos em `project_repositories` via `project_repositories`, cria o quadro Kanban padrão (`kanban_boards` + `board_columns`) herdando `new_project_auto_advance` de `app_settings`, executa `default_agents.ensure_default_agents` para criar e ligar `Discover`, `Arquiteto técnico` e `Gerador de cards`, comita e retorna `201 Created` (`ProjectRead` com `repositories`).
7. O frontend atualiza a lista de projetos e navega para o quadro Kanban do novo projeto.

## 6. Fluxos Alternativos
- **FA01 - Atualizar lista de repositórios no seletor:**
  1. Caso o usuário tenha acabado de instalar o GitHub App em um repositório no GitHub, aciona o botão de atualizar em `RepoPicker` para refazer `GET /api/v1/github/repositories` em tempo real.
- **FA02 - Criação via API REST ou MCP (`create_project`):**
  1. Clientes externos enviam `name`, `repositories` (cada item com `repo_url`, `alias` opcional, `default_branch`, `worktree_setup_command` e `adr_dir`), `write_adrs` opcional (padrão `true`) e `description` a `POST /api/v1/projects` (ou tool `create_project`), passando pelas mesmas validações de unicidade, acesso a cada repositório e canonicalização.
- **FA03 - Criação a partir de um template (UC039):**
  1. O usuário aciona **Criar a partir de um template** no `ProjectForm` (rascunho preservado) ou a entrada **Templates** na navegação, abre `/templates` e escolhe o dono no `OwnerSelector`, alimentado por `GET /api/v1/github/owners` (conta pessoal com status do PAT + organizações do App).
  2. O frontend envia `POST /api/v1/projects/from-template` (ou `POST /api/v1/projects/{project_id}/repositories/from-template` quando o destino escolhido em `/templates` for um projeto existente, conforme UC039); o backend cria o repositório privado (PAT para a conta pessoal, token do App para organizações), aplica os arquivos do template em um commit atômico e cria o projeto com um vínculo ativo, quadro Kanban e agentes padrão (ou apenas o novo vínculo no projeto existente).
  3. No conflito `repo_already_exists`, **Vincular repositório existente** cria apenas o projeto via `POST /api/v1/projects` com `repositories` contendo um item (`repo_url` e `default_branch`). O fluxo completo, incluindo avisos parciais e parâmetros do template, está documentado em [UC039](./UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 repo_access_denied` | Usuário não tem acesso a algum dos repositórios informados através das instalações do GitHub App | Recusa criação sem criar projeto; devolve `repositories` com `repo_url` e `label` dos vínculos sem acesso. |
| `409 duplicate_repository` | O mesmo repositório (slug) aparece mais de uma vez na criação ou já está ativo no projeto | Recusa a operação e a UI mostra mensagem específica. |
| `409 duplicate_alias` | Dois vínculos ativos do projeto usam o mesmo rótulo (comparação sem diferenciar maiúsculas) | Recusa a operação indicando o rótulo repetido. |
| `409 github_authorization_required` | Token OAuth GitHub do usuário ausente ou revogado | Solicita reautorização (`GitHubReauthorize`). |
| `409 repo_already_exists` | Criação por template com nome de repositório já usado pelo dono | Aborta sem criar projeto e devolve `existing_repo` quando o token consegue vê-lo (UC039). |
| `409 github_pat_required` | Criação por template na conta pessoal sem PAT do GitHub configurado | Solicita o cadastro do token pessoal (UC040). |
| `403 github_app_permission_missing` | Instalação do App sem permissão de criar repositórios/gravar arquivos na criação por template | Informa `install_url` para revisar as permissões do App. |
| `422 validation_error` | `name` vazio ou > 200 chars; `repositories` vazio ou item inválido (`repo_url` fora do padrão GitHub, `alias` > 200 chars, `default_branch` em branco, `worktree_setup_command` > 2000 chars, `adr_dir` inválido) | Rejeita payload inválido antes do serviço (`repository_required` é a guarda equivalente do serviço para chamadas diretas). |
| `503 github_unavailable` | Falha ou rate limit da API do GitHub | Informa indisponibilidade temporária do GitHub. |

## 8. Regras de Negócio
- **RN01:** Todo vínculo armazena sua `repo_url` na forma canônica `html_url` devolvida pelo GitHub após confirmação de acesso; a URL é imutável depois de criada e o par `(project_id, repo_slug)` é único em `project_repositories`.
- **RN02:** Todo projeto nasce automaticamente com 1 quadro Kanban padrão (`is_default = true`) e 3 agentes/pipelines de estágio configurados (`Discover`, `Arquiteto técnico`, `Gerador de cards`).
- **RN03:** A listagem de repositórios é limitada a 1000 itens (`MAX_REPOSITORIES = 1000`), sinalizando `truncated = true` caso ultrapasse.
- **RN04:** Na criação por template, o dono decide a credencial (PAT para a conta pessoal; token do GitHub App para organizações), o repositório nasce privado e o vínculo nasce com `default_branch`, `worktree_setup_command` e `adr_dir` dos `project_defaults` do template, sobreponíveis no payload (UC039).
- **RN05:** O endpoint unificado de donos retorna a conta pessoal mesmo sem autorização OAuth válida, sinalizando `github_authorization_required` para a UI oferecer reautorização, e inclui organizações ainda vazias onde o App está instalado.
- **RN06:** O rótulo de um vínculo (`alias`) é opcional; quando ausente, `label` é `owner/repo` (slug). Rótulos ativos são únicos por projeto sem diferenciar maiúsculas (caso-insensível), garantido também por índice único parcial no banco.
- **RN07:** A criação é atômica: projeto, todos os vínculos, quadro padrão e agentes/pipelines padrão são gravados na mesma transação.
- **RN08:** A validação de duplicidade acontece antes da chamada ao GitHub; a verificação de acesso é sequencial por repositório e qualquer negativa aborta sem persistir nada.
- **RN09:** `ProjectRead` expõe `id`, `name`, `description`, `write_adrs`, `repositories`, `created_at` e `updated_at`; os campos antigos de repositório não existem mais em `projects` (migração `0049`). Leitores legados usam o primeiro vínculo ativo.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`, MCP `create_project`, MCP `create_project_from_template`, WS `PROJECT_UPDATED` (mutação de vínculos).
- **Modelos / Tabelas Principais:** `projects`, `project_repositories`, `kanban_boards`, `board_columns`, `agents`, `pipeline_steps`, `repo_templates`, `user_github_pats`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/projects.py`, `backend/app/services/project_repositories.py`, `backend/app/services/project_templates.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/repo_access.py`, `backend/app/services/default_agents.py`, `backend/app/schemas/project.py`, `backend/app/schemas/repo_template.py`, `backend/app/models/project.py`, `backend/app/models/project_repository.py`, `backend/alembic/versions/0049_project_repositories.py`, `frontend/src/components/projects/ProjectForm.tsx`, `frontend/src/components/projects/RepoPicker.tsx`, `frontend/src/components/projects/repositoryErrors.ts`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/012-github-login/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`.
