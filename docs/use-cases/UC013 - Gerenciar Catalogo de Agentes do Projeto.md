# UC013 - Gerenciar Catálogo de Agentes do Projeto

## 1. Visão Geral
- **ID:** UC013
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Cadastrar, buscar, duplicar, editar (com versionamento automático em alterações de execução) e excluir agentes pertencentes ao catálogo de um projeto, além de instanciar o preset `PR writer`.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings/agents`), API REST (`GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`), MCP (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Catálogo de Modelos (`model_catalog`), Pipelines de Coluna e de Projeto, Navegadores conectados (`AGENTS_CHANGED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar ou gerenciar agentes do projeto (requer escopo `write` em PAT/MCP para mutações).

## 3. Pré-condições
- Projeto existe.
- Se um modelo específico for selecionado (`model_id`), ele deve existir no Catálogo de Modelos da instância e possuir harness do tipo `cli` (`claude` ou `agy`, nunca `litellm`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Agente criado (`version = 1`), atualizado (incrementando `version` se algum campo de execução mudou) ou removido do catálogo.
  - Evento `AGENTS_CHANGED` transmitido via WebSocket `/ws/clients` para o projeto.
- **Em caso de falha:**
  - Nenhuma alteração aplicada; exclusão de agente em uso retorna `409 conflict` com a lista detalhada de onde o agente é usado (`usages`).

## 5. Fluxo Principal
1. O usuário acessa **Propriedades → Agentes** (`/projects/:id/settings/agents`).
2. `AgentCatalog` busca `GET /api/v1/projects/{project_id}/agents`, exibindo campo de busca por nome/descrição (`agentSearch`) e a lista de agentes com versão, modelo, permissões (`can_write`) e contagem de usos (`usage_count`).
3. Para criar um agente, o usuário clica para adicionar, informa nome único no projeto (1–200 chars), descrição, modelo opcional do catálogo (somente harnesses CLI), prompt obrigatório, lista opcional de `skills` únicas (até 200 chars cada), flag `can_write` (**Pode gravar no repositório**, falso por padrão) e comando customizado opcional na seção **Avançado**.
4. O frontend envia `POST /api/v1/projects/{project_id}/agents`.
5. O backend verifica unicidade do nome no projeto, valida `model_id` (recusando `litellm`), salva o agente com `version = 1`, emite `AGENTS_CHANGED` e retorna `201 Created` (`AgentDetail`).
6. Para editar, o usuário altera campos e envia `PATCH /api/v1/projects/{project_id}/agents/{agent_id}`; se qualquer campo em `EXECUTION_FIELDS` (`model_id`, `prompt`, `skills`, `command`, `can_write`) mudar de valor, `agent.version` é incrementado em `+1`.
7. Para excluir, envia `DELETE /api/v1/projects/{project_id}/agents/{agent_id}`; se `usages_for` estiver vazio, o agente é removido e `AGENTS_CHANGED` é emitido.

## 6. Fluxos Alternativos
- **FA01 - Duplicar agente na UI:**
  1. `agentDuplicate` pré-preenche o formulário de criação a partir de um agente existente com nome sugerido único.
- **FA02 - Criar preset `PR writer` (`POST .../presets/pr-writer`):**
  1. Ao habilitar consumo de handoff na coluna `review` (ou acionar a criação do preset), o backend garante de forma idempotente a criação do agente `"PR writer"` (`can_write = true`, focado em `gh pr edit`) sem alterar pipelines automaticamente.
- **FA03 - Limpar modelo via MCP (`update_agent` com `clear_model=true`):**
  1. No MCP, omitir `model_id` preserva o modelo atual do agente; enviar `clear_model=true` envia `model_id: null` retornando o agente ao modelo padrão.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Projeto ou `agent_id` inexistente / pertence a outro projeto | Retorna `404`. |
| `409 conflict` | Nome já usado por outro agente do mesmo projeto | Recusa criação ou renomeação. |
| `409 conflict` | Tentativa de excluir agente ainda referenciado em algum `PipelineStep` | Recusa exclusão retornando `usages` (estágios ou quadros/colunas onde está em uso). |
| `422 validation_error` | Prompt ou nome vazio, skills duplicadas ou > 200 chars, ou `model_id` apontando para harness não-CLI (`litellm`) | Rejeita com erro de validação. |

## 8. Regras de Negócio
- **RN01:** Agentes pertencem ao catálogo do projeto (não existe catálogo global de agentes).
- **RN02:** Por segurança, `can_write` inicia sempre como `false` (somente leitura); liga-se apenas para agentes que realmente devem modificar arquivos, executar pushes ou comandos com efeito externo.
- **RN03:** Cada execução de agente salva um snapshot imutável (`agent_snapshot`) e a `agent_version` vigente no momento do disparo, garantindo rastreabilidade histórica mesmo após edições ou exclusão futura do agente.
- **RN04:** Excluir um agente preserva seus registros históricos em `usage_records` e `agent_runs` (via snapshot e `agent_name`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`, MCP `list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`, WS `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `agents`, `pipeline_steps`, `model_catalog`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/agents.py`, `backend/app/services/agents.py`, `backend/app/services/agent_presets.py`, `backend/app/schemas/agents.py`, `backend/app/models/agent.py`, `frontend/src/pages/AgentsPage.tsx`, `frontend/src/components/agents/AgentCatalog.tsx`, `frontend/src/components/agents/AgentForm.tsx`.
- **Specs e ADRs Relacionados:** `specs/002-agent-catalog/spec.md`, `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, `specs/003-write-agent-permissions/spec.md`, `specs/018-agent-search-field/spec.md`, `docs/adr/f3dacad3-D2-agente-referencia-o-catalogo-por-fk-e-o.md`.
