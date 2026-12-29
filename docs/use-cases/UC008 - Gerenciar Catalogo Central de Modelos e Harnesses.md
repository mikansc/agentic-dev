# UC008 - Gerenciar Catálogo Central de Modelos e Harnesses

## 1. Visão Geral
- **ID:** UC008
- **Domínio:** Configurações da Instância, Provedores e Modelos
- **Objetivo:** Manter o catálogo central de modelos da instância, definindo título, identificador único por harness, tipo de execução (`harness`), níveis de esforço disponíveis (`available_efforts`), modo de extração estruturada (`instructor_mode`), perfil de provedor e preços por milhão de tokens, propagando alterações atomicamente para todos os agentes vinculados.
- **Superfícies de Acesso:** Interface Web (`/settings/models`), API REST (`GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`), MCP (`list_models`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (com permissão `settings.manage`) para criação/edição/exclusão; qualquer usuário autenticado para consulta.
- **Atores Secundários:** Agentes dos projetos, agentes globais (`project_id = NULL`), Configurações Globais (`structured_output_model_id`).
- **Pré-condições de Permissão:** Listagem de modelos e harnesses é pública para usuários autenticados; escrita e consulta de `/models/{id}/usage` exigem `settings.manage`.

## 3. Pré-condições
- Usuário autenticado acessando `/settings/models` ou API/MCP.
- Para modelos que exigem Perfil de Provedor (`litellm`), o perfil já deve existir em `provider_profiles`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro em `model_catalog` criado, atualizado ou removido atomicamente sob lock de linha.
  - Em edições ou exclusões que afetem agentes vinculados, evento WebSocket `AGENTS_CHANGED` é transmitido para cada projeto afetado (ou para todos os projetos conectados via `broadcast_all_projects` quando houver ao menos um agente global afetado).
  - Agentes vinculados incluem os que usam o modelo como principal (`agents.model_id`) e como fallback (`agents.fallback_model_id`); cada vínculo aparece em `GET /api/v1/models/{model_id}/usage` e no `409 model_in_use` com `role` (`"primary"` ou `"fallback"`), e `usage_count` conta agentes distintos (`backend/app/services/model_catalog.py`, `backend/tests/test_models_api.py::test_usage_and_list_report_fallback_links_with_their_role`).
  - Ao editar `identifier` ou `provider_profile_id`, todo agente vinculado como principal ou fallback recebe `version + 1` uma única vez (`backend/tests/test_models_api.py::test_changing_identifier_or_profile_bumps_fallback_agents_and_broadcasts`).
  - Ao editar `available_efforts` removendo níveis em uso por agentes vinculados, `agents.effort` (vínculo principal) e `agents.fallback_effort` (vínculo de fallback) incompatíveis são limpos (`NULL`) na mesma transação sem incrementar `Agent.version`, retornando em `adjusted_agents` a quantidade de agentes ajustados e emitindo `AGENTS_CHANGED` aos projetos afetados (`backend/tests/test_models_api.py::test_removing_a_level_clears_incompatible_fallback_efforts_without_bumping_versions`).
  - Ao excluir modelo em uso por agentes, vínculos principais limpam `agents.model_id` e `agents.effort` (modelo padrão), vínculos de fallback limpam `agents.fallback_model_id` e `agents.fallback_effort` (agente fica sem fallback), cada agente afetado recebe `version + 1` e, se aplicável, `app_settings.structured_output_model_id` é limpo (`backend/tests/test_models_api.py::test_deleting_a_model_used_as_fallback_requires_the_title_and_clears_only_the_fallback`).
- **Em caso de falha:**
  - Catálogo e vínculos de agentes permanecem consistentes.

## 5. Fluxo Principal
1. O usuário abre **Configurações → Modelos** (`/settings/models`), que consulta `GET /api/v1/models` e `GET /api/v1/harnesses` exibindo título, identificador, harness (`CLI Claude + Plataforma`, `CLI Antigravity (agy)`, `CLI Codex (codex)`, `Exclusivo da Plataforma (API)`), modo de extração, coluna **Esforços** (níveis na ordem canônica ou `—`), perfil vinculado, preços entrada/saída por 1M tokens e quantidade de agentes vinculados.
2. Para cadastrar um novo modelo, o administrador clica em **Novo modelo**, escolhe o `harness` (`claude`, `agy`, `codex` ou `litellm`), define título único, identificador único dentro do harness (não pode iniciar com `-`), marca opcionalmente os **Níveis de esforço** (`available_efforts` dentre os declarados pelo harness em `effort_levels`; oculto para `litellm`), `instructor_mode` (`auto`, `tools`, `json`, `md_json`), perfil de provedor compatível e par opcional de preços (`input_price_per_mtok`, `output_price_per_mtok`).
3. O backend valida a política de perfil do harness (`optional` Anthropic para `claude`; `none` para `agy` e `codex`; `required` qualquer provedor para `litellm`), valida e normaliza `available_efforts` contra `HARNESS_REGISTRY` (removendo duplicatas e ordenando na ordem canônica), verifica unicidade e salva via `POST /api/v1/models`.
4. Para editar, o administrador seleciona editar; `harness` é exibido somente leitura (imutável após criação). Alterações de `identifier` ou `provider_profile_id` em modelo em uso consultam `GET /api/v1/models/{model_id}/usage` (incluindo agentes globais com `project_id = null` exibidos sob **Globais** e agentes de fallback marcados com o sufixo `(fallback)`) e exigem confirmação em `ModelImpactDialog`, cujo texto cita o papel do modelo (principal, fallback ou ambos); já alterações apenas em título, `instructor_mode`, preços ou `available_efforts` salvam diretamente via `PATCH /api/v1/models/{model_id}`, atualizando também `agents.model` legado e limpando `agents.effort` (vínculo principal) e `agents.fallback_effort` (vínculo de fallback) de agentes cujo nível foi removido (sem subir `Agent.version`) e emitindo `AGENTS_CHANGED`. Se `adjusted_agents > 0`, o modal permanece aberto exibindo aviso com a contagem de agentes ajustados antes de fechar.
5. Para excluir, envia `DELETE /api/v1/models/{model_id}`; se estiver em uso por agentes como principal ou fallback (locais ou globais, listados sob **Globais** com resumo de uso e o sufixo `(fallback)` nos vínculos de fallback) ou por configurações globais, precisa confirmar digitando o título exato (`confirm_title`). O `ModelDeleteDialog` informa que agentes principais voltam ao modelo padrão e que agentes de fallback ficam sem modelo de fallback.

## 6. Fluxos Alternativos
- **FA01 - Exclusão sem uso prévio:**
  1. Quando `usage_count == 0` e não selecionado em configurações globais, a exclusão é imediata sem exigir `confirm_title`.
- **FA02 - Consulta via MCP (`list_models`):**
  1. Clientes MCP listam paginadamente os modelos cadastrados com `id`, `title`, `identifier`, `harness`, `instructor_mode` e `available_efforts` (`MODEL_FIELDS` em `mcp-server/agentic_mcp/tools/read.py`), para escolher um `fallback_effort` válido em `create_agent` e `update_agent` (as tools MCP não configuram o `effort` do modelo principal); apenas modelos de harness CLI (`claude`, `agy`) servem como `model_id` ou `fallback_model_id` (`mcp-server/tests/contract/test_tools.py::test_list_models_returns_a_page_of_summaries`).
- **FA03 - Limpeza parcial ou total de `available_efforts` na edição:**
  1. Em `PATCH /api/v1/models/{model_id}`, omitir `available_efforts` (`null`) preserva a lista atual e enviar `[]` limpa todos os níveis do modelo, ajustando os agentes afetados para executarem com o padrão da CLI.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem `settings.manage` tenta criar, editar, excluir ou consultar `/usage` | Recusa operação; UI exibe página em modo somente leitura. |
| `404 not_found` | `model_id` inexistente | Retorna erro de modelo não encontrado. |
| `409 conflict` | Título já em uso ou par `(harness, identifier)` já existente | Recusa duplicidade no catálogo. |
| `409 model_in_use` | Exclusão de modelo em uso (como principal, fallback ou em configurações globais) sem enviar `confirm_title` | Retorna `usages` (cada item com `role`) e `used_in_settings` solicitando confirmação explícita (`backend/app/services/model_catalog.py`, `backend/tests/test_models_api.py`). |
| `409 model_used_in_settings` | Tentativa de remover `provider_profile_id` enquanto modelo é o padrão em `AppSettings` | Bloqueia remoção do perfil exigindo desvinculação nas configurações globais primeiro. |
| `422 validation_error` | Identificador iniciado com `-`, apenas um preço preenchido, perfil incompatível com o harness, nível de esforço desconhecido ou `available_efforts` não vazio para `litellm` | Rejeita payload inválido. |

## 8. Regras de Negócio
- **RN01:** O campo `harness` é fixado na criação do modelo e não pode ser alterado em edições subsequentes.
- **RN02:** Políticas por harness: `claude` aceita perfil `Anthropic` ou nenhum (login local do CLI) e roda no Runner + Plataforma; `agy` não aceita perfil de provedor (`profile_policy = "none"`) e usa login local do CLI `agy`; `codex` também não aceita perfil (`profile_policy = "none"`), exige o protocolo 24 do Runner e usa o login local do CLI `codex` (`codex login`); `litellm` exige Perfil de Provedor (`profile_policy = "required"`), roda exclusivamente na Plataforma e não pode ser atribuído a agentes de projeto.
- **RN03:** Preços de input e output por milhão de tokens devem ser preenchidos em par (ambos informados ou ambos nulos) e são usados pelo backend para calcular custo de chamadas não-Anthropic ou chamadas da plataforma.
- **RN04:** Os níveis de esforço aceitos são declarados por harness em `HARNESS_REGISTRY` (`low`, `medium`, `high`, `xhigh`, `max` para `claude` e `agy`; `none`, `minimal`, `low`, `medium`, `high` e `xhigh` para `codex`; lista vazia para `litellm`), na ordem canônica de exibição e persistência; por modelo, a lista `available_efforts` é *opt-in* (`[]` desabilita seleção explícita nos agentes).
- **RN05:** Remover um nível em `available_efforts` limpa `agents.effort = NULL` (vínculo principal) e `agents.fallback_effort = NULL` (vínculo de fallback) nos agentes vinculados que o utilizavam na mesma transação sem incrementar `Agent.version` nem abrir diálogo de impacto.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`, MCP `list_models`, WS `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `model_catalog`, `agents`, `app_settings`, `provider_profiles`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/models.py`, `backend/app/api/v1/harnesses.py`, `backend/app/core/harnesses.py`, `backend/app/services/model_catalog.py`, `backend/app/schemas/model_catalog.py`, `frontend/src/pages/ModelsPage.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`, `frontend/src/components/settings/ModelFormDialog.tsx`, `frontend/src/components/settings/ModelDeleteDialog.tsx`, `frontend/src/components/settings/modelRules.ts`, `mcp-server/agentic_mcp/tools/read.py`.
- **Specs e ADRs Relacionados:** `specs/034-structured-output-recovery/spec.md`, `specs/035-multi-cli-harnesses/spec.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f3dacad3-D1-tabela-model-catalog-para-o-catalogo-da.md`, `docs/adr/f3dacad3-D5-edicao-e-exclusao-atomicas-com-trava-na.md`, `docs/adr/4afdc702-D2-perfil-precos-e-modelos-nao-anthropic-no.md`, `docs/adr/f075e931-D1-niveis-de-esforco-declarados-no-registry.md`, `docs/adr/f075e931-D2-colunas-de-esforco-no-modelo-e-no-agente.md`, `docs/adr/f075e931-D4-remocao-de-nivel-ajusta-agentes-sem-dial.md`, `docs/adr/49b8092f-D6-suporte-a-agentes-globais-no-catalogo-de.md`.
