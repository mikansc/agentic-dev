# Quickstart & Validation Guide: Suporte Extensível a Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

Este guia define os cenários executáveis para validar ponta a ponta o suporte a múltiplos harnesses CLI (`claude`, `agy`, `litellm`), conforme definido em [data-model.md](./data-model.md) e nos contratos em [contracts/](./contracts/).

---

## Pré-requisitos

- Dependências instaladas em `backend/`, `runner/` e `frontend/`.
- Migração `0031_multi_cli_harnesses` aplicada ao banco de dados (`uv run alembic upgrade head` em `backend/`).
- Para validação manual ao vivo do adaptador `agy`: binário `agy` disponível no `PATH` e autenticado localmente (`agy models` responde sem erro).

---

## 1. Validação Automatizada (Suítes de Teste)

Executar com `rtk` a partir da raiz do repositório:

```bash
# Backend: registro de harnesses, unicidade (harness, identifier), roteamento, v9/v10, Discover e uso
cd backend && rtk pytest

# Runner: adaptadores claude e agy, parser stream-json, permissões, session_not_found, detecção PATH e rescan
cd runner && rtk pytest

# Frontend: ModelFormDialog dinâmico, AgentForm com modelos CLI, RunnerPage com badges de harnesses
cd frontend && rtk vitest run

# Verificação de tipos
cd frontend && rtk tsc --noEmit
```

**Resultado esperado**: todas as suítes existentes e novas passam sem regressões nem erros de tipagem.

---

## 2. Cenários de Validação Ponta a Ponta (US1–US4)

### Cenário A — Cadastro de modelo `agy` e reutilização de identificador (US1)
1. Abrir `/settings/models` e clicar em **Novo modelo**.
2. Confirmar que o campo **Tipo de execução** exibe `CLI Claude + Plataforma`, `CLI Antigravity (agy)` e `Exclusivo da Plataforma (API)` vindos de `GET /api/v1/harnesses` ([contracts/rest-api.md](./contracts/rest-api.md)).
3. Selecionar `CLI Antigravity (agy)` e verificar que o campo **Perfil de provedor** não é exigido (usa login local) e que **Modo de extração estruturada** fica oculto ([contracts/ui.md](./contracts/ui.md)).
4. Cadastrar um modelo `agy` com `identifier` igual ao de um modelo `litellm` já existente (com título distinto) → deve salvar com `201 Created`. Tentar cadastrar outro modelo `agy` com o mesmo `identifier` → deve falhar com `409 Conflict`.
5. Abrir `/projects/:id/agents` e criar/editar um agente:
   - O dropdown **Modelo** deve listar os modelos `claude` e `agy` com indicação do harness (`Título · agy`), excluir modelos `litellm`, e permitir salvar mesmo com o Runner offline.
   - Em `/settings` (Configurações Globais), o modelo `agy` **não** deve aparecer no seletor de modelo padrão para normalização estruturada.

### Cenário B — Detecção automática no Runner e atualização via "Verificar agora" (US3)
1. Iniciar o `agentic-runner` numa máquina com `claude` e `agy` no `PATH` (sem editar `config.toml` nem rodar `setup` novamente).
2. Abrir `/runner` e confirmar que o cartão da máquina lista `agy` e `claude` em **Harnesses CLI**.
3. Simular adição/remoção de um CLI no `PATH` (ou em teste de integração) e acionar **Verificar agora** (`RUNNER_RESCAN`) → confirmar que o runner reenvia `RUNNER_REPOS` com a lista atualizada de `harnesses` e que `/runner` atualiza sem reiniciar o daemon ([contracts/runner-protocol.md](./contracts/runner-protocol.md)).

### Cenário C — Execução com `agy`: somente leitura, escrita, Discover e custo (US2)
1. **Card somente leitura**: atribuir modelo `agy` a um agente com `can_write = false` numa coluna e disparar um card.
   - Confirmar transmissão de logs em tempo real (`text_delta` e `⚙ <tool>`), resposta final extraída e worktree limpo ao final (reversão garantida pelo `WorkspaceGuard`).
   - Se houver preços cadastrados no modelo `agy`, confirmar que o consumo exibe tokens, duração e custo calculado pelo catálogo.
2. **Card com escrita e recuperação de handoff**: atribuir modelo `agy` a um agente com `can_write = true` em coluna produtora de handoff.
   - Confirmar edição no worktree e, quando o handoff vier inválido na 1ª tentativa, retomada única somente leitura via `--resume <conversation_id>`.
3. **Discover e troca de harness**:
   - Enviar 2 mensagens seguidas no Discover com agente `agy` → o 2º turno reutiliza o `conversation_id` do 1º turno.
   - Simular `conversation_id` ausente na máquina → confirmar que o Runner detecta `warning: conversation "..." not found` / divergência de `conversation_id` e refaz o turno com histórico completo (`session_reset = true`).
   - Trocar o modelo do agente de Discover para um modelo `claude` e enviar 3ª mensagem → confirmar invalidação automática da sessão anterior (`resumed_session_id = null`).

### Cenário D — Roteamento heterogêneo, falha rápida e retrocompatibilidade v9 (US3 & US4)
1. Conectar uma máquina com `harnesses = ["claude"]` (ou um runner simulando protocolo v9 sem o campo `harnesses`) e o clone do projeto.
2. Disparar card com agente `claude` → executa normalmente.
3. Disparar card com agente `agy` (ou coluna com cadeia mista `agy` → `claude`) → card falha imediatamente (`failed`) em `< 2s` com mensagem clara informando ausência do harness `agy`, sem travar em `queued` e sem desconectar o runner v9.
4. Conectar uma 2ª máquina com `harnesses = ["agy", "claude"]` **sem** o clone do projeto e disparar o card `agy` → confirmar que o modal de confirmação de clone oferece **apenas** a 2ª máquina (compatível com `agy`).
5. Configurar um agente com `command` personalizado (`echo ok`) usando modelo `agy` e executar na máquina que só possui `claude` → executa com sucesso sem exigir binário `agy`.
