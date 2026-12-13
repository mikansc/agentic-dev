# US015 - Gerenciar Catálogo de Agentes do Projeto com Isolamento de Escrita

## 1. Identificação e Enquadramento
- **ID:** US015
- **Épico / Domínio:** Portfólio, Projetos, Pipelines e Agentes
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings/agents`), API REST (`GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`), MCP (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`), WebSocket (`AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC013](../use-cases/UC013%20-%20Gerenciar%20Catalogo%20de%20Agentes%20do%20Projeto.md)

## 2. História de Usuário
> **Como** membro gerenciando um projeto,
> **Quero** criar, buscar, duplicar, versionar, restringir permissão de escrita e excluir agentes do projeto (incluindo o preset `PR writer`),
> **Para que** cada etapa do Kanban e dos estágios tenha prompts, skills e modelos CLI especializados sem risco de gravação acidental por agentes analíticos.

## 3. Contexto e Motivação
- Agentes reutilizáveis evitam duplicação de prompts em colunas e garantem segurança por padrão (`can_write = false`), versionando execuções históricas via `agent_snapshot` (`specs/002`, `specs/003`, `specs/018`, `specs/030`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Criação, busca e duplicação segura
- **Dado** um usuário em **Propriedades → Agentes**,
- **Quando** filtra por nome/descrição/skills/modelo na barra de busca (`agentSearch`) ou cria/duplica um agente informando nome único, modelo CLI opcional (`claude` ou `agy`), prompt, skills únicas (até 200 chars cada) e deixando `can_write = false` por padrão,
- **Então** o agente nasce em `version = 1`, recusa modelos exclusivos da plataforma (`litellm` -> `422 validation_error`) e emite `AGENTS_CHANGED`.

### CA02 - Versionamento automático em mudanças de execução
- **Dado** um agente existente editado pelo usuário,
- **Quando** altera qualquer campo em `EXECUTION_FIELDS` (`model_id`, `prompt`, `skills`, `command`, `can_write`),
- **Então** `agent.version` é incrementado em `+1`, preservando execuções antigas que carregam o `agent_snapshot` anterior e permitindo reiniciar cards na versão mais nova.

### CA03 - Instanciação do preset `PR writer` e trava de exclusão em uso
- **Dado** necessidade de um agente redator de PR ou tentativa de excluir um agente referenciado em algum `PipelineStep`,
- **Quando** aciona `POST .../presets/pr-writer` ou tenta `DELETE .../agents/{id}`,
- **Então** o preset `"PR writer"` (`can_write = true`) é criado de forma idempotente sem modificar pipelines existentes, enquanto a exclusão de agente em uso é recusada com `409 conflict` listando onde está referenciado (`usages`).

## 5. Regras e Restrições de Negócio
- **RN01:** `can_write` inicia sempre `false`; habilitar exige consentimento explícito em **Pode gravar no repositório**.
- **RN02:** Exclusão de agente não referenciado preserva registros históricos de `agent_runs` e `usage_records`.
- **RN03:** Via MCP `update_agent`, omitir `model_id` mantém o modelo atual; enviar `clear_model = true` limpa `model_id` voltando ao modelo padrão.

## 6. Cenários de Borda e Segurança
- **CB01 - Colisão de nome no projeto:** Criar ou renomear agente para nome já usado no projeto retorna `409 conflict`.
- **CB02 - Busca sem correspondência:** `AgentCatalog` exibe estado vazio claro sem quebrar a listagem.
- **CB03 - Alteração nas instruções dos agentes padrão:** Customizações feitas pelo usuário em `Discover`, `Arquiteto técnico` ou `Gerador de cards` nunca são sobrescritas automaticamente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD completo + duplicação + busca, bump automático de `version`, bloqueio de `litellm`, `409` em exclusão em uso e preset `PR writer`.
- **Referências no Código:** `backend/app/api/v1/agents.py`, `backend/app/services/agents.py`, `backend/app/services/agent_presets.py`, `backend/app/schemas/agents.py`, `frontend/src/pages/AgentsPage.tsx`, `frontend/src/components/agents/AgentCatalog.tsx`, `frontend/src/components/agents/AgentForm.tsx`.
- **Specs e ADRs Associados:** `specs/002-agent-catalog/spec.md`, `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, `specs/003-write-agent-permissions/spec.md`, `specs/018-agent-search-field/spec.md`, `docs/adr/f3dacad3-D2-agente-referencia-o-catalogo-por-fk-e-o.md`.
