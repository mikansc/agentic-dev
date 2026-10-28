# Data Model: Área de Configurações da Conta

**Feature**: [spec.md](spec.md) | **Research**: [research.md](research.md)

Feature só de frontend: **nenhuma tabela, migração, endpoint ou schema do backend muda**. Os "dados" abaixo são estado de interface derivado de dados que já existem.

---

## Projeto selecionado (derivado)

O projeto que a navbar exibe e para onde "Voltar ao dashboard" leva. Não é persistido em lugar novo (R3).

| Contexto da rota | Valor | Fonte |
|---|---|---|
| `/projects/:projectId/*` | `projectId` | URL (como hoje) |
| `/settings/*` | primeiro id de `recent` que ainda está em `GET /projects`, ou nenhum | lista de recentes por usuário (`agentic:v1:<username>:recent-projects` no `localStorage`) filtrada por `useRecentProjects` |
| qualquer outra (`/`, `/login`) | nenhum | — |

**Regras**
- Sem fallback para o primeiro projeto da lista nas Configurações (FR-016).
- Armazenamento indisponível ⇒ lista vazia ⇒ nenhum projeto.
- Projeto excluído some de `GET /projects` ⇒ deixa de contar; vale o próximo recente.
- Muda quando a lista de recentes muda: nesta aba (`agentic:recent-projects-changed`) ou em outra (`storage`).

**Transições**
- Abrir uma tela de projeto ⇒ o projeto vai ao topo dos recentes (`ProjectLayout`, como hoje).
- Escolher projeto no seletor ou no modal **dentro de `/settings/*`** ⇒ `touchRecent(id)`; a rota não muda (FR-019).
- Escolher projeto **fora de `/settings/*`** ⇒ navega para a mesma seção do novo projeto (FR-020).
- Criar projeto ⇒ `touch(id)` e navega para o runner do novo projeto (FR-021, como hoje).

---

## Status do projeto na navbar (`ProjectStatus`, existente)

`{ project: Project; connected: boolean } | null`, publicado no `ShellContext` por quem tem a conexão em tempo real aberta.

| Publicador | Quando |
|---|---|
| `ProjectLayout` | telas de projeto (como hoje) |
| `SettingsLayout` (novo) | telas de Configurações com projeto selecionado; `null` sem projeto selecionado |

Ambos usam a mesma rotina (R4): carrega `project(id)`, abre `useWebSocket(id)` e limpa o status ao desmontar. A conexão é recriada quando o projeto selecionado muda (`key`).

---

## Item de navegação de Configurações

| Campo | Tipo | Observação |
|---|---|---|
| `to` | string | endereço de destino |
| `label` | string | texto do item e do tooltip/`aria-label` quando recolhido |
| `icon` | ícone lucide | |
| `permission` | `Permission` opcional | item omitido se `can(permission)` for falso |

Lista, em ordem (FR-007, FR-008):

| # | label | to | icon | permission |
|---|---|---|---|---|
| 1 | Voltar ao dashboard | `projectPath(selectedId)` ou `/` | `ArrowLeft` | — |
| 2 | Configurações globais | `/settings/globals` | `Settings` | — |
| 3 | Tokens de acesso | `/settings/tokens` | `KeyRound` | — |
| 4 | Usuários | `/settings/users` | `Users` | `users.manage` |

---

## Preferência de sidebar recolhida (existente)

`agentic:v1:<username>:sidebar-collapsed` (`'true' | 'false'`). Sem mudança de formato; passa a valer para as duas sidebars (FR-011).

---

## Rótulos e endereços (`routes/paths.ts`)

| Constante | Antes | Depois |
|---|---|---|
| `GLOBAL_SETTINGS_PATH` | `/settings` | `/settings/globals` |
| `TOKENS_PATH` | `/tokens` | `/settings/tokens` |
| `USERS_PATH` | `/settings/users` | sem mudança |
| `SETTINGS_PATH` | — | `/settings` |
| `SETTINGS_LABEL` | — | `Configurações` |
| `BACK_TO_DASHBOARD_LABEL` | — | `Voltar ao dashboard` |
| `SECTION_LABELS.settings` | `Configurações` | `Propriedades` (segmento de URL `settings` mantido) |
