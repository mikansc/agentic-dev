# UC012 - Configurar Propriedades Gerais e Pipelines de Estágio do Projeto

## 1. Visão Geral
- **ID:** UC012
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Editar configurações gerais de um projeto (nome, descrição, comando de setup de worktree e diretório de ADRs), verificar acesso ao repositório e configurar os pipelines de estágio em nível de projeto (`discover`, `technical` e `card_generation`).
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings`, `/projects/:projectId/settings/pipelines/:tab?`), API REST (`GET/PATCH /api/v1/projects/{project_id}`, `GET /api/v1/projects/{project_id}/repository-access`, `GET/PUT /api/v1/projects/{project_id}/pipeline`), MCP (`get_project`, `update_project`, `get_pipeline`, `set_pipeline`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Agentes do catálogo do projeto e agentes globais (`project_id = null`), Local Runner (usa `worktree_setup_command` e `adr_dir`), Browser Clients (`AGENTS_CHANGED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode editar configurações e pipelines do projeto (requer escopo `write` em PAT/MCP); alterações em `repo_url` via API/MCP exigem acesso ao novo repositório via GitHub App.

## 3. Pré-condições
- Projeto existe no banco de dados.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Propriedades do projeto atualizadas em `projects`.
  - Se `worktree_setup_command` mudar, worktrees futuras (ou existentes antes do próximo job) reexecutam o comando de setup.
  - Passos de pipeline do estágio (`discover`, `technical` ou `card_generation`) substituídos em `pipeline_steps` e evento WS `AGENTS_CHANGED` emitido ao projeto.
- **Em caso de falha:**
  - Nenhuma alteração aplicada; erros de validação por campo (ex.: `adr_dir`, `worktree_setup_command`) retornam `422`.

## 5. Fluxo Principal
1. O usuário abre **Propriedades → Geral** (`/projects/:id/settings`).
2. O formulário `ProjectSettingsForm` exibe nome (1–200 chars), descrição, URL do repositório (somente leitura na UI, com botão para abrir no GitHub), `worktree_setup_command` (até 2000 chars) e `adr_dir` (caminho relativo sem `..`, padrão `docs/adr`).
3. O usuário ajusta os campos desejados e clica em **Salvar**, enviando `PATCH /api/v1/projects/{project_id}`.
4. O backend valida os campos, persiste em `projects` e retorna `ProjectRead`.
5. Para configurar os agentes de estágio do projeto, o usuário navega para **Propriedades → Pipelines** (`/projects/:id/settings/pipelines`, abas **Discover**, **Refinamento técnico** e **Geração de cards**).
6. O frontend carrega `GET /api/v1/projects/{project_id}/pipeline` e o catálogo de agentes do projeto.
7. O usuário seleciona o agente responsável pelo estágio (ou ajusta a configuração) e salva via `PUT /api/v1/projects/{project_id}/pipeline`, emitindo `AGENTS_CHANGED` via `/ws/clients`.

## 6. Fluxos Alternativos
- **FA01 - Verificação de acesso ao repositório (`GET /projects/{id}/repository-access`):**
  1. Ao abrir o projeto, o `ProjectLayout` verifica se o usuário atual possui acesso ao repositório via GitHub App e exibe aviso não bloqueante caso não tenha acesso.
- **FA02 - Alteração de `repo_url` ou `default_branch` via API/MCP:**
  1. `PATCH /api/v1/projects/{id}` e MCP `update_project` aceitam `repo_url` (validado contra GitHub App) e `default_branch`.
- **FA03 - Auto-semeadura do agente padrão quando estágio está vazio:**
  1. Na criação do projeto ou quando um pipeline de estágio (`discover`, `technical`, `card_generation`) não tiver passo configurado no momento do uso, o backend vincula o agente padrão (`Discover`, `Arquiteto técnico` ou `Gerador de cards`) avaliando os nomes `<nome>` e `<nome> (padrão)` em ordem, com precedência: agente local compatível → agente global compatível → criação do agente padrão local.
  2. Agentes globais nunca são criados automaticamente; caso exista um agente global incompatível com o estágio, ele é ignorado sem impedir a criação do agente local correspondente.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | `project_id` inexistente | Retorna erro de projeto não encontrado. |
| `403 repo_access_denied` | Tentativa via API/MCP de alterar `repo_url` para repositório sem acesso no GitHub App | Recusa alteração. |
| `422 validation_error` | `adr_dir` absoluto, contendo `..`/`\\`/`~` ou nulo; `name` vazio; agente de outro projeto (`Agent not found in project`); agente (local ou global) incompatível com estágio (ex.: `can_write=true` ou com `command` próprio no Discover/Técnico) | Rejeita com mensagem específica no campo ou erro de validação. |

## 8. Regras de Negócio
- **RN01:** `adr_dir` deve ser um caminho relativo do repositório sem `..`, `\\` ou `~` (padrão `docs/adr`).
- **RN02:** Os estágios `discover` e `technical` aceitam apenas agentes (locais do projeto ou globais) somente leitura (`can_write = false`) e sem `command` próprio, pois dependem da retomada de sessão (`--resume`) do CLI padrão.
- **RN03:** O estágio `card_generation` exige agente (local do projeto ou global) somente leitura (`can_write = false`), permitindo `command` próprio.
- **RN04:** O comando `worktree_setup_command` executa dentro de cada worktree nova (ou quando o comando muda) antes dos agentes, com variáveis `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO` e timeout de 30 minutos; se falhar, o job falha sem rodar agentes.
- **RN05:** Pipelines de estágio do projeto aceitam agentes locais do próprio projeto ou agentes globais (`project_id = null`), rejeitando com `422` agentes locais pertencentes a outros projetos.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}`, `GET /api/v1/projects/{project_id}/repository-access`, `GET/PUT /api/v1/projects/{project_id}/pipeline`, MCP `get_project`, `update_project`, `get_pipeline`, `set_pipeline`, WS `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `projects`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/services/projects.py`, `backend/app/schemas/project.py`, `backend/app/schemas/pipeline.py`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/PipelinesPage.tsx`, `frontend/src/components/projects/ProjectSettingsForm.tsx`, `frontend/src/components/settings/PipelineSettings.tsx`.
- **Specs e ADRs Relacionados:** `specs/006-project-settings-page/spec.md`, `specs/008-header-project-description/spec.md`, `specs/028-runner-worktree-jobs/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/49b8092f-D4-validacao-multi-escopo-em-pipelines-e-pr.md`.
