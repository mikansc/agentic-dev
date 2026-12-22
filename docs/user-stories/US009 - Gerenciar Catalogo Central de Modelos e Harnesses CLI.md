# US009 - Gerenciar Catálogo Central de Modelos e Harnesses CLI

## 1. Identificação e Enquadramento
- **ID:** US009
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/models`), API REST (`GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`), MCP (`list_models`), WebSocket (`AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC008](../use-cases/UC008%20-%20Gerenciar%20Catalogo%20Central%20de%20Modelos%20e%20Harnesses.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** manter um catálogo central de modelos especificando harness (`claude`, `agy` ou `litellm`), identificador, níveis de esforço aceitos (`available_efforts`), modo estruturado, perfil de provedor e preços por milhão de tokens,
> **Para que** membros selecionem modelos padronizados nos agentes sem erros de digitação, com roteamento correto para CLIs do Runner e cálculo preciso de custos.

## 3. Contexto e Motivação
- Anteriormente o campo `model` era texto livre em cada agente, dificultando padronização, suporte a múltiplos CLIs (`agy`, `claude`) e modelos exclusivos da plataforma (`litellm`) com tabela de preços (`docs/adr/f3dacad3-*`, `specs/035-multi-cli-harnesses`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Cadastro respeitando política e níveis de esforço do harness escolhido
- **Dado** um administrador em `/settings/models`,
- **Quando** clica em **Novo modelo**, escolhe `harness` (`claude`, `agy` ou `litellm`), título único, `identifier` único dentro do harness (não iniciado por `-`), marca opcionalmente os **Níveis de esforço** (`available_efforts` dentre os declarados em `GET /api/v1/harnesses`; oculto para `litellm`), `instructor_mode` e par opcional de preços (`input_price_per_mtok`, `output_price_per_mtok`),
- **Então** o backend valida a política do perfil de provedor (`optional` Anthropic para `claude`; `none` para `agy`; `required` para `litellm`), valida e ordena `available_efforts` na ordem canônica do registry (`low`, `medium`, `high`, `xhigh`, `max`) e persiste o modelo exibindo os níveis na coluna **Esforços**.

### CA02 - Edição atômica com propagação aos agentes vinculados e ajuste de esforço
- **Dado** um modelo já usado por agentes em projetos,
- **Quando** o administrador edita título, identificador, preços ou `available_efforts` (mantendo `harness` imutável) via `PATCH /api/v1/models/{model_id}`,
- **Então** apenas mudanças de `identifier` ou `provider_profile_id` abrem diálogo de impacto (listando agentes principais e de fallback, estes com o sufixo `(fallback)`) e incrementam `Agent.version` de todos os agentes vinculados como principal ou fallback; ao remover níveis de `available_efforts`, o backend limpa `agents.effort = NULL` (vínculo principal) e `agents.fallback_effort = NULL` (vínculo de fallback) incompatíveis na mesma transação **sem incrementar `Agent.version`**, retorna `adjusted_agents` (agentes ajustados) (exibido em aviso no modal antes de fechar), atualiza `agents.model` legado quando aplicável e transmite `AGENTS_CHANGED` via WebSocket para os projetos afetados.

### CA03 - Exclusão segura com confirmação explícita quando em uso
- **Dado** um modelo em uso por agentes ou configurado em `AppSettings.structured_output_model_id`,
- **Quando** o administrador solicita exclusão,
- **Então** `GET /models/{id}/usage` e `DELETE` (`409 model_in_use`) listam os vínculos com `role` (`"primary"` ou `"fallback"`, agentes globais sob **Globais**) e exigem confirmação digitando o título exato (`confirm_title`); ao confirmar, vínculos principais limpam `agents.model_id` e `agents.effort` (modelo padrão), vínculos de fallback limpam `agents.fallback_model_id` e `agents.fallback_effort`, cada agente afetado recebe `version + 1`, `AppSettings` é limpo se aplicável e os projetos recebem `AGENTS_CHANGED`.

## 5. Regras e Restrições de Negócio
- **RN01:** O `harness` é imutável após a criação do modelo.
- **RN02:** Modelos `litellm` rodam exclusivamente na plataforma (ex.: recuperação estruturada) e não podem ser atribuídos a agentes executados no Runner.
- **RN03:** Preços de entrada e saída devem ser informados em par ou ambos omitidos (`422 validation_error` caso apenas um seja informado).
- **RN04:** Os níveis de esforço disponíveis por harness são declarados no registry (`low`, `medium`, `high`, `xhigh`, `max` para `claude` e `agy`; lista vazia para `litellm`) e configurados por modelo de forma *opt-in* (`[]` desabilita seleção explícita nos agentes).
- **RN05:** Via MCP, `list_models` devolve `available_efforts` de cada modelo junto de `id`, `title`, `identifier`, `harness` e `instructor_mode`, permitindo a assistentes externos escolher um `fallback_effort` válido em `create_agent`/`update_agent` (as tools MCP não configuram o `effort` do modelo principal) (`mcp-server/tests/contract/test_tools.py::test_list_models_returns_a_page_of_summaries`).

## 6. Cenários de Borda e Segurança
- **CB01 - Prevenção de injeção de flags CLI:** Identificadores começando com `-` são recusados em `422` antes de chegarem a comandos CLI.
- **CB02 - Remoção de perfil enquanto modelo está nas Configurações Globais:** `409 model_used_in_settings` bloqueia desvincular `provider_profile_id` enquanto o modelo for padrão global.
- **CB03 - Níveis de esforço inválidos ou em harness incompatível:** Enviar nível desconhecido ou `available_efforts` não vazio para `litellm` retorna `422 validation_error`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD completo em `/settings/models`, políticas de harness, seleção e normalização de `available_efforts` com ajuste automático de agentes, propagação `AGENTS_CHANGED`, confirmação por título em exclusão e MCP `list_models`.
- **Referências no Código:** `backend/app/api/v1/models.py`, `backend/app/api/v1/harnesses.py`, `backend/app/core/harnesses.py`, `backend/app/services/model_catalog.py`, `frontend/src/pages/ModelsPage.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`, `frontend/src/components/settings/ModelFormDialog.tsx`, `frontend/src/components/settings/modelRules.ts`, `mcp-server/agentic_mcp/tools/read.py`.
- **Specs e ADRs Associados:** `specs/035-multi-cli-harnesses/spec.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f3dacad3-D1-tabela-model-catalog-para-o-catalogo-da.md`, `docs/adr/f3dacad3-D5-edicao-e-exclusao-atomicas-com-trava-na.md`, `docs/adr/f075e931-D1-niveis-de-esforco-declarados-no-registry.md`, `docs/adr/f075e931-D2-colunas-de-esforco-no-modelo-e-no-agente.md`, `docs/adr/f075e931-D4-remocao-de-nivel-ajusta-agentes-sem-dial.md`.
