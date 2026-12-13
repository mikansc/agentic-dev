# US008 - Cadastrar Perfis de Provedor de IA com Credenciais Cifradas

## 1. Identificação e Enquadramento
- **ID:** US008
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P2
- **Superfícies:** Interface Web (`/settings/globals`, seção **Perfis de provedor**), API REST (`GET/POST /api/v1/provider-profiles`, `PATCH/DELETE /api/v1/provider-profiles/{profile_id}`)
- **Casos de Uso Relacionados:** [UC007](../use-cases/UC007%20-%20Gerenciar%20Perfis%20de%20Provedor%20de%20IA.md)

## 2. História de Usuário
> **Como** administrador da instância,
> **Quero** cadastrar, editar e remover perfis de provedores de IA com URL base e chave de API cifrada (*write-only*),
> **Para que** modelos de plataforma (LiteLLM) e agentes Claude compatíveis utilizem credenciais centralizadas sem jamais expor segredos em UI, API ou catálogo de agentes.

## 3. Contexto e Motivação
- Para suportar normalização estruturada multi-provedor e provedores compatíveis com Anthropic/OpenAI/Ollama/OpenRouter (`specs/034-structured-output-recovery`, `docs/adr/4afdc702-*`), as chaves precisam ficar isoladas e cifradas fora dos registros de agentes e nunca retornar nas respostas HTTP.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Cadastro de perfil com credencial cifrada
- **Dado** um administrador em `/settings/globals`,
- **Quando** adiciona um perfil selecionando nome único, provedor entre os 7 suportados (`anthropic`, `openai`, `gemini`, `deepseek`, `openrouter`, `ollama`, `openai_compatible`), URL base (obrigatória para `ollama` e `openai_compatible`) e token de API,
- **Então** o backend cifra o token com Fernet (`provider_profiles.token_encrypted`), retorna apenas `token_configured: true` (sem jamais devolver o segredo) e disponibiliza o perfil para o Catálogo de Modelos.

### CA02 - Edição seletiva de token e proteção de compatibilidade Claude
- **Dado** um perfil já existente em uso por modelos `claude`,
- **Quando** o administrador edita apenas nome/URL (deixando token em branco) ou tenta mudar o provedor para fora de `anthropic`,
- **Então** a edição de nome/URL preserva a credencial atual sem exigir reenvio, enquanto a troca para provedor diferente de `anthropic` é recusada com `409 provider_profile_claude_models`.

### CA03 - Bloqueio de exclusão enquanto houver modelos vinculados
- **Dado** um perfil referenciado por modelos em `model_catalog`,
- **Quando** o administrador tenta excluí-lo,
- **Então** o sistema bloqueia sob lock `FOR UPDATE` retornando `409 provider_profile_in_use` com a lista de modelos dependentes.

## 5. Regras e Restrições de Negócio
- **RN01:** Todas as rotas `/api/v1/provider-profiles*`, inclusive `GET`, exigem `settings.manage`; membros não visualizam a seção na UI.
- **RN02:** Credenciais nunca aparecem em respostas da API, snapshots de agentes (`Agent.snapshot()`) ou mensagens de erro (`422` customizado remove `input` e `ctx` nestas rotas).
- **RN03:** Ao despachar passos `claude` ligados a perfil Anthropic, o backend decifra o segredo apenas em memória no envio (`StepSpec.agent_env`).

## 6. Cenários de Borda e Segurança
- **CB01 - Provedor em nuvem com URL padrão:** Deixar `base_url` em branco para `anthropic`, `openai`, `gemini`, `deepseek` ou `openrouter` utiliza a URL oficial padrão do provedor.
- **CB02 - Falha na decifragem durante execução:** Se a chave Fernet mudar ou o token ficar ilegível, o despacho aborta com `provider_profile_unavailable` sem vazar payload.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** CRUD write-only com Fernet, proteção `422` sem echo de token, travas de exclusão e compatibilidade `anthropic`.
- **Referências no Código:** `backend/app/api/v1/provider_profiles.py`, `backend/app/services/provider_profiles.py`, `backend/app/schemas/provider_profiles.py`, `backend/app/models/provider_profile.py`, `frontend/src/components/settings/ProviderProfilesSection.tsx`.
- **Specs e ADRs Associados:** `specs/034-structured-output-recovery/spec.md`, `docs/adr/4afdc702-D1-entidade-perfil-de-provedor-com-token-fe.md`, `docs/adr/4afdc702-D4-agent-env-resolvido-no-envio-fora-do-age.md`.
