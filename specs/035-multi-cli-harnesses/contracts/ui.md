# UI Contract: Suporte Extensível a Múltiplos Harnesses CLI

**Feature**: `035-multi-cli-harnesses` | **Date**: 2026-12-01

Todas as telas seguem a Constituição (React 19 + TypeScript strict + Styled Components; zero Tailwind CSS; textos em PT-BR).

---

## 1. Hook Compartilhado: `useHarnesses()`

- Localização: `frontend/src/hooks/useModels.ts` (ou `frontend/src/hooks/useHarnesses.ts`).
- Consulta `GET /api/v1/harnesses` via TanStack Query (`staleTime: Infinity` ou longo, pois o registro só muda com deploy da plataforma).
- Expõe helper para buscar `HarnessInfo` por `id` com fallback seguro caso ainda esteja carregando.

---

## 2. Catálogo de Modelos (`/settings/models` — `ModelFormDialog` e `ModelCatalog`)

### `ModelFormDialog.tsx` & `modelRules.ts`
- **Select "Tipo de execução" (`harness`)**:
  - Opções populadas dinamicamente a partir de `useHarnesses()` (removendo a lista fixa `HARNESS_OPTIONS`).
  - Continua `disabled={model !== null}` na edição (imutável após criação).
  - Texto auxiliar abaixo do select exibe `selectedHarness.description` (ou a mensagem de imutabilidade na edição).
- **Campo "Perfil de provedor" (`provider_profile_id`)**:
  - Se `selectedHarness.profile_policy === 'none'` (ex.: `agy`):
    - O campo não é exigido nem editável; mostra indicação discreta de que o harness usa apenas o login local da CLI e limpa `providerProfileId` para `''` (`null` no payload).
  - Se `selectedHarness.profile_policy === 'optional'` (ex.: `claude`):
    - Exibe `<option value="">Nenhum (login do próprio CLI)</option>` + perfis filtrados por `selectedHarness.allowed_providers`.
  - Se `selectedHarness.profile_policy === 'required'` (ex.: `litellm`):
    - Exige seleção de um perfil compatível com `selectedHarness.allowed_providers` (`null` = todos).
- **Campo "Modo de extração estruturada" (`instructor_mode`)**:
  - Oculto (ou exibido apenas quando `selectedHarness.supports_structured_output === true`), mantendo default `'auto'` no payload quando oculto, reduzindo ruído para modelos exclusivamente de CLI local (`agy`).
- **Ação "Testar extração estruturada"** (`ModelCatalog.tsx`):
  - Exibida somente para modelos onde `harness.supports_structured_output === true` **e** `model.provider_profile_id !== null`.
- **Lista de modelos (`ModelCatalog.tsx`)**:
  - Exibe o rótulo do harness vindo de `useHarnesses()` (ex.: `CLI Claude + Plataforma`, `CLI Antigravity (agy)`, `Exclusivo da Plataforma (API)`).

---

## 3. Configurações Globais (`/settings` — `GlobalSettingsForm.tsx`)

- Seletor "Modelo padrão para normalização estruturada" lista apenas modelos cuja `harness` tenha `supports_structured_output === true` **e** `provider_profile_id !== null` (nunca exibe modelos `agy`).

---

## 4. Formulário e Catálogo de Agentes (`/projects/:id/agents` — `AgentForm.tsx` e `AgentCatalog.tsx`)

- **Filtro do dropdown "Modelo" (`AgentForm.tsx`)**:
  - Substitui `m.harness === 'claude'` por `isCliHarness(m.harness)` (qualquer harness com `kind === 'cli'` vindo de `useHarnesses()`).
  - Formato de cada opção: `${model.title} · ${model.harness}` (indicação discreta do harness, ex.: `Gemini 4 Neon · agy`, `Sonnet 4.6 · claude`).
  - Permite selecionar e salvar normalmente mesmo se nenhum Runner online possuir aquele harness no momento (FR-005).
  - A opção vazia (`""`) continua exibindo o rótulo de modelo padrão (executa em `claude`).
- **Cartão/linha do Agente (`AgentCatalog.tsx`)**:
  - Quando o agente tem modelo, exibe badge/rótulo discreto com o título do modelo e seu harness (usando `agent.model.harness`).

---

## 5. Página de Runners (`/runner` — `RunnerPage.tsx`)

- Cada `RunnerCard` adiciona na `<dl>` existente um item:
  - `<dt>Harnesses CLI</dt>`
  - `<dd>`:
    - Quando `runner.harnesses.length > 0`: lista de chips/badges discretos (Styled Components) com cada harness detectado (ex.: `agy`, `claude`).
    - Quando `runner.harnesses.length === 0`: `<Muted>Nenhum CLI detectado no PATH desta máquina.</Muted>`.
- Reaproveita o botão/fluxo existente de "Verificar agora" (`RUNNER_RESCAN` já disponível nas propriedades do projeto) e o evento `RUNNER_STATUS` em tempo real via `useRunnerSocket()` para atualizar a lista automaticamente após um rescan ou reconexão.
