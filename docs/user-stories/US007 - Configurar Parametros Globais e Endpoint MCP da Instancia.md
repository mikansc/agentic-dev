# US007 - Configurar Parâmetros Globais e Endpoint MCP da Instância

## 1. Identificação e Enquadramento
- **ID:** US007
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/settings/globals` / `/settings`), API REST (`GET /api/v1/settings`, `PUT /api/v1/settings`, `POST /api/v1/settings/reset`), MCP (`get_global_settings`), Configuração de Ambiente (`Settings.mcp_http_enabled`, `Settings.mcp_allowed_hosts`)
- **Casos de Uso Relacionados:** [UC006](../use-cases/UC006%20-%20Gerenciar%20Configuracoes%20Globais%20da%20Instancia.md), [UC037](../use-cases/UC037%20-%20Integrar%20Assistentes%20Externos%20via%20Servidor%20MCP%20Local%20ou%20Remoto.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** personalizar o nome exibido pela instância, os padrões de `auto_advance` para novos quadros Kanban, o modelo padrão de saída estruturada e a exposição do endpoint MCP remoto,
> **Para que** toda a equipe opere sob uma identidade e convenções padrão consistentes desde o primeiro projeto.

## 3. Contexto e Motivação
- Operadores precisam distinguir ambientes (produção vs staging vs local), definir se novos projetos já iniciam com colunas em avanço automático, apontar um modelo de normalização estruturada global e controlar a superfície remota `/mcp` (`specs/009`, `specs/011`, `specs/034`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Alteração de parâmetros globais em `/settings/globals`
- **Dado** um administrador com permissão `settings.manage` em `/settings/globals`,
- **Quando** altera o nome da instância (1 a 60 caracteres), configura os toggles padrão de `new_project_auto_advance` (`backlog`, `todo`, `doing`, `review`, `staging`), escolhe opcionalmente `structured_output_model_id` e salva,
- **Então** o backend valida todas as chaves de coluna e compatibilidade do modelo estruturado via `PUT /api/v1/settings`, persiste o singleton `app_settings` e atualiza marca na navbar, título das abas e defaults dos próximos quadros criados.

### CA02 - Restauração dos valores padrão
- **Dado** configurações globais previamente personalizadas,
- **Quando** o administrador aciona **Restaurar padrões** e confirma (`POST /api/v1/settings/reset`),
- **Então** o nome volta a seguir `AGENTIC_APP_NAME` (`"Agentic Dev Control Plane"` por padrão), todos os toggles padrão de `auto_advance` são desligados e `structured_output_model_id` é limpo.

### CA03 - Leitura por membros e governança do endpoint `/mcp`
- **Dado** um membro comum acessando `/settings/globals`, `GET /api/v1/settings` ou MCP `get_global_settings`, ou o operador definindo `AGENTIC_MCP_HTTP_ENABLED=false` na instância,
- **Quando** lê configurações ou tenta conectar ao endpoint `/mcp` com ele desligado,
- **Então** membros visualizam todas as configurações em modo somente leitura (sem permissão de escrita) e clientes `/mcp` recebem `404` quando `AGENTIC_MCP_HTTP_ENABLED=false`.

## 5. Regras e Restrições de Negócio
- **RN01:** `new_project_auto_advance` aplica-se apenas a quadros criados após a alteração; quadros existentes não são alterados retroativamente.
- **RN02:** `structured_output_model_id` exige um modelo com `supports_structured_output = true` e Perfil de Provedor vinculado; enquanto estiver selecionado, o modelo não pode perder o perfil nem ser excluído sem confirmação de uso.
- **RN03:** Escrita em `/api/v1/settings*` exige `settings.manage` (`403 forbidden` para membros) e adota *last write wins*.

## 6. Cenários de Borda e Segurança
- **CB01 - Chaves faltantes ou coluna `production` em `new_project_auto_advance`:** O schema rejeita com `422 validation_error` exigindo exatamente o conjunto das colunas avançáveis padrão.
- **CB02 - Proteção de Host no MCP remoto:** Em deploys públicos, `AGENTIC_MCP_ALLOWED_HOSTS` permite restringir os cabeçalhos `Host` aceitos em `/mcp`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Persistência singleton, reset para defaults, modo somente leitura para membros, validação de modelo estruturado e controle de `/mcp`.
- **Referências no Código:** `backend/app/api/v1/settings.py`, `backend/app/services/app_settings.py`, `backend/app/schemas/app_settings.py`, `backend/app/core/config.py`, `frontend/src/pages/GlobalSettingsPage.tsx`, `frontend/src/components/settings/GlobalSettingsForm.tsx`.
- **Specs e ADRs Associados:** `specs/009-global-app-settings/spec.md`, `specs/009-global-app-settings/adr-0006-global-app-settings.md`, `specs/011-remote-mcp-endpoint/spec.md`, `specs/034-structured-output-recovery/spec.md`.
