# UC012 - Configurar Propriedades Gerais e Pipelines de Estágio do Projeto

## 1. Visão Geral
- **ID:** UC012
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Editar configurações gerais de um projeto (nome e descrição), gerenciar os vínculos de repositório do projeto (adicionar, reativar, editar rótulo/branch base/setup/ADRs e desvincular com segurança), verificar acesso aos repositórios e configurar os pipelines de estágio em nível de projeto (`discover`, `technical` e `card_generation`).
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings`, `/projects/:projectId/settings/pipelines/:tab?`), API REST (`GET/PATCH /api/v1/projects/{project_id}`, `GET/POST /api/v1/projects/{project_id}/repositories`, `PATCH/DELETE /api/v1/projects/{project_id}/repositories/{repository_id}`, `GET /api/v1/projects/{project_id}/repository-access`, `GET/PUT /api/v1/projects/{project_id}/pipeline`), MCP (`get_project`, `update_project`, `list_project_repositories`, `add_project_repository`, `update_project_repository`, `unlink_project_repository`, `get_pipeline`, `set_pipeline`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Agentes do catálogo do projeto e agentes globais (`project_id = null`), Local Runner (usa a branch base e o `worktree_setup_command` do primeiro vínculo ativo), Browser Clients (`AGENTS_CHANGED`, `PROJECT_UPDATED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode editar configurações, vínculos e pipelines do projeto (requer escopo `write` em PAT/MCP); incluir um repositório via API/MCP exige acesso a ele via GitHub App.

## 3. Pré-condições
- Projeto existe no banco de dados.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Propriedades gerais (`name`, `description`, `write_adrs`) atualizadas em `projects` via `PATCH`. Quando `write_adrs` muda, o backend registra o evento estruturado `project_write_adrs_changed` e publica `PROJECT_UPDATED` aos sockets do projeto.
  - Vínculos criados, atualizados ou logicamente desvinculados em `project_repositories`; toda mutação de vínculo emite WS `PROJECT_UPDATED` (`{ type: "PROJECT_UPDATED", project_id }`) aos sockets do projeto.
  - Se `worktree_setup_command` de um vínculo mudar, worktrees futuras (ou existentes antes do próximo job, enquanto o vínculo for o primeiro ativo) reexecutam o comando de setup.
  - Passos de pipeline do estágio (`discover`, `technical` ou `card_generation`) substituídos em `pipeline_steps` e evento WS `AGENTS_CHANGED` emitido ao projeto.
- **Em caso de falha:**
  - Nenhuma alteração aplicada; erros de validação por campo (ex.: `adr_dir`, `worktree_setup_command`, `alias`, `default_branch`) retornam `422`; conflitos de vínculo retornam `409`.

