# US013 - Editar Propriedades do Projeto e Tratar Repositório Sem Acesso

## 1. Identificação e Enquadramento
- **ID:** US013
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings`, cabeçalho do projeto `ProjectLayout`), API REST (`GET/PATCH /api/v1/projects/{project_id}`, `GET /api/v1/projects/{project_id}/repository-access`), MCP (`get_project`, `update_project`)
- **Casos de Uso Relacionados:** [UC012](../use-cases/UC012%20-%20Configurar%20Propriedades%20Gerais%20e%20Pipelines%20de%20Estagio%20do%20Projeto.md)

## 2. História de Usuário
> **Como** membro operando um projeto,
> **Quero** atualizar nome, descrição no cabeçalho, comando de setup de worktree e diretório de ADRs, além de saber quando minha conta não tem acesso ao repositório vinculado,
> **Para que** a equipe mantenha convenções de repositório corretas e identifique rapidamente problemas de permissão no GitHub sem bloquear o restante da navegação.

## 3. Contexto e Motivação
- Cada projeto pode ter seu próprio diretório de ADRs (`adr_dir`, padrão `docs/adr`), script de preparação de ambiente de trabalho (`worktree_setup_command`) e descrição curta visível no contexto do projeto (`specs/006`, `specs/008`, `specs/012` US5, `specs/028`).
- Como projetos existentes não possuem ACL isolada na instância, membros podem abrir um projeto cujo repositório privado ainda não foi liberado para sua conta GitHub.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Edição das propriedades gerais na aba Geral
- **Dado** um usuário autenticado em **Propriedades → Geral** (`/projects/:id/settings`),
- **Quando** altera nome (1–200 chars), descrição, `worktree_setup_command` (até 2000 chars) ou `adr_dir` e clica em **Salvar**,
- **Então** `PATCH /api/v1/projects/{project_id}` valida e persiste os dados em `projects`, refletindo no cabeçalho e aplicando `worktree_setup_command` nas worktrees novas ou antes do próximo job caso alterado.

### CA02 - Aviso não bloqueante para repositório sem acesso
- **Dado** um usuário abrindo qualquer seção de um projeto cujo repositório não é acessível via GitHub App da sua conta,
- **Quando** `ProjectLayout` verifica `GET /api/v1/projects/{project_id}/repository-access`,
- **Então** um banner/aviso claro alerta sobre a falta de acesso ao repositório (e link externo ao repositório em `Propriedades → Geral`), permitindo consultar informações do projeto normalmente e bloqueando apenas o despacho de execuções remotas sem permissão.

### CA03 - Troca de `repo_url` ou `default_branch` via API/MCP
- **Dado** cliente REST ou MCP `update_project` enviando novo `repo_url` ou `default_branch`,
- **Quando** processa a atualização,
- **Então** o novo `repo_url` passa obrigatoriamente por `repo_access.require_access` e normalização canônica (`403 repo_access_denied` se sem acesso).

## 5. Regras e Restrições de Negócio
- **RN01:** `adr_dir` deve ser estritamente um caminho relativo do repositório, proibindo caminho absoluto, `..`, `\` ou `~`.
- **RN02:** Alterar `worktree_setup_command` sinaliza reexecução do comando de setup (timeout 30 min, com `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO`) nas worktrees no próximo job.
- **RN03:** Na UI, a URL do repositório é exibida somente leitura com atalho direto para abertura no GitHub.

## 6. Cenários de Borda e Segurança
- **CB01 - Prevenção de path traversal em `adr_dir`:** Valores como `/etc`, `../fora`, `~` retornam `422 validation_error` específico no campo.
- **CB02 - Falha no comando de setup:** Se `worktree_setup_command` retornar erro ou exceder 30 min em um job, o job falha imediatamente sem invocar agentes.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Validação de `adr_dir` e `worktree_setup_command`, verificação de acesso ao repositório em `ProjectLayout` e suporte completo REST/MCP.
- **Referências no Código:** `backend/app/api/v1/projects.py`, `backend/app/services/projects.py`, `backend/app/schemas/project.py`, `frontend/src/pages/SettingsPage.tsx`, `frontend/src/components/projects/ProjectSettingsForm.tsx`.
- **Specs e ADRs Associados:** `specs/006-project-settings-page/spec.md`, `specs/008-header-project-description/spec.md`, `specs/012-github-login/spec.md`, `specs/028-runner-worktree-jobs/spec.md`.
