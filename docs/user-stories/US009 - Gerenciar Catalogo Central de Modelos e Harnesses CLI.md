# US009 - Gerenciar Catálogo Central de Modelos e Harnesses CLI

## 1. Identificação e Enquadramento
- **ID:** US009
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/models`), API REST (`GET /api/v1/harnesses`, `GET/POST /api/v1/models`, `PATCH/DELETE /api/v1/models/{model_id}`, `GET /api/v1/models/{model_id}/usage`), MCP (`list_models`), WebSocket (`AGENTS_CHANGED`)
- **Casos de Uso Relacionados:** [UC008](../use-cases/UC008%20-%20Gerenciar%20Catalogo%20Central%20de%20Modelos%20e%20Harnesses.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** manter um catálogo central de modelos especificando harness (`claude`, `agy` ou `litellm`), identificador, modo estruturado, perfil de provedor e preços por milhão de tokens,
> **Para que** membros selecionem modelos padronizados nos agentes sem erros de digitação, com roteamento correto para CLIs do Runner e cálculo preciso de custos.

## 3. Contexto e Motivação
- Anteriormente o campo `model` era texto livre em cada agente, dificultando padronização, suporte a múltiplos CLIs (`agy`, `claude`) e modelos exclusivos da plataforma (`litellm`) com tabela de preços (`docs/adr/f3dacad3-*`, `specs/035-multi-cli-harnesses`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Cadastro respeitando política do harness escolhido
- **Dado** um administrador em `/settings/models`,
- **Quando** clica em **Novo modelo**, escolhe `harness` (`claude`, `agy` ou `litellm`), título único, `identifier` único dentro do harness (não iniciado por `-`), `instructor_mode` e par opcional de preços (`input_price_per_mtok`, `output_price_per_mtok`),
- **Então** o backend valida a política do perfil de provedor (`optional` Anthropic para `claude`; `none` para `agy`; `required` para `litellm`) e persiste o modelo no catálogo.

### CA02 - Edição atômica com propagação aos agentes vinculados
- **Dado** um modelo já usado por agentes em projetos,
- **Quando** o administrador edita título, identificador ou preços (mantendo `harness` imutável) via `PATCH /api/v1/models/{model_id}`,
- **Então** a atualização ocorre sob lock de linha, atualiza em sincronia o campo legado `agents.model` dos agentes vinculados e transmite `AGENTS_CHANGED` via WebSocket para os projetos afetados.

### CA03 - Exclusão segura com confirmação explícita quando em uso
- **Dado** um modelo em uso por agentes ou configurado em `AppSettings.structured_output_model_id`,
- **Quando** o administrador solicita exclusão,
- **Então** `GET /models/{id}/usage` e `DELETE` (`409 model_in_use`) exigem confirmação digitando o título exato (`confirm_title`); ao confirmar, `agents.model_id` volta a `NULL`, `AppSettings` é limpo se aplicável e os projetos recebem `AGENTS_CHANGED`.

## 5. Regras e Restrições de Negócio
- **RN01:** O `harness` é imutável após a criação do modelo.
- **RN02:** Modelos `litellm` rodam exclusivamente na plataforma (ex.: recuperação estruturada) e não podem ser atribuídos a agentes executados no Runner.
- **RN03:** Preços de entrada e saída devem ser informados em par ou ambos omitidos (`422 validation_error` caso apenas um seja informado).

## 6. Cenários de Borda e Segurança
- **CB01 - Prevenção de injeção de flags CLI:** Identificadores começando com `-` são recusados em `422` antes de chegarem a comandos CLI.
- **CB02 - Remoção de perfil enquanto modelo está nas Configurações Globais:** `409 model_used_in_settings` bloqueia desvincular `provider_profile_id` enquanto o modelo for padrão global.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD completo em `/settings/models`, políticas de harness, propagação `AGENTS_CHANGED`, confirmação por título em exclusão e MCP `list_models`.
- **Referências no Código:** `backend/app/api/v1/models.py`, `backend/app/api/v1/harnesses.py`, `backend/app/core/harnesses.py`, `backend/app/services/model_catalog.py`, `frontend/src/pages/ModelsPage.tsx`, `frontend/src/components/settings/ModelCatalog.tsx`.
- **Specs e ADRs Associados:** `specs/035-multi-cli-harnesses/spec.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f3dacad3-D1-tabela-model-catalog-para-o-catalogo-da.md`, `docs/adr/f3dacad3-D5-edicao-e-exclusao-atomicas-com-trava-na.md`.
