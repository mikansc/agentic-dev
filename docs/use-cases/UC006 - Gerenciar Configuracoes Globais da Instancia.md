# UC006 - Gerenciar Configurações Globais da Instância

## 1. Visão Geral
- **ID:** UC006
- **Domínio:** Configurações da Instância, Provedores e Modelos
- **Objetivo:** Permitir visualizar e, para administradores, configurar parâmetros globais da instância: nome exibido na marca/título das abas, estado padrão de `auto_advance` para novos quadros Kanban e modelo padrão de normalização estruturada.
- **Superfícies de Acesso:** Interface Web (`/settings/globals` ou `/settings`), API REST (`GET /api/v1/settings`, `PUT /api/v1/settings`, `POST /api/v1/settings/reset`), MCP (`get_global_settings`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (com permissão `settings.manage`) para escrita/reset; qualquer usuário autenticado para leitura.
- **Atores Secundários:** Quadros Kanban criados futuramente, Serviço `structured_output`.
- **Pré-condições de Permissão:** `GET /api/v1/settings` é liberado a qualquer usuário autenticado; `PUT /api/v1/settings` e `POST /api/v1/settings/reset` exigem `settings.manage` (`403 forbidden` sem ela).

## 3. Pré-condições
- Usuário autenticado acessando `/settings/globals` ou API/MCP correspondente.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro singleton `AppSettings` atualizado (ou resetado para valores padrão), refletindo imediatamente na navbar, título do documento e novos quadros criados após a alteração.
- **Em caso de falha:**
  - Valores salvos permanecem intactos.

## 5. Fluxo Principal
1. O usuário acessa **Configurações → Configurações globais** (`/settings/globals`).
2. O frontend consulta `GET /api/v1/settings`, exibindo o nome efetivo da instância, os toggles de `new_project_auto_advance` (`backlog`, `todo`, `doing`, `review`, `staging`) e o seletor opcional de `structured_output_model_id`.
3. O administrador edita o nome da instância (1 a 60 caracteres), marca ou desmarca as colunas de avanço automático padrão e escolhe opcionalmente o modelo padrão de extração estruturada.
4. Ao salvar, o frontend envia `PUT /api/v1/settings` com o objeto completo `AppSettingsUpdate`.
5. O backend valida rigorosamente as chaves de `new_project_auto_advance` (todas as colunas avançáveis padrão, excluindo `production`) e a compatibilidade do modelo estruturado (deve suportar extração estruturada e ter Perfil de Provedor vinculado), salva em `app_settings` e retorna `AppSettingsRead`.

## 6. Fluxos Alternativos
- **FA01 - Restaurar padrões (`POST /api/v1/settings/reset`):**
  1. O administrador clica em **Restaurar padrões** e confirma no diálogo.
  2. O backend redefine o nome salvo para nulo (voltando a seguir `AGENTIC_APP_NAME`, padrão `"Agentic Dev Control Plane"`), desliga todas as colunas de `new_project_auto_advance` e limpa `structured_output_model_id`.
- **FA02 - Leitura por usuário membro ou via MCP (`get_global_settings`):**
  1. Membros veem todos os valores em modo somente leitura na interface e podem lê-los via `GET /api/v1/settings` ou MCP `get_global_settings`.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem `settings.manage` tenta `PUT /settings` ou `POST /settings/reset` | Recusa a alteração. |
| `422 validation_error` | Nome vazio ou maior que 60 chars, colunas faltantes/extras em `new_project_auto_advance`, ou modelo selecionado incompatível/sem perfil de provedor | Rejeita com detalhes de validação sem persistir. |

## 8. Regras de Negócio
- **RN01:** Enquanto nenhum nome personalizado estiver salvo, `instance_name` efetivo segue a variável de ambiente `AGENTIC_APP_NAME`; após salvar um nome, ele prevalece até que **Restaurar padrões** seja acionado.
- **RN02:** Alterações em `new_project_auto_advance` afetam apenas quadros criados posteriormente (inclusive o quadro padrão de novos projetos); quadros já existentes não são modificados.
- **RN03:** O modelo selecionado em `structured_output_model_id` é considerado "em uso" pelo catálogo de modelos e por seu perfil de provedor.
- **RN04:** A persistência adota política *last write wins* no registro singleton `app_settings`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/settings`, `PUT /api/v1/settings`, `POST /api/v1/settings/reset`, MCP `get_global_settings`.
- **Modelos / Tabelas Principais:** `app_settings`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/settings.py`, `backend/app/services/app_settings.py`, `backend/app/schemas/app_settings.py`, `backend/app/models/app_settings.py`, `frontend/src/pages/GlobalSettingsPage.tsx`, `frontend/src/components/settings/GlobalSettingsForm.tsx`.
- **Specs e ADRs Relacionados:** `specs/009-global-app-settings/spec.md`, `specs/009-global-app-settings/adr-0006-global-app-settings.md`, `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`.
