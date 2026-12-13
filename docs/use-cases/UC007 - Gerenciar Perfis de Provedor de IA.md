# UC007 - Gerenciar Perfis de Provedor de IA

## 1. Visão Geral
- **ID:** UC007
- **Domínio:** Configurações da Instância, Provedores e Modelos
- **Objetivo:** Permitir que administradores cadastrem, editem e removam Perfis de Provedor contendo endpoint opcional/obrigatório e credencial cifrada com Fernet (write-only) para 7 provedores suportados, usados pelos modelos do catálogo e pelo fallback estruturado do backend.
- **Superfícies de Acesso:** Interface Web (`/settings/globals`, seção **Perfis de provedor**), API REST (`GET/POST /api/v1/provider-profiles`, `PATCH/DELETE /api/v1/provider-profiles/{profile_id}`).

## 2. Atores e Permissões
- **Ator Principal:** Administrador (com permissão `settings.manage`).
- **Atores Secundários:** Catálogo de Modelos, Orquestrador (injeção em memória de `agent_env`), Serviço `structured_output`.
- **Pré-condições de Permissão:** Todas as operações (incluindo listagem `GET`) exigem permissão `settings.manage`; usuários comuns não veem a seção na UI e recebem `403 forbidden` na API.

## 3. Pré-condições
- Administrador autenticado com `AGENTIC_TOKEN_ENCRYPTION_KEY` configurada no backend.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Perfil criado/atualizado com token cifrado em `provider_profiles.token_encrypted` (nunca retornado nas respostas, apenas flag booleana `token_configured`).
  - Na exclusão: registro removido de `provider_profiles`.
- **Em caso de falha:**
  - Nenhum token ou segredo é exposto em respostas de erro (`422` customizado remove `input` e `ctx` nestas rotas) ou logs.

## 5. Fluxo Principal
1. O administrador acessa `/settings/globals` e visualiza a seção `ProviderProfilesSection` carregada via `GET /api/v1/provider-profiles`.
2. Para criar um perfil, clica para adicionar, informa nome único, escolhe um dos 7 provedores (`anthropic`, `openai`, `gemini`, `deepseek`, `openrouter`, `ollama`, `openai_compatible`), informa `base_url` (obrigatória para `ollama` e `openai_compatible`, opcional para os demais) e o token de API.
3. O frontend envia `POST /api/v1/provider-profiles`; o backend valida regras do provedor, cifra o token com `crypto.encrypt` (Fernet), grava em `provider_profiles` e retorna `201 Created` (`ProviderProfileRead` sem o token).
4. Para editar, o administrador envia `PATCH /api/v1/provider-profiles/{profile_id}`; o token existente só é substituído se um novo token preenchido for enviado.
5. Para excluir, envia `DELETE /api/v1/provider-profiles/{profile_id}`; o backend bloqueia a linha (`FOR UPDATE`), verifica se há modelos do catálogo vinculados e, caso livre, remove o perfil retornando `204 No Content`.

## 6. Fluxos Alternativos
- **FA01 - Provedores em nuvem com URL padrão:**
  1. Para `anthropic`, `openai`, `gemini`, `deepseek` e `openrouter`, deixar `base_url` em branco usa o endereço oficial padrão do provedor.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Usuário sem `settings.manage` tenta listar ou editar perfis | Bloqueia acesso inclusive à listagem. |
| `409 conflict` | Nome de perfil já em uso | Recusa criação ou renomeação duplicada. |
| `409 provider_profile_claude_models` | Tentativa de alterar `provider` para fora de `anthropic` enquanto modelos `claude` usam o perfil | Recusa listando os modelos incompatíveis. |
| `409 provider_profile_in_use` | Tentativa de excluir perfil vinculado a um ou mais modelos do catálogo | Recusa listando os modelos vinculados. |
| `422 validation_error` | URL base ausente para `ollama`/`openai_compatible` ou payload inválido | Retorna `422` sanitizado sem campos `input`/`ctx` para jamais vazar o token. |

## 8. Regras de Negócio
- **RN01:** Credenciais de provedor são estritamente *write-only*: jamais são retornadas pela API, incluídas em `Agent.snapshot()` ou registradas em logs/mensagens de erro.
- **RN02:** Modelos com `harness = "claude"` só podem vincular perfis do provedor `anthropic`; por isso um perfil usado por modelos `claude` não pode migrar para outro provedor.
- **RN03:** Ao despachar passos `claude` vinculados a perfil `Anthropic`, o backend decifra o token apenas em memória no momento do envio (`StepSpec.agent_env` mapeando `ANTHROPIC_BASE_URL` e `ANTHROPIC_AUTH_TOKEN`); se a decifragem falhar, o dispatch aborta com `provider_profile_unavailable`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/provider-profiles`, `POST /api/v1/provider-profiles`, `PATCH /api/v1/provider-profiles/{profile_id}`, `DELETE /api/v1/provider-profiles/{profile_id}`.
- **Modelos / Tabelas Principais:** `provider_profiles` (`ProviderKind`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/provider_profiles.py`, `backend/app/services/provider_profiles.py`, `backend/app/schemas/provider_profiles.py`, `backend/app/models/provider_profile.py`, `backend/app/main.py`, `frontend/src/components/settings/ProviderProfilesSection.tsx`, `frontend/src/components/settings/ProviderProfileFormDialog.tsx`.
- **Specs e ADRs Relacionados:** `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`, `docs/adr/4afdc702-D1-entidade-perfil-de-provedor-com-token-fe.md`, `docs/adr/4afdc702-D4-agent-env-resolvido-no-envio-fora-do-age.md`.
