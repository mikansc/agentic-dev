# Data Model: Refatoração da Navegação do Frontend

**Feature**: `005-frontend-navigation-refactor` | **Date**: 2026-10-25

Esta feature **não altera o banco de dados nem os schemas da API**. As entidades abaixo são estado de interface no frontend: preferências persistidas no navegador e estado derivado da rota.

---

## Entidades existentes (somente leitura)

### Project (`types/api.ts`, `GET /api/v1/projects`, `GET /api/v1/projects/:id`)

Campos usados pela navegação:

| Campo | Uso |
|---|---|
| `id` | chave da rota (`:projectId`) e item da lista de recentes |
| `name` | seletor, dropdown, tabela, busca, título da aba do navegador |
| `repo_url` | coluna "Repositório" da tabela e cabeçalho da página |
| `runner_online` | botão de status na navbar e coluna "Runner" da tabela |

O `RUNNER_STATUS` do WebSocket continua atualizando `runner_online` em `queryKeys.project(id)` e `queryKeys.projects` (sem mudança).

### Me (`GET /api/v1/me`)

`username` compõe a chave das preferências locais. Enquanto `/me` não respondeu, ou se a chamada falhou, usa-se `anonymous`.

---

## Entidades novas (frontend)

### RecentProjects

Lista ordenada dos projetos acessados por último, por usuário e navegador.

| Atributo | Tipo | Regra |
|---|---|---|
| chave | `agentic:v1:<username>:recent-projects` | `localStorage` |
| valor | `string[]` (JSON) | IDs de projeto, mais recente primeiro |

**Validação e invariantes**
- No máximo **5** itens (`RECENT_LIMIT = 5`).
- Sem duplicatas.
- Na leitura, um valor que não for array de strings é descartado (lista vazia). IDs ausentes da lista de projetos carregada são filtrados na exibição (FR-005).
- Falha de acesso ao `localStorage` (modo privado, bloqueado) é tratada como lista vazia, e a gravação vira no-op.

**Operações**
- `touchRecent(id)`: move/insere `id` na posição 0 e corta em 5. É chamada sempre que um projeto vira o atual (FR-003): seletor, tabela, link direto, criação e redirecionamento inicial.
- `removeRecent(id)`: remove o `id`. É chamada quando `GET /projects/:id` responde 404.
- `readRecent(): string[]`.

**Exibição**: `recentProjects = readRecent().map(id => projectsById[id]).filter(Boolean)`. Se a lista estiver vazia mas houver projeto atual, o atual aparece como único item, porque o `touch` ocorre ao entrar.

### SidebarPreference

| Atributo | Tipo | Regra |
|---|---|---|
| chave | `agentic:v1:<username>:sidebar-collapsed` | `localStorage` |
| valor | `"true"` \| `"false"` | ausente ⇒ padrão por viewport |

**Estado inicial**: valor salvo. Sem valor salvo, `matchMedia('(max-width: 760px)').matches` (FR-025).
**Transição**: `expanded ⇄ collapsed` pelo botão da sidebar. Cada transição grava o valor (FR-024).

### ProjectRoute (derivado da URL)

| Atributo | Origem | Valores |
|---|---|---|
| `projectId` | `:projectId` | UUID do projeto |
| `section` | segmento após o projeto | `board` \| `deliveries` \| `pipelines` \| `agents` \| `runner` |
| `deliveriesTab` | `:tab?` em `deliveries` | `active` (segmento omitido) \| `archive` |
| `pipelinesTab` | `:tab?` em `pipelines` | `phases` (segmento omitido) \| `columns` |

**Regras**
- `section` desconhecida ⇒ redireciona para `board` (`replace`).
- `tab` desconhecida ⇒ trata como a aba padrão e normaliza a URL (`replace`).
- Trocar de projeto mantém `section` e `tab`: substitui só `:projectId` (FR-007).
- Mapa completo em [contracts/ui-routes.md](contracts/ui-routes.md).

### ProjectContext (estado de layout, em memória)

Fornecido por `ProjectLayout` às páginas e à navbar.

| Campo | Tipo | Descrição |
|---|---|---|
| `project` | `Project` | projeto atual (de `queryKeys.project`) |
| `connected` | `boolean` | WebSocket do projeto conectado (indicador "Tempo real") |
| `openCard` | `(card: TaskCard) => void` | abre o visualizador de logs |

O visualizador de logs (`openCard` interno) fecha quando `location.pathname` muda e quando o projeto muda.

### RunnerTokenHandoff (estado de navegação, efêmero)

| Campo | Onde | Ciclo de vida |
|---|---|---|
| `runnerToken: string` | `location.state` da navegação para `/projects/:id/runner` | é gravado na criação do projeto, lido uma vez por `RunnerPage` e limpo em seguida com `navigate(pathname, { replace: true, state: null })` |

O token **nunca** aparece na URL nem no `localStorage` (R4).