## 5. Fluxo Principal
1. O usuário abre **Propriedades → Geral** (`/projects/:id/settings`).
2. O formulário `ProjectSettingsForm` exibe nome (1–200 chars), descrição e o switch **Gravar ADRs nos repositórios** (`write_adrs`, editáveis via `PATCH /api/v1/projects/{project_id}`), seguido das seções **Repositórios** (`ProjectRepositories`) e **Máquinas**.
3. Em **Repositórios**, a lista mostra cada vínculo ativo com rótulo (`alias` ou `owner/repo`), slug quando há alias, URL do repositório com atalho para o GitHub, branch base, destino/diretório de ADRs (sinalizando que `adr_dir` é usado apenas quando `write_adrs` está ligado) e comando de setup.
4. **Adicionar repositório** abre um modal com `RepoPicker` em seleção única, rótulo opcional (padrão `owner/repo`), branch base (padrão a do repositório escolhido), `worktree_setup_command` (até 2000 chars) e `adr_dir` (caminho relativo sem `..`/`.` vazio/`\\`/`~`, padrão `docs/adr`); envia `POST /api/v1/projects/{project_id}/repositories` e devolve `201 ProjectRepositoryRead`. Incluir o mesmo slug de um vínculo desvinculado reativa o registro existente com o mesmo id/posição/histórico.
5. **Editar** abre o mesmo modal com a URL do repositório somente leitura (imutável), explicando que para trocar é preciso desvincular e incluir outro; envia `PATCH /api/v1/projects/{project_id}/repositories/{repository_id}` apenas com `alias`, `default_branch`, `worktree_setup_command` e/ou `adr_dir`.
6. **Desvincular** pede confirmação nomeando o vínculo e explica que o vínculo fica somente leitura com histórico preservado, podendo ser reativado incluindo o mesmo repositório; envia `DELETE /api/v1/projects/{project_id}/repositories/{repository_id}`. Em sucesso (`204`) o vínculo sai da lista e dos caches do projeto. Se bloqueado, o diálogo lista os cards e épicos impedidos e permite tentar novamente.
7. Para configurar os agentes de estágio do projeto, o usuário navega para **Propriedades → Pipelines** (`/projects/:id/settings/pipelines`, abas **Discover**, **Refinamento técnico** e **Geração de cards**), carrega `GET /api/v1/projects/{project_id}/pipeline` e o catálogo de agentes do projeto, seleciona o agente responsável e salva via `PUT /api/v1/projects/{project_id}/pipeline`, emitindo `AGENTS_CHANGED` via `/ws/clients`.

## 6. Fluxos Alternativos
- **FA01 - Verificação de acesso aos repositórios (`GET /projects/{id}/repository-access`):**
  1. Ao abrir o projeto, o `ProjectLayout` verifica em paralelo (com cache de 5 minutos por usuário e repositório) se o usuário atual possui acesso a todos os vínculos ativos via GitHub App e exibe aviso não bloqueante nomeando os repositórios negados (`Você não tem acesso no GitHub a: ...`).
  2. O endpoint devolve `access` agregado (`denied` tem precedência sobre `unknown`, que tem precedência sobre `granted`) e `repositories` com `repo_url`, `label` e `access` de cada vínculo ativo; o despacho manual de agentes (`require_dispatch_access`) recusa `403 repo_access_denied` com a lista `repositories` dos vínculos sem acesso, grava `AuditEventType.DISPATCH_ACCESS_DENIED` e emite log estruturado `dispatch_access_denied` (`unknown` deixa passar e `github_authorization_required` continua exigindo reautorização).
- **FA02 - Alteração de nome, descrição e `write_adrs` via API/MCP:**
  1. `PATCH /api/v1/projects/{id}` e MCP `update_project` aceitam `name`, `description` e `write_adrs`; campos de repositório são rejeitados pelo schema (`extra=forbid`). Alterar `write_adrs` não muda épicos já aprovados ou em preparação (seu `epics.write_adrs` foi congelado na primeira aprovação). Alterações de vínculo usam as rotas `/repositories` e as tools `add_project_repository`, `update_project_repository` e `unlink_project_repository`.
- **FA03 - Auto-semeadura do agente padrão quando estágio está vazio:**
  1. Na criação do projeto ou quando um pipeline de estágio (`discover`, `technical`, `card_generation`) não tiver passo configurado no momento do uso, o backend vincula o agente padrão (`Discover`, `Arquiteto técnico` ou `Gerador de cards`) avaliando os nomes `<nome>` e `<nome> (padrão)` em ordem, com precedência: agente local compatível → agente global compatível → criação do agente padrão local.
  2. Agentes globais nunca são criados automaticamente; caso exista um agente global incompatível com o estágio, ele é ignorado sem impedir a criação do agente local correspondente.
- **FA04 - Desvinculação bloqueada ou do último vínculo:**
  1. `DELETE` no último vínculo ativo responde `409 last_repository` sem alterar o vínculo; o frontend mapeia a mensagem em pt-BR.
  2. Com cards não arquivados ou épicos que não estejam concluídos nem arquivados no projeto, `DELETE` responde `409 repository_unlink_blocked` com `blockers.cards` (`card_id`, `key`) e `blockers.epics` (`epic_id`, `title`); o diálogo de confirmação lista esses itens e mantém o botão **Tentar novamente**.
  3. Editar ou desvincular um vínculo já desvinculado responde `409 repository_unlinked`; o vínculo permanece somente leitura preservando rótulo, configuração e histórico.
