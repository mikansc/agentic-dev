# UC008 - Gerenciar Catálogo Central de Modelos e Harnesses

## 1. Visão Geral
- **ID:** UC008
- **Domínio:** Configurações da Instância, Provedores e Modelos
- **Objetivo:** Manter o catálogo central de modelos da instância, definindo título, identificador único por harness, tipo de execução (`harness`), modo de extração estruturada (`instructor_mode`), perfil de provedor e preços por milhão de tokens, propagando alterações atomicamente para todos os agentes vinculados.
- **Superfícies de Acesso:** Interface Web (`/settings/models`), API REST (`GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`), MCP (`list_models`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (com permissão `settings.manage`) para criação/edição/exclusão; qualquer usuário autenticado para consulta.
- **Atores Secundários:** Agentes dos projetos, Configurações Globais (`structured_output_model_id`).
- **Pré-condições de Permissão:** Listagem de modelos e harnesses é pública para usuários autenticados; escrita e consulta de `/models/{id}/usage` exigem `settings.manage`.

## 3. Pré-condições
- Usuário autenticado acessando `/settings/models` ou API/MCP.
- Para modelos que exigem Perfil de Provedor (`litellm`), o perfil já deve existir em `provider_profiles`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro em `model_catalog` criado, atualizado ou removido atomicamente sob lock de linha.
  - Em edições ou exclusões que afetem agentes vinculados, evento WebSocket `AGENTS_CHANGED` é transmitido para cada projeto afetado.
  - Ao excluir modelo em uso por agentes, `agents.model_id` volta a `NULL` (modelo padrão) e, se aplicável, `app_settings.structured_output_model_id` é limpo.
- **Em caso de falha:**
  - Catálogo e vínculos de agentes permanecem consistentes.

## 5. Fluxo Principal
1. O usuário abre **Configurações → Modelos** (`/settings/models`), que consulta `GET /api/v1/models` e `GET /api/v1/harnesses` exibindo título, identificador, harness (`CLI Claude + Plataforma`, `CLI Antigravity (agy)`, `Exclusivo da Plataforma (API)`), modo de extração, perfil vinculado, preços entrada/saída por 1M tokens e quantidade de agentes vinculados.
2. Para cadastrar um novo modelo, o administrador clica em **Novo modelo**, escolhe o `harness` (`claude`, `agy` ou `litellm`), define título único, identificador único dentro do harness (não pode iniciar com `-`), `instructor_mode` (`auto`, `tools`, `json`, `md_json`), perfil de provedor compatível e par opcional de preços (`input_price_per_mtok`, `output_price_per_mtok`).
3. O backend valida a política de perfil do harness (`optional` Anthropic para `claude`; `none` para `agy`; `required` qualquer provedor para `litellm`), unicidade e salva via `POST /api/v1/models`.
4. Para editar, o administrador seleciona editar; `harness` é exibido somente leitura (imutável após criação). Se o modelo tiver agentes vinculados, consulta `GET /api/v1/models/{model_id}/usage` para avisar o impacto e envia `PATCH /api/v1/models/{model_id}`, atualizando também `agents.model` legado em sincronia na mesma transação e emitindo `AGENTS_CHANGED`.
5. Para excluir, envia `DELETE /api/v1/models/{model_id}`; se estiver em uso por agentes ou por configurações globais, precisa confirmar digitando o título exato (`confirm_title`).

## 6. Fluxos Alternativos
- **FA01 - Exclusão sem uso prévio:**
  1. Quando `usage_count == 0` e não selecionado em configurações globais, a exclusão é imediata sem exigir `confirm_title`.
- **FA02 - Consulta via MCP (`list_models`):**
  1. Clientes MCP listam paginadamente os modelos cadastrados com `id`, `title`, `identifier`, `harness` e `instructor_mode`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem `settings.manage` tenta criar, editar, excluir ou consultar `/usage` | Recusa operação; UI exibe página em modo somente leitura. |
| `404 not_found` | `model_id` inexistente | Retorna erro de modelo não encontrado. |
| `409 conflict` | Título já em uso ou par `(harness, identifier)` já existente | Recusa duplicidade no catálogo. |
| `409 model_in_use` | Exclusão de modelo em uso sem enviar `confirm_title` igual ao título exato | Retorna `usages` e `used_in_settings` solicitando confirmação explícita. |
| `409 model_used_in_settings` | Tentativa de remover `provider_profile_id` enquanto modelo é o padrão em `AppSettings` | Bloqueia remoção do perfil exigindo desvinculação nas configurações globais primeiro. |
| `422 validation_error` | Identificador iniciado com `-`, apenas um preço preenchido, ou perfil incompatível com o harness | Rejeita payload inválido. |

## 8. Regras de Negócio
- **RN01:** O campo `harness` é fixado na criação do modelo e não pode ser alterado em edições subsequentes.
- **RN02:** Políticas por harness: `claude` aceita perfil `Anthropic` ou nenhum (login local do CLI) e roda no Runner + Plataforma; `agy` não aceita perfil de provedor (`profile_policy = "none"`) e usa login local do CLI `agy`; `litellm` exige Perfil de Provedor (`profile_policy = "required"`), roda exclusivamente na Plataforma e não pode ser atribuído a agentes de projeto.
- **RN03:** Preços de input e output por milhão de tokens devem ser preenchidos em par (ambos informados ou ambos nulos) e são usados pelo backend para calcular custo de chamadas não-Anthropic ou chamadas da plataforma.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`, MCP `list_models`, WS `AGENTS_CHANGED`.
- **Modelos / Tabelas Principais:** `model_catalog`, `agents`, `app_settings`, `provider_profiles`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/models.py`, `backend/app/api/v1/harnesses.py`, `backend/app/core/harnesses.py`, `backend/app/services/model_catalog.py`, `backend/app/schemas/model_catalog.py`, `frontend/src/pages/ModelsPage.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`, `frontend/src/components/settings/ModelFormDialog.tsx`, `frontend/src/components/settings/ModelDeleteDialog.tsx`.
- **Specs e ADRs Relacionados:** `specs/034-structured-output-recovery/spec.md`, `specs/035-multi-cli-harnesses/spec.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f3dacad3-D1-tabela-model-catalog-para-o-catalogo-da.md`, `docs/adr/f3dacad3-D5-edicao-e-exclusao-atomicas-com-trava-na.md`, `docs/adr/4afdc702-D2-perfil-precos-e-modelos-nao-anthropic-no.md`.
