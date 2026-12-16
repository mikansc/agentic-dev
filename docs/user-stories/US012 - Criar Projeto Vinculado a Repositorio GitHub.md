# US012 - Criar Projeto Vinculado a Repositório GitHub

## 1. Identificação e Enquadramento
- **ID:** US012
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`ProjectForm` + `RepoPicker` acionado da Home/Navbar/Paleta; atalho **Criar a partir de um template** → `/templates`), API REST (`GET /api/v1/github/repositories`, `GET /api/v1/github/owners`, `POST /api/v1/projects`, `POST /api/v1/projects/from-template`), MCP (`create_project`, `create_project_from_template`)
- **Casos de Uso Relacionados:** [UC011](../use-cases/UC011%20-%20Criar%20Projeto%20Vinculado%20ao%20GitHub.md), [UC039](../use-cases/UC039%20-%20Criar%20Projeto%20e%20Repositorio%20a%20partir%20de%20Template.md)

## 2. História de Usuário
> **Como** membro ou administrador da plataforma,
> **Quero** criar um projeto selecionando diretamente um repositório GitHub ao qual tenho acesso via GitHub App,
> **Para que** o repositório já nasça validado, normalizado e pronto para uso com seu quadro Kanban padrão e agentes iniciais de Discover, Técnico e Geração de Cards.

## 3. Contexto e Motivação
- Evitar erros manuais de URL de repositório, garantir que o usuário tem acesso real no GitHub e eliminar setup repetitivo inicializando quadro e agentes padrão na criação (`specs/001`, `specs/012`, `specs/026`, `specs/030`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Seleção em tempo real no `RepoPicker` e criação atômica
- **Dado** um usuário autenticado com autorização GitHub App instalada em repositórios,
- **Quando** abre **Novo projeto**, escolhe o repositório em `RepoPicker` (com botão para atualizar após nova instalação do GitHub App), informa nome (1–200 chars), descrição opcional e `default_branch` (`main` padrão) e envia,
- **Então** o backend confirma acesso via `repo_access.require_access`, normaliza `repo_url` para `repo.html_url`, cria o projeto (`adr_dir = "docs/adr"`), o quadro Kanban padrão (`is_default = true`, `auto_advance` herdado de `app_settings`) e os 3 agentes padrão (`Discover`, `Arquiteto técnico`, `Gerador de cards`), redirecionando para o quadro do projeto.

### CA02 - Criação via API ou MCP (`create_project`)
- **Dado** um cliente autenticado com token `write` ou sessão web,
- **Quando** envia `POST /api/v1/projects` ou chama `create_project` informando URL HTTPS ou SSH do GitHub,
- **Então** passam pelas mesmas validações de acesso no GitHub App e canonicidade da URL antes de persistir atomicamente.

### CA03 - Bloqueio de repositório sem acesso ou sem autorização OAuth
- **Dado** um usuário tentando vincular um repositório onde o GitHub App não lhe concede visibilidade ou cujo token OAuth foi revogado,
- **Quando** submete a criação,
- **Então** o backend retorna `403 repo_access_denied` ou `409 github_authorization_required` (oferecendo fluxo de reautorização) sem criar registros parciais.

### CA04 - Criar repositório e projeto a partir de template
- **Dado** um usuário com PAT configurado (conta pessoal) ou organização com o App instalado e permissão de criação,
- **Quando** abre **Criar a partir de um template** no `ProjectForm` (rascunho preservado) ou a entrada **Templates**, escolhe o template e o dono no `OwnerSelector` (`GET /api/v1/github/owners`) e envia `POST /api/v1/projects/from-template`,
- **Então** o repositório privado é criado, os arquivos do template são aplicados em um commit atômico e o projeto é criado com quadro Kanban e 3 agentes padrão; falhas parciais voltam como `warnings` e são exibidas antes do redirect (UC039).

### CA05 - Conflito com repositório já existente
- **Dado** um nome de repositório já usado pelo dono escolhido,
- **Quando** a criação por template é submetida,
- **Então** o backend responde `409 repo_already_exists` e a UI mantém o formulário preenchido, oferecendo **Vincular repositório existente** quando `existing_repo` está visível (criando apenas o projeto via `POST /api/v1/projects`).

## 5. Regras e Restrições de Negócio
- **RN01:** `repo_url` é sempre gravada na forma canônica `html_url` retornada pelo GitHub.
- **RN02:** A listagem em `/github/repositories` não usa cache no backend e suporta até `1000` repositórios (`truncated = true` se exceder).
- **RN03:** Criação parcial é proibida: projeto, quadro padrão e agentes/pipelines padrão são gravados na mesma transação.
- **RN04:** Na criação por template, o dono decide a credencial (PAT para a conta pessoal; token do GitHub App para organizações), o repositório nasce privado e o projeto herda `default_branch`, `worktree_setup_command` e `adr_dir` dos `project_defaults` do template, com override opcional.
- **RN05:** O endpoint unificado de donos retorna a conta pessoal (com status `pat_configured`) e as organizações onde o App está instalado, incluindo `install_url` e `github_authorization_required` para a UI.

## 6. Cenários de Borda e Segurança
- **CB01 - Indisponibilidade ou rate limit do GitHub:** `503 github_unavailable` informa indisponibilidade temporária sem corromper o formulário.
- **CB02 - Payload inválido:** Nome vazio ou `repo_url` fora do formato GitHub retorna `422 validation_error`.
- **CB03 - PAT ausente na criação por template:** Dono pessoal sem token retorna `409 github_pat_required` e a UI oferece **Configurar token pessoal** (UC040).
- **CB04 - Permissão do App ausente:** Criação em organização sem permissão retorna `403 github_app_permission_missing` com `install_url`, sem criar projeto.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** `RepoPicker` sem cache com atualização manual, normalização de `repo_url`, criação atômica de quadro + 3 agentes padrão, erros `403`/`409`, seletor unificado de donos e criação por template com avisos parciais.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/api/v1/github.py`, `backend/app/services/projects.py`, `backend/app/services/project_templates.py`, `backend/app/services/repo_provisioning.py`, `backend/app/services/default_agents.py`, `backend/app/services/repo_access.py`, `backend/app/schemas/repo_template.py`, `frontend/src/components/projects/ProjectForm.tsx`, `frontend/src/components/projects/RepoPicker.tsx`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/templates/TemplateCreateForm.tsx`, `frontend/src/components/templates/OwnerSelector.tsx`.
- **Specs e ADRs Associados:** `specs/001-core-platform/spec.md`, `specs/012-github-login/spec.md`, `specs/026-multiple-kanban-boards/spec.md`, `specs/030-default-epic-agents/spec.md`, `docs/adr/449a84ee-D3-endpoint-unificado-de-donos-get-api-v1-g.md`, `docs/adr/449a84ee-D4-commit-atomico-dos-arquivos-via-git-data.md`, `docs/adr/449a84ee-D5-contrato-rest-de-templates-instanciacao.md`.