- **FA05 - Reativação de vínculo desvinculado:**
  1. `POST /projects/{id}/repositories` com o mesmo slug de um vínculo desvinculado limpa `unlinked_at`/`unlinked_by_id`, preserva id, posição e histórico, aplica a configuração editável enviada e revalida o alias ativo; rótulo conflitante com outro vínculo ativo é recusado com `409 duplicate_alias`.

- **FA06 - Atalho para editar o agente nas abas de Pipelines:**
  1. Em **Propriedades → Pipelines** (`PipelineSettings`, `StepEditor`), cada passo com agente tem um atalho para `?agent=<uuid>` em `/projects/:projectId/settings/agents`, montado por `agentEditPath(projectId, agentId)` (`frontend/src/routes/paths.ts`) e renderizado por `AgentEditLink` (`frontend/src/components/agents/AgentEditLink.tsx`); passo sem agente válido mostra o atalho desabilitado com a dica `Nenhum agente válido selecionado`.
  2. O modal de agente aberto pelo atalho segue a confirmação de descarte do UC013 (FA08).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | `project_id` ou `repository_id` inexistente, ou repositório de outro projeto | Retorna erro de recurso não encontrado. |
| `403 repo_access_denied` | Inclusão de repositório via API/MCP sem acesso no GitHub App, ou despacho de agente com algum vínculo ativo sem acesso | Recusa a operação; no despacho devolve `repositories` com `repo_url` e `label` dos vínculos negados. |
| `409 duplicate_repository` | Inclusão de slug já ativo no projeto | Recusa sem alterar os vínculos. |
| `409 duplicate_alias` | Rótulo igual (sem diferenciar maiúsculas) ao de outro vínculo ativo do projeto | Recusa sem alterar os vínculos. |
| `409 last_repository` | Tentativa de desvincular o único vínculo ativo restante | Recusa mantendo o vínculo. |
| `409 repository_unlink_blocked` | Existem cards não arquivados ou épicos não concluídos/arquivados no projeto | Recusa e devolve `blockers` com cards (`card_id`, `key`) e épicos (`epic_id`, `title`). |
| `409 repository_unlinked` | Tentativa de editar ou desvincular um vínculo já desvinculado | Recusa; o vínculo permanece somente leitura. |
| `422 validation_error` | `adr_dir` absoluto, contendo `..`/`\\`/`~` ou inválido; `default_branch` vazio; `alias` > 200 chars; `worktree_setup_command` > 2000 chars; `name` vazio; URL alterada em `PATCH` de vínculo; agente de outro projeto (`Agent not found in project`); agente (local ou global) incompatível com estágio | Rejeita com mensagem específica no campo ou erro de validação. No serviço, inclusão de vínculo sem repositório equivalente usa `repository_required`. |

