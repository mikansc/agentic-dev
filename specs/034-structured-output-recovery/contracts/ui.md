# UI Contract: Configurações Multi-Provedor, Diagnóstico e Consumo

Stack: React 19 + TypeScript strict + **Styled Components** (sem Tailwind CSS).

---

## 1. Formulário de Perfil de Provedor (`ProviderProfileFormDialog.tsx` & `ProviderProfileList.tsx`)

- **Seletor `Provedor` (`<Select>`)**:
  - Opções na ordem:
    1. `anthropic` — `Anthropic` *(selecionado por padrão na criação)*
    2. `openai` — `OpenAI`
    3. `gemini` — `Gemini`
    4. `deepseek` — `DeepSeek`
    5. `openrouter` — `OpenRouter`
    6. `ollama` — `Ollama`
    7. `openai_compatible` — `OpenAI Compatível (Custom)`
- **Campo `URL base` (`<Input type="url">`)**:
  - Nos 5 provedores de nuvem (`anthropic`, `openai`, `gemini`, `deepseek`, `openrouter`): rótulo `URL base (opcional)` com texto auxiliar explicando que em branco usa o endereço oficial do provedor (e aceita URL própria para gateways/proxies).
  - Em `ollama` (placeholder `http://localhost:11434`) e `openai_compatible`: rótulo `URL base` obrigatório com erro inline se em branco.
- **Listagem (`ProviderProfileList.tsx`)**:
  - Exibe coluna `Provedor` com o rótulo amigável e `URL` mostrando `"Padrão oficial"` em tom `Muted` quando `base_url === null`.
- **Erro de bloqueio na edição (`409 provider_profile_claude_models`)**:
  - Exibe alerta listando os modelos `claude` vinculados que impedem mudar o provedor para fora de `Anthropic`.

---

## 2. Catálogo e Formulário de Modelos (`ModelFormDialog.tsx`, `ModelCatalog.tsx`, `ModelDeleteDialog.tsx`)

- **Campo `Tipo de execução (harness)` em `ModelFormDialog.tsx`**:
  - Na **criação**: `<Select>` habilitado com duas opções:
    - `claude` — `CLI Claude + Plataforma` (exige perfil `Anthropic` ou `Nenhum`)
    - `litellm` — `Exclusivo da Plataforma (API)` (exige obrigatoriamente um `Perfil de provedor`; oculta a opção `"Nenhum (login do próprio CLI)"` e lista todos os perfis cadastrados).
  - Na **edição**: campo desabilitado (`disabled`), exibindo o valor fixado na criação (`Clarifications Q4`).
  - Se `harness === "claude"`, o `<Select>` de `Perfil de provedor` filtra/habilita apenas perfis com `provider === "anthropic"` (mais `"Nenhum"`).
- **Campo `Modo de extração estruturada` (`instructor_mode`)**:
  - `<Select>` habilitado na criação e edição:
    - `auto` — `Automático (recomendado por provedor)`
    - `tools` — `Chamada de ferramentas (Tools)`
    - `json` — `Objeto JSON`
    - `md_json` — `JSON em bloco Markdown`
- **Tabela `ModelCatalog.tsx` (`/settings/models`)**:
  - Exibe o tipo de uso (`claude` / `litellm`), modo de extração e, para usuários com `settings.manage`, botão **`Testar`** em cada linha cujo modelo possua `provider_profile_id != null` (`Clarifications Q3`).
  - Clicar em `Testar` dispara `POST /settings/structured-output/test` e exibe feedback inline/modal compacto com status (`✔ Extração validada` ou `✖ <erro>`), modo efetivo (`tools` / `json` / `md_json`), tokens (`in / out`) e latência (`ms`).
- **Exclusão (`ModelDeleteDialog.tsx`)**:
  - Quando `used_in_settings === true` (mesmo que `usages.length === 0`), exibe o fluxo com confirmação digitando o título do modelo, avisando que ele está selecionado como modelo padrão nas Configurações da Instância e que essa seleção voltará para `"Sem modelo padrão"` (`Clarifications Q2`).

---

## 3. Aba Geral de Configurações (`GlobalSettingsForm.tsx`, `/settings`)

- Nova seção **`Saídas estruturadas`** (abaixo de `Novos projetos`):
  - `<Select>` **Modelo padrão de normalização**:
    - Opção vazia `""`: `Sem modelo padrão (usar o modelo do próprio agente quando tiver perfil)`
    - Demais opções: modelos do catálogo que possuem `provider_profile_id !== null` (`claude` com perfil ou `litellm`), mostrando `${title} (${identifier})`.
  - Ao lado do `<Select>` (para usuários com `settings.manage`): botão **`Testar extração estruturada`**, habilitado sempre que o valor selecionado na caixa for não vazio (**antes ou depois de clicar em Salvar**, `Clarifications Q3`), exibindo o resultado logo abaixo (`status`, modo efetivo, tokens e tempo em `ms`).
  - O modal de confirmação de **`Restaurar padrões`** informa que o modelo padrão de normalização também será limpo (`Clarifications Q2`).

---

## 4. Seletor de Modelos em Agentes de Projeto

- No formulário de criação/edição de Agente de projeto, a lista de modelos disponíveis filtra `model.harness === "claude"` (`FR-011`), nunca oferecendo modelos exclusivos da plataforma (`litellm`).

---

## 5. Painel de Consumo e Avisos de Execução

- Em `UsageFilters.tsx`: `SOURCE_LABELS` inclui `backend: 'Plataforma'`.
- Em `AgentRunList` / visualização de warnings do run: códigos `handoff_retried`, `handoff_unparsed`, `handoff_normalized` e `envelope_normalized` são exibidos de forma legível junto aos avisos da execução (`US-04.2`).
