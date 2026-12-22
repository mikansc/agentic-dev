# UC013 - Gerenciar Catálogo de Agentes do Projeto

## 1. Visão Geral
- **ID:** UC013
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Cadastrar, buscar, duplicar, editar (com versionamento automático em alterações de execução), promover a global e excluir agentes pertencentes ao catálogo de um projeto ou ao catálogo global compartilhado entre projetos, além de instanciar o preset `PR writer`.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings/agents`), API REST (`GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`), MCP (`list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Catálogo de Modelos (`model_catalog`), Pipelines de Coluna e de Projeto, Navegadores conectados (`AGENTS_CHANGED`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar ou gerenciar agentes do projeto (requer escopo `write` em PAT/MCP para mutações).

## 3. Pré-condições
- Projeto existe.
- Se um modelo específico for selecionado (`model_id`), ele deve existir no Catálogo de Modelos da instância e possuir harness do tipo `cli` (`claude` ou `agy`, nunca `litellm`).
- Se um nível de esforço (`effort`) for informado, o agente deve possuir `model_id` definido e o valor deve estar contido em `available_efforts` desse modelo.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Agente criado (`version = 1`, local ao projeto ou global com `project_id = null`), atualizado (incrementando `version` se algum campo de execução mudou), promovido a global (`is_global: true`, sem incrementar `version`) ou removido do catálogo.
  - Evento `AGENTS_CHANGED` transmitido via WebSocket `/ws/clients` para o projeto (ou para todos os projetos conectados quando o agente for global, incluindo criação, edição, promoção e exclusão).
- **Em caso de falha:**
  - Nenhuma alteração aplicada; exclusão de agente em uso retorna `409 conflict` com a lista detalhada de onde o agente é usado (`usages`).

## 5. Fluxo Principal
1. O usuário acessa **Propriedades → Agentes** (`/projects/:id/settings/agents`).
2. `AgentCatalog` busca `GET /api/v1/projects/{project_id}/agents`, retornando agentes do projeto e agentes globais em ordem alfabética única (desempate com globais primeiro) e `usage_count` restrito aos passos do projeto atual, exibindo campo de busca textual e filtro rápido de escopo (`Todos`, `Do projeto`, `Globais`) combinados em memória (`agentSearch`), além da lista de agentes com selo `GlobalBadge` apenas nos globais (distinguindo homônimos locais e globais), versão, modelo, harness, badge de esforço (quando configurado), permissões (`can_write`) e contagem de usos (`usage_count`).
3. Para criar um agente, o usuário clica para adicionar, informa nome único no escopo escolhido (no projeto ou globalmente quando `is_global = true`, 1–200 chars), descrição, modelo opcional do catálogo (somente harnesses CLI), nível de **Esforço** opcional (`Nenhum (padrão da CLI)` ou um dos níveis em `available_efforts` do modelo, oculto se não houver modelo ou se a lista do modelo for vazia), **Modelo de fallback** opcional (somente harnesses CLI, podendo ser de outro provedor) com **Esforço do fallback** opcional entre os `available_efforts` dele (ambos ocultos quando há comando customizado, e o formulário avisa quando o fallback é igual ao modelo principal), prompt obrigatório, lista opcional de `skills` únicas (até 200 chars cada), flag `can_write` (**Pode gravar no repositório**, falso por padrão) e comando customizado opcional na seção **Avançado**.
4. O frontend envia `POST /api/v1/projects/{project_id}/agents` (opcionalmente com `is_global: true`).
5. O backend verifica unicidade do nome no escopo (`(project_id, name)` para locais ou `name` globalmente para `is_global = true`, permitindo que um local e um global tenham o mesmo nome), valida `model_id` (recusando `litellm`) e `effort` contra `model.available_efforts` (`_validate_effort`), valida `fallback_model_id` e `fallback_effort` com as mesmas regras e ainda recusa fallback igual ao modelo principal ou combinado com comando customizado, salva o agente com `version = 1`, emite `AGENTS_CHANGED` (para todos os projetos conectados se global) e retorna `201 Created` (`AgentDetail`).
6. Para editar ou promover, o usuário altera campos e envia `PATCH /api/v1/projects/{project_id}/agents/{agent_id}`; enviar `is_global: true` em agente local promove-o unilateralmente (`project_id = null`, sem incrementar `version`, validando unicidade global do nome), enquanto `is_global: false` em agente global é rejeitado com `422`. Se `model_id` mudar sem envio explícito de `effort` compatível (ou ao limpar o modelo), `agent.effort` é automaticamente limpo para `null`; e se qualquer campo em `EXECUTION_FIELDS` (`model_id`, `prompt`, `skills`, `command`, `can_write`, `effort`, `fallback_model_id`, `fallback_effort`) mudar de valor, `agent.version` é incrementado em `+1`.
7. Para excluir, envia `DELETE /api/v1/projects/{project_id}/agents/{agent_id}`; se `usages_for` estiver vazio, o agente é removido e `AGENTS_CHANGED` é emitido (para todos os projetos conectados se o agente era global). Caso contrário (`409 conflict`), o catálogo exibe mensagem de bloqueio identificando os pipelines/colunas em uso e, quando pertencem a outros projetos, o nome do projeto bloqueador (`usageLabel`).

## 6. Fluxos Alternativos
- **FA01 - Duplicar agente na UI:**
  1. `agentDuplicate` pré-preenche o formulário de criação a partir de um agente existente com nome sugerido único e copia `effort` apenas se o modelo de origem ainda oferecer aquele nível (`duplicateEffort`).
- **FA02 - Criar preset `PR writer` (`POST .../presets/pr-writer`):**
  1. Ao habilitar consumo de handoff na coluna `review` (ou acionar a criação do preset), o backend garante de forma idempotente a criação do agente `"PR writer"` (`can_write = true`, focado em `gh pr edit`) sem alterar pipelines automaticamente.
- **FA03 - Limpar modelo via MCP (`update_agent` com `clear_model=true`):**
  1. No MCP, omitir `model_id` preserva o modelo atual do agente; enviar `clear_model=true` envia `model_id: null` retornando o agente ao modelo padrão (e limpando eventual `effort` associado).
- **FA04 - Resiliência a catálogo offline ou esforço órfão no formulário:**
  1. Se a listagem do catálogo falhar ao abrir a edição, ou o nível salvo no agente não constar mais na lista atual do modelo, `AgentForm` mantém o valor salvo selecionável no campo **Esforço** para não apagá-lo silenciosamente ao salvar outros campos; ao trocar de modelo no formulário, um esforço incompatível com o novo modelo é limpo.
- **FA05 - Configurar modelo de fallback via MCP (`create_agent` / `update_agent`):**
  1. `create_agent` aceita `fallback_model_id` e `fallback_effort`; `update_agent` aceita também `clear_fallback_model=true` e `clear_fallback_effort=true`, que enviam `fallback_model_id: null` e `fallback_effort: null` (`keep_null`). Combinar `clear_fallback_model` com `fallback_model_id` ou `clear_fallback_effort` com `fallback_effort` é recusado no MCP com `validacao` sem chamar a API (`mcp-server/tests/contract/test_tools.py::test_update_agent_refuses_fallback_value_with_its_clear_flag`); as demais regras do fallback são as da API REST (`mcp-server/tests/integration/test_flows.py::test_us4_agent_fallback_rules_come_from_the_api`).
- **FA06 - Troca de modelo de fallback ou comando customizado:**
  1. Trocar `fallback_model_id` sem enviar `fallback_effort` limpa um esforço do fallback que o novo modelo não oferece; definir comando customizado em agente com fallback limpa `fallback_model_id` e `fallback_effort` (`backend/tests/test_agents.py::test_fallback_effort_validation_and_auto_clear_on_model_switch`, `backend/tests/test_agents.py::test_fallback_and_custom_command_rules`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Projeto inexistente ou `agent_id` inexistente / local de outro projeto | Retorna `404`. |
| `409 conflict` | Nome já usado por outro agente no mesmo escopo (projeto atual para locais, ou catálogo global para globais/promoção) | Recusa criação, renomeação ou promoção. |
| `409 conflict` | Tentativa de excluir agente ainda referenciado em algum `PipelineStep` | Recusa exclusão retornando `usages` (estágios ou quadros/colunas onde está em uso); na UI, `usageLabel` exibe o nome do projeto junto ao pipeline quando o uso ocorre em outro projeto. |
| `422 validation_error` | Prompt ou nome vazio, skills duplicadas ou > 200 chars, `model_id` apontando para harness não-CLI (`litellm`), `effort` enviado sem `model_id` ou fora de `model.available_efforts`, ou `is_global: false` enviado para agente global | Rejeita com erro de validação. |
| `422 validation_error` | `fallback_model_id` inexistente ou de harness não-CLI, `fallback_effort` sem modelo de fallback ou fora dos `available_efforts` dele, fallback igual ao modelo principal efetivo, ou `fallback_model_id`/`fallback_effort` enviados com comando customizado | Rejeita com erro de validação em `body.fallback_model_id` ou `body.fallback_effort` (`backend/app/services/agents.py`, `backend/tests/test_agents.py::test_fallback_model_rejects_unknown_and_non_cli_harness`, `backend/tests/test_agents.py::test_fallback_same_as_explicit_primary_model_rejected`, `backend/tests/test_agents.py::test_fallback_and_custom_command_rules`). |
| MCP `validacao` (sem chamada à API) | `update_agent` com `clear_fallback_model=true` e `fallback_model_id`, ou `clear_fallback_effort=true` e `fallback_effort` | Retorna `validacao` indicando a flag em `detalhes.campos` (`mcp-server/agentic_mcp/tools/config.py`). |

## 8. Regras de Negócio
- **RN01:** Agentes podem ser locais ao projeto (`project_id` preenchido, `is_global = false`) ou globais (`project_id = null`, `is_global = true`). A promoção é unilateral (`local → global`) e preserva `id`, `version`, `Agent.snapshot()`, `AgentRun` e `UsageRecord`. Excluir um projeto remove seus agentes locais e preserva os globais.
- **RN02:** Por segurança, `can_write` inicia sempre como `false` (somente leitura); liga-se apenas para agentes que realmente devem modificar arquivos, executar pushes ou comandos com efeito externo.
- **RN03:** Cada execução de agente salva um snapshot imutável (`agent_snapshot`, incluindo `effort`) e a `agent_version` vigente no momento do disparo, garantindo rastreabilidade histórica mesmo após edições ou exclusão futura do agente.
- **RN04:** Excluir um agente preserva seus registros históricos em `usage_records` e `agent_runs` (via snapshot e `agent_name`).
- **RN05:** `Agent.effort` integra `EXECUTION_FIELDS` (sua alteração direta incrementa `Agent.version` em `+1`), enquanto `effort = null` delega o nível de raciocínio ao padrão da CLI.
- **RN06:** O modelo de fallback é opcional, único por agente, de harness CLI, diferente do modelo principal e incompatível com comando customizado; `fallback_effort` exige modelo de fallback e pertence aos `available_efforts` dele. `fallback_model_id` e `fallback_effort` integram `EXECUTION_FIELDS` (`backend/app/models/agent.py`) e aparecem em `AgentRead` (`fallback_model_id`, `fallback_model`, `fallback_effort`), lidos também por MCP `list_agents` e `get_agent`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/agents`, `POST /api/v1/projects/{project_id}/agents/presets/pr-writer`, `GET/PATCH/DELETE /api/v1/projects/{project_id}/agents/{agent_id}`, MCP `list_agents`, `get_agent`, `create_agent`, `update_agent`, `delete_agent`, WS `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `agents`, `pipeline_steps`, `model_catalog`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/agents.py`, `backend/app/services/agents.py`, `backend/app/services/agent_presets.py`, `backend/app/schemas/agents.py`, `backend/app/models/agent.py`, `frontend/src/pages/AgentsPage.tsx`, `frontend/src/components/agents/AgentCatalog.tsx`, `frontend/src/components/agents/GlobalBadge.tsx`, `frontend/src/components/agents/agentSearch.ts`, `frontend/src/components/agents/AgentForm.tsx`, `frontend/src/components/agents/agentDuplicate.ts`, `frontend/src/types/api.ts`, `mcp-server/agentic_mcp/tools/config.py`, `mcp-server/agentic_mcp/tools/read.py`, `backend/tests/test_agents.py`, `mcp-server/tests/integration/test_flows.py`.
- **Specs e ADRs Relacionados:** `specs/002-agent-catalog/spec.md`, `specs/002-agent-catalog/adr-0001-agent-catalog-readonly-runs.md`, `specs/003-write-agent-permissions/spec.md`, `specs/018-agent-search-field/spec.md`, `docs/adr/f3dacad3-D2-agente-referencia-o-catalogo-por-fk-e-o.md`, `docs/adr/f075e931-D2-colunas-de-esforco-no-modelo-e-no-agente.md`, `docs/adr/f075e931-D6-esforco-do-agente-validado-contra-o-mode.md`, `docs/adr/49b8092f-D1-modelo-agent-com-project-id-anulavel-e-i.md`, `docs/adr/49b8092f-D2-contratos-rest-listagem-unificada-e-prom.md`, `docs/adr/49b8092f-D3-contrato-usage-multi-projeto-e-bloqueio.md`, `docs/adr/49b8092f-D5-broadcast-websocket-de-agentschanged-par.md`.
