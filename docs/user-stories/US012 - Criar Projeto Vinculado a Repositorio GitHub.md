# US012 - Criar Projeto Vinculado a Repositório GitHub

## 1. Identificação e Enquadramento
- **ID:** US012
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`ProjectForm` + `RepoPicker` com seleção múltipla e chips, acionado da Home/Navbar/Paleta; campos de rótulo e branch base por repositório; atalho **Criar a partir de um template** → `/templates`), API REST (`GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`), MCP (`create_project`, `create_project_from_template`)
- **Casos de Uso Relacionados:** [UC011](../use-cases/UC011%20-%20Criar%20Projeto%20Vinculado%20ao%20GitHub.md), [UC039](../use-cases/UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md)

## 2. História de Usuário
> **Como** membro ou administrador da plataforma,
> **Quero** criar um projeto selecionando um ou mais repositórios GitHub aos quais tenho acesso via GitHub App, com rótulo e branch base por repositório,
> **Para que** os repositórios já nasçam validados, normalizados e vinculados ao projeto com seu quadro Kanban padrão e agentes iniciais de Discover, Técnico e Geração de Cards.

## 3. Contexto e Motivação
- Evitar erros manuais de URL de repositório, garantir que o usuário tem acesso real no GitHub a cada repositório e eliminar setup repetitivo inicializando quadro, agentes padrão e vínculos na criação (`specs/001`, `specs/012`, `specs/026`, `specs/030`).
- Projetos podem reunir mais de um repositório (por exemplo, API, frontend e biblioteca compartilhada). O vínculo é a entidade `ProjectRepository` em `project_repositories`, com slug único por projeto, rótulo opcional único sem diferenciar maiúsculas e configuração própria de branch base, setup de worktree e diretório de ADRs. A migração `0049` converteu cada projeto existente em um vínculo ativo com o mesmo UUID e copiou os quatro campos antigos.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Seleção múltipla em tempo real no `RepoPicker` e criação atômica
- **Dado** um usuário autenticado com autorização GitHub App instalada em repositórios,
- **Quando** abre **Novo projeto**, escolhe um ou mais repositórios em `RepoPicker` (com chips removíveis, busca e botão para atualizar após nova instalação do GitHub App), informa nome (1–200 chars), descrição opcional, o switch **Gravar ADRs nos repositórios** (`write_adrs`, ligado por padrão) e, para cada repositório, rótulo opcional e branch base (padrão a do repositório) e envia,
- **Então** o frontend envia `POST /api/v1/projects` com `write_adrs` e `repositories: [{ repo_url, alias?, default_branch }]`, o backend recusa duplicidades, confirma acesso via `repo_access.require_access` para cada repositório, normaliza cada `repo_url` para `repo.html_url`, cria o projeto, um vínculo ativo por repositório (`adr_dir = "docs/adr"` por padrão), o quadro Kanban padrão (`is_default = true`, `auto_advance` herdado de `app_settings`) e os 3 agentes padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`), redirecionando para o quadro do projeto.

### CA02 - Criação via API ou MCP (`create_project`)
- **Dado** um cliente autenticado com token `write` ou sessão web,
- **Quando** envia `POST /api/v1/projects` ou chama `create_project` informando `name`, `repositories` (ao menos um item com URL HTTPS ou SSH do GitHub, `alias`, `default_branch`, `worktree_setup_command` e `adr_dir`), `write_adrs` opcional (padrão `true`) e `description` opcional,
- **Então** passam pelas mesmas validações de duplicidade, acesso no GitHub App por repositório e canonicidade da URL antes de persistir atomicamente; o retorno `ProjectRead` traz `repositories` com os vínculos criados.

### CA03 - Bloqueio de repositório sem acesso ou sem autorização OAuth
- **Dado** um usuário tentando vincular um ou mais repositórios onde o GitHub App não lhe concede visibilidade ou cujo token OAuth foi revogado,
- **Quando** submete a criação,
- **Então** o backend retorna `403 repo_access_denied` (com `repositories` contendo `repo_url` e `label` dos vínculos sem acesso) ou `409 github_authorization_required` (oferecendo fluxo de reautorização) sem criar registros parciais.

### CA04 - Rejeição de repositório ou rótulo duplicado na criação
- **Dado** um payload com o mesmo repositório repetido ou dois vínculos com o mesmo rótulo (sem diferenciar maiúsculas), ou com `repositories` vazio,
- **Quando** a criação é submetida,
- **Então** o backend responde `409 duplicate_repository`, `409 duplicate_alias` ou `422 validation_error` (com `repository_required` como guarda do serviço para chamadas diretas) sem criar projeto, e a UI exibe mensagem em pt-BR mantendo o formulário preenchido.

### CA05 - Criar repositório e projeto a partir de template
- **Dado** um usuário com PAT configurado (conta pessoal) ou organização com o App instalado e permissão de criação,
- **Quando** abre **Criar a partir de um template** no `ProjectForm` (rascunho preservado) ou a entrada **Templates**, escolhe o destino (**Novo projeto** ou **Projeto existente**), o template e o dono no `OwnerSelector` (`GET /api/v1/github/owners`) e envia `POST /api/v1/projects/from-template` (ou `POST /api/v1/projects/{project_id}/repositories/from-template` no destino existente, conforme US041),
- **Então** o repositório privado é criado, os arquivos do template são aplicados em um commit atômico e o projeto é criado com um vínculo ativo (herdando branch, `worktree_setup_command` e `adr_dir` do template), quadro Kanban e 3 agentes padrão; falhas parciais voltam como `warnings` e são exibidas antes do redirect (UC039).

### CA06 - Conflito com repositório já existente
- **Dado** um nome de repositório já usado pelo dono escolhido,
- **Quando** a criação por template é submetida,
- **Então** o backend responde `409 repo_already_exists` e a UI mantém o formulário preenchido, oferecendo **Vincular repositório existente** quando `existing_repo` está visível (criando apenas o projeto via `POST /api/v1/projects` com `repositories` de um item).

## 5. Regras e Restrições de Negócio
- **RN01:** Cada `repo_url` é sempre gravada no vínculo na forma canônica `html_url` retornada pelo GitHub.
- **RN02:** A listagem em `/github/repositories` não usa cache no backend e suporta até `1000` repositórios (`truncated = true` se exceder).
- **RN03:** Criação parcial é proibida: projeto, todos os vínculos, quadro padrão e agentes/pipelines padrão são gravados na mesma transação.
- **RN04:** Na criação por template, o dono decide a credencial (PAT para a conta pessoal; token do GitHub App para organizações), o repositório nasce privado e o vínculo herda `default_branch`, `worktree_setup_command` e `adr_dir` dos `project_defaults` do template, com override opcional.
- **RN05:** O endpoint unificado de donos retorna a conta pessoal (com status `pat_configured`) e as organizações onde o App está instalado, incluindo `install_url` e `github_authorization_required` para a UI.
- **RN06:** Rótulo (`alias`) é opcional; em branco, `label` é o slug `owner/repo`. Rótulos ativos são únicos por projeto sem diferenciar maiúsculas. A borda REST exige ao menos um item em `repositories` (`422 validation_error`); chamadas diretas ao serviço sem repositório recebem `repository_required`.
- **RN07:** `ProjectRead` expõe `write_adrs` e `repositories`, e não expõe mais `repo_url`, `default_branch`, `worktree_setup_command` ou `adr_dir` no nível do projeto.

## 6. Cenários de Borda e Segurança
- **CB01 - Indisponibilidade ou rate limit do GitHub:** `503 github_unavailable` informa indisponibilidade temporária sem corromper o formulário.
- **CB02 - Payload inválido:** Nome vazio, `repositories` vazio, `repo_url` fora do formato GitHub ou `adr_dir`/`default_branch` inválidos retornam `422 validation_error`; `ProjectCreate` rejeita campos extras.
- **CB03 - Duplicidade antes do GitHub:** Repositório ou rótulo repetido é recusado antes de qualquer chamada `repo_access.require_access`, evitando consumo desnecessário da API do GitHub.
- **CB04 - PAT ausente na criação por template:** Dono pessoal sem token retorna `409 github_pat_required` e a UI oferece **Configurar token pessoal** (UC040).
- **CB05 - Permissão do App ausente:** Criação em organização sem permissão retorna `403 github_app_permission_missing` com `install_url`, sem criar projeto.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** `RepoPicker` multi-seleção com chips e sem cache, campos de rótulo/branch base por repositório, normalização e validação de acesso por vínculo, rejeição de `duplicate_repository`/`duplicate_alias`, criação atômica de projeto + vínculos + quadro + 3 agentes padrão, erros `403`/`409`, seletor unificado de donos e criação por template com avisos parciais.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/projects.py`, `backend/app/services/project_repositories.py`, `backend/app/services/project_templates.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/default_agents.py`, `backend/app/services/repo_access.py`, `backend/app/services/errors.py`, `backend/app/schemas/project.py`, `backend/app/schemas/repo_template.py`, `backend/app/models/project_repository.py`, `backend/alembic/versions/0049_project_repositories.py`, `frontend/src/components/projects/ProjectForm.tsx`, `frontend/src/components/projects/RepoPicker.tsx`, `frontend/src/components/projects/repositoryErrors.ts`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`.
- **Specs e ADRs Associados:** `specs/001-core-platform/spec.md`, `specs/012-github-login/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`.
