# UC011 - Criar Projeto Vinculado ao GitHub

## 1. Visão Geral
- **ID:** UC011
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Criar um novo projeto na instância associado a um repositório GitHub acessível ao criador, inicializando automaticamente seu quadro Kanban padrão e seus agentes/pipelines padrão de Discover, Refinamento Técnico e Geração de Cards.
- **Superfícies de Acesso:** Interface Web (Botão **Novo projeto** na Home, navbar ou paleta de comandos → `ProjectForm` + `RepoPicker`), API REST (`GET /api/v1/github/repositories`, `POST /api/v1/projects`), MCP (`create_project`).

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

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 repo_access_denied` | Usuário não tem acesso ao repositório informado através das instalações do GitHub App | Recusa criação sem criar projeto. |
| `409 github_authorization_required` | Token OAuth GitHub do usuário ausente ou revogado | Solicita reautorização (`GitHubReauthorize`). |
| `422 validation_error` | `name` vazio ou > 200 chars, ou `repo_url` fora do padrão GitHub | Rejeita payload inválido. |
| `503 github_unavailable` | Falha ou rate limit da API do GitHub | Informa indisponibilidade temporária do GitHub. |

## 8. Regras de Negócio
- **RN01:** Todo projeto armazena sua `repo_url` na forma canônica `html_url` devolvida pelo GitHub após confirmação de acesso.
- **RN02:** Todo projeto nasce automaticamente com 1 quadro Kanban padrão (`is_default = true`) e 3 agentes/pipelines de estágio configurados (`Discover`, `Arquiteto técnico`, `Gerador de cards`).
- **RN03:** A listagem de repositórios é limitada a 1000 itens (`MAX_REPOSITORIES = 1000`), sinalizando `truncated = true` caso ultrapasse.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/github/repositories`, `POST /api/v1/projects`, MCP `create_project`.
- **Modelos / Tabelas Principais:** `projects`, `kanban_boards`, `board_columns`, `agents`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/projects.py`, `backend/app/services/default_agents.py`, `backend/app/services/repo_access.py`, `backend/app/schemas/project.py`, `frontend/src/components/projects/ProjectForm.tsx`, `frontend/src/components/projects/RepoPicker.tsx`.
- **Specs e ADRs Relacionados:** `specs/001-core-platform/spec.md`, `specs/012-github-login/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/030-default-epic-agents/spec.md`.