## 8. Regras de Negócio
- **RN01:** `adr_dir` deve ser um caminho relativo do repositório sem `..`, `\\` ou `~` (padrão `docs/adr`), normalizado no schema de vínculo; permanece obrigatório e preservado mesmo quando `projects.write_adrs` é `false`.
- **RN02:** Os estágios `discover` e `technical` aceitam apenas agentes (locais do projeto ou globais) somente leitura (`can_write = false`) e sem `command` próprio, pois dependem da retomada de sessão (`--resume`) do CLI padrão.
- **RN03:** O estágio `card_generation` exige agente (local do projeto ou global) somente leitura (`can_write = false`), permitindo `command` próprio.
- **RN04:** O comando `worktree_setup_command` do vínculo executa dentro de cada worktree nova (ou quando o comando muda) antes dos agentes, com variáveis `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO` e timeout de 30 minutos; se falhar, o job falha sem rodar agentes.
- **RN05:** Pipelines de estágio do projeto aceitam agentes locais do próprio projeto ou agentes globais (`project_id = null`), rejeitando com `422` agentes locais pertencentes a outros projetos.
- **RN06:** A URL do vínculo (`repo_url`) é imutável depois de criada; o `PATCH` de vínculo não aceita `repo_url`. Para trocar o repositório, desvincula-se o atual e inclui-se outro.
- **RN07:** `alias` é opcional e único por projeto entre vínculos ativos, comparado sem diferenciar maiúsculas (índice único parcial `(project_id, lower(alias)) WHERE unlinked_at IS NULL AND alias IS NOT NULL`); `label` é `alias` ou `repo_slug`.
- **RN08:** Desvincular é lógico: grava `unlinked_at` e `unlinked_by_id`, mantém o registro e o histórico, remove o vínculo de `GET /projects/{id}/repositories` e `ProjectRead.repositories`. O último vínculo ativo não pode ser desvinculado (`last_repository`).
- **RN09:** O bloqueio de desvinculação considera cards não arquivados e épicos não arquivados com status diferente de `COMPLETED` do projeto inteiro, pois cards e épicos ainda não armazenam repositório próprio; o erro retorna `blockers.cards` e `blockers.epics`.
- **RN10:** `GET /projects/{id}/repositories` lista apenas vínculos ativos em ordem de posição; `POST` com slug já ativo responde `duplicate_repository`; com slug desvinculado reativa o mesmo registro; caso contrário cria um vínculo novo ao fim da posição.
- **RN11:** Toda mutação de vínculo (`POST`, `PATCH`, `DELETE`) publica `PROJECT_UPDATED` com `project_id` aos sockets do projeto; o frontend invalida `project`, `projects` e `repositoryAccess`.
- **RN12:** Os leitores legados (épicos, clones, runners e provisionamento) resolvem branch/setup/ADRs/URL pelo primeiro vínculo ativo; a execução por repositório não faz parte deste fluxo.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}`, `PATCH /api/v1/projects/{project_id}`, `GET/POST /api/v1/projects/{project_id}/repositories`, `PATCH/DELETE /api/v1/projects/{project_id}/repositories/{repository_id}`, `GET /api/v1/projects/{project_id}/repository-access`, `GET/PUT /api/v1/projects/{project_id}/pipeline`, MCP `get_project`, `update_project`, `list_project_repositories`, `add_project_repository`, `update_project_repository`, `unlink_project_repository`, `get_pipeline`, `set_pipeline`, WS `AGENTS_CHANGED`, WS `PROJECT_UPDATED`.
- **Modelos / Tabelas Principais:** `projects`, `project_repositories`, `pipeline_steps`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/projects.py`, `backend/app/services/projects.py`, `backend/app/services/project_repositories.py`, `backend/app/services/repo_access.py`, `backend/app/services/audit.py`, `backend/app/services/errors.py`, `backend/app/schemas/project.py`, `backend/app/schemas/pipeline.py`, `backend/app/models/project.py`, `backend/app/models/project_repository.py`, `backend/alembic/versions/0049_project_repositories.py`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/pages/PipelinesPage.tsx`, `frontend/src/components/layout/ProjectLayout.tsx`, `frontend/src/components/projects/ProjectSettingsForm.tsx`, `frontend/src/components/projects/ProjectRepositories.tsx`, `frontend/src/components/projects/repositoryErrors.ts`, `frontend/src/services/projectRepositories.ts`, `frontend/src/components/settings/PipelineSettings.tsx`.
- **Specs e ADRs Relacionados:** `specs/006-project-settings-page/spec.md`, `specs/008-header-project-description/spec.md`, `specs/028-runner-worktree-jobs/spec.md`, `specs/029-epics-replace-deliveries/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/49b8092f-D4-validacao-multi-escopo-em-pipelines-e-pr.md`.
