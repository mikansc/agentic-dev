# Quickstart: Validar Recuperação e Normalização de Saídas Estruturadas

Feature: `034-structured-output-recovery` | Spec: [spec.md](spec.md) | Data Model: [data-model.md](data-model.md)

---

## Pré-requisitos

1. Sincronizar dependências dos pacotes:
   ```bash
   cd backend && uv sync
   cd ../runner && uv sync
   cd ../mcp-server && uv sync
   cd ../frontend && npm install
   ```
2. Aplicar a migração `0030_structured_output_recovery` no `backend`:
   ```bash
   cd backend && uv run alembic upgrade head
   ```
   O head esperado é `0030` (perfis pré-existentes recebem `provider = 'anthropic'`, modelos recebem `instructor_mode = 'auto'` e `app_settings.structured_output_model_id = NULL`).
3. Subir `backend`, `frontend` e `agentic-runner` (protocolo `v9`, sem necessidade de recriar tokens de runner).

---

## Suítes Automatizadas e Verificação de Tipos

```bash
# Backend: migração 0030, perfis/modelos, app_settings, serviço structured_output, discover/épicos/handoff e usage
cd backend && uv run pytest tests/test_migration_0030.py tests/test_provider_profiles_api.py tests/test_models_api.py tests/test_app_settings.py tests/test_structured_output.py tests/test_discover_orchestration.py tests/test_handoff_dispatch.py tests/test_usage_recording.py
cd backend && uv run mypy app
```

```bash
# Runner: retry --resume read-only no handoff, preservação de output/commit_hash e merge_usage
cd runner && uv run pytest tests/test_handoff.py tests/test_executor_handoff.py
cd runner && uv run mypy agentic_runner
```

```bash
# MCP Server: descrição e restrições de modelos claude vs. litellm
cd mcp-server && uv run pytest
```

```bash
# Frontend: formulários de perfis, modelos, configurações globais, botão de teste e filtro de consumo
cd frontend && npm test -- ProviderProfileFormDialog ModelFormDialog ModelCatalog ModelDeleteDialog GlobalSettingsForm UsageFilters
cd frontend && npx tsc --noEmit
```

---

## Cenários de Validação Ponta a Ponta

### 1. Cadastro Multi-Provedor, `harness = "litellm"` e Diagnóstico em `/settings` (`US-03`, `SC-005`)
1. Acesse `/settings/models` com usuário administrador (`settings.manage`).
2. Crie um **Perfil de Provedor** escolhendo `Gemini` (ou `OpenAI`), deixe `URL base` em branco e informe o token — valide que salva sem exigir URL ([rest-api.md](contracts/rest-api.md#1-perfis-de-provedor-provider-profiles-requer-settingsmanage)).
3. Crie um **Modelo** com tipo `Exclusivo da Plataforma (API)` (`litellm`), modo `Automático` e vincule ao perfil criado.
4. Na linha do modelo em `/settings/models`, clique em **Testar** e confirme exibição de sucesso, modo efetivo, tokens e latência em `< 30s` ([ui.md](contracts/ui.md#2-catálogo-e-formulário-de-modelos-modelformdialogtsx-modelcatalogtsx-modeldeletedialogtsx)).
5. Acesse `/settings` (aba Geral), selecione esse modelo em **Modelo padrão de normalização**, clique em **Testar extração estruturada** antes de salvar e depois clique em **Salvar**.
6. Abra o cadastro de Agentes de um projeto e confirme que o modelo `litellm` **não aparece** na lista de seleção.

### 2. Retry `--resume` Read-Only e Fallback de Handoff no Kanban (`US-01`, `SC-001`, `SC-003`)
1. Configure uma coluna com `handoff_produces = true` e um agente cujo prompt omita inicialmente `"risks"` no `<handoff>`.
2. Mova um card para a coluna:
   - Com sessão CLI ativa: confirme nos logs do card a retomada `--resume` somente leitura, o warning `handoff_retried`, a resposta original mantida junto ao `<handoff>` corrigido e o avanço normal do card ([runner-protocol.md](contracts/runner-protocol.md#2-fluxo-de-handoff-no-último-passo-produce_handoff--true)).
   - Com agente sem sessão retomável mas resumo válido no texto: confirme que o `commit_hash` é preservado, o `backend` normaliza o handoff (`handoff_normalized`), e o card avança.
   - Com resposta vazia/recusa: confirme que o card falha (`Invalid handoff: ...`) sem inventar dados e sem avançar, mantendo o `commit_hash` salvo (`SC-002`, `SC-003`).

### 3. Normalização de Envelopes e Proteção no Chat de Discover (`US-02`, `SC-002`, `SC-004`)
1. Em conversa de Discover (`chat`), envie mensagem respondida em Markdown puro e verifique no painel de Consumo que **nenhuma** chamada de normalização foi gerada (`SC-004`).
2. Em fechamento de PRD (`close`), fechamento técnico (`tech_close`) ou `generate_cards` com JSON malformado mas conteúdo completo, confirme recuperação automática com sucesso.
3. Em `tech_close` com JSON estruturalmente válido mas violando regra de negócio (ex.: rodada inicial sem `summary`), confirme falha direta de negócio sem acionar o normalizador (`FR-006`).

### 4. Auditoria no Painel de Consumo (`US-04`, `SC-006`)
1. Abra o Painel de Consumo do projeto (`/projects/<id>/settings/usage`) e filtre por origem **Plataforma** (`backend`).
2. Confirme o registro `Normalização estruturada` (`structured_fallback`) com tokens, custo calculado pelo catálogo (ou provedor) e vínculo ao épico correspondente; confirme também que os testes executados em `/settings` não criaram registros nos projetos.
