# Research: Área de Configurações da Conta

**Feature**: [spec.md](spec.md) | **Plan**: [plan.md](plan.md)

Não havia `NEEDS CLARIFICATION` no Technical Context: as decisões de produto foram fechadas na sessão de levantamento (spec, seção Clarifications). As pesquisas abaixo resolvem *como* encaixar a área no código atual sem dependência nova.

---

## R1 — Onde a área de Configurações entra na árvore de rotas

**Decision**: Uma rota `settings` filha do `AppShell` (irmã de `projects/:projectId`) com elemento `SettingsLayout`, e filhas `index` → `<Navigate replace to="globals" />`, `globals`, `tokens` e `users`. As rotas soltas `settings`, `settings/users` e `tokens` saem. O catch-all `*` do `AppShell` continua tratando `/tokens` (FR-006) e também `/settings/<desconhecido>`: o React Router achata as rotas e a rota `settings` só casa com as filhas declaradas, então o `*` de fora ganha. Não é preciso `*` dentro de `settings` (ao contrário de `projects/:projectId`, que tem um `*` próprio por escolha, para mandar ao board). Um teste fixa esse comportamento.

**Rationale**: Espelha o padrão já usado para projetos (`ProjectLayout` com `Outlet`), mantém a navbar e os modais do `AppShell` (criar projeto, "Visualizar todos") sem duplicação, e o `index` com `replace` cumpre FR-002 (o botão voltar não retorna a `/settings`).

**Alternatives considered**:
- *Shell novo e separado do `AppShell`*: duplicaria navbar, modais e o `ShellContext`. Rejeitado.
- *Redirecionar no componente da página*: um render a mais e histórico sujo. Rejeitado.

---

## R2 — Qual sidebar mostrar

**Decision**: O `AppShell` decide pela URL: dentro de `/projects/:id` mostra a sidebar do projeto (como hoje); dentro de `/settings` mostra a sidebar de Configurações; fora disso, a coluna vazia de hoje (página inicial). O componente `Sidebar` vira genérico — recebe `items` (`to`, `label`, `icon`), `ariaLabel` e o estado de recolhimento — e os dois conjuntos de itens ficam em `ProjectSidebar` e `SettingsSidebar` (ou em constantes passadas ao mesmo componente).

**Rationale**: O estado `collapsed` já vive no `AppShell` via `useSidebarCollapsed()`, então as duas sidebars compartilham a preferência de graça (FR-011) e o mesmo visual, tooltip nativo e controle de recolher (FR-010). Manter a decisão no `AppShell` evita que a sidebar pisque ao navegar entre telas de Configurações.

**Alternatives considered**:
- *Sidebar renderizada por cada layout (`ProjectLayout`, `SettingsLayout`)*: exigiria mover o grid do `AppShell` para dentro dos layouts e o `collapsed` para cima ou para o contexto. Mais mudança sem ganho.
- *Componente de sidebar separado copiado*: duplicação de estilos. Rejeitado.

O item "Usuários" entra na lista só quando `can('users.manage')` (FR-008). "Voltar ao dashboard" usa `ArrowLeft` e aponta para `projectPath(selectedId)` ou `/` (FR-009); como esse destino nunca casa com uma URL de `/settings`, ele nunca aparece destacado.

---

## R3 — "Projeto selecionado" fora das telas de projeto

**Decision**: Um hook `useSelectedProject()` que devolve o id selecionado:
- em `/projects/:id/*`: o id da URL (comportamento atual);
- em `/settings/*`: o primeiro id de `useRecentProjects(projects).recent` — a lista de recentes já filtrada pelos projetos que existem —, ou `undefined` (FR-016, sem fallback para o primeiro projeto);
- em qualquer outra rota: `undefined`.

`ProjectSwitcher` (rótulo e `aria-current`), `AllProjectsModal` (`aria-current`, se houver) e `SettingsSidebar` ("Voltar ao dashboard") passam a usar esse hook em vez de `parseProjectPath`.

**Rationale**: Não cria armazenamento novo: a lista de recentes por usuário já existe em `services/preferences.ts`, já se atualiza na mesma aba (`RECENT_CHANGED_EVENT`) e em outras abas (`storage`), e `useRecentProjects` já descarta ids de projetos que não existem mais. Isso cobre de graça os casos de borda "projeto excluído", "armazenamento indisponível" e "recentes alterados em outra aba".

**Alternatives considered**:
- *Novo item "projeto selecionado" em `localStorage`*: duplicaria a informação dos recentes e poderia divergir deles. Rejeitado.
- *Guardar o projeto no `ShellContext` em memória*: perde-se ao recarregar (viola o cenário 2 da US2). Rejeitado.
- *Mesma regra do `HomeRedirect` (com fallback para o primeiro projeto)*: rejeitada pelo usuário na sessão de levantamento.

---

## R4 — Runner e "Tempo real" nas Configurações

**Decision**: `SettingsLayout` resolve `selectedId` (R3) e renderiza um filho com `key={selectedId}` que faz o mesmo que o `ProjectLayout` faz para a navbar: `useQuery(project)`, `useWebSocket(selectedId)` e `setProjectStatus({ project, connected })`, limpando com `setProjectStatus(null)` ao desmontar. Sem projeto selecionado, só limpa o status. A navbar não muda: continua mostrando runner e pílula quando `status` não é nulo.

Extrair o trecho comum para um hook `useProjectStatusSync(projectId)` usado pelos dois layouts.

**Rationale**: O botão do runner lê a query `project(id)` que os eventos `RUNNER_STATUS` do WebSocket atualizam, e a pílula lê `connected` do mesmo hook; reabrir a mesma conexão nas Configurações dá exatamente o comportamento das telas de projeto (FR-017, US2 cenários 4 e 5). O `key` força uma conexão nova ao trocar de projeto (FR-019), igual ao `ProjectLayoutKeyed`.

**Alternatives considered**:
- *Subir o WebSocket para o `AppShell`*: mudaria o ciclo de vida da conexão das telas de projeto (hoje reconecta só quando o projeto muda) e o teste do `ProjectLayout`. Mais risco que ganho.
- *Só o botão do runner, sem pílula*: rejeitado pelo usuário ("tudo, igual ao projeto").

O `useWebSocket` também aplica eventos de cards e entregas ao cache; nas Configurações não há telas lendo esses dados, então isso é inócuo (só mantém o cache quente para a volta ao dashboard).

---

## R5 — Trocar de projeto sem sair das Configurações

**Decision**: Um hook `useOpenProject()` que devolve `open(projectId)`:
- em `/settings/*`: `touch(projectId)` (topo dos recentes) e nada mais — o `useSelectedProject` reage ao `RECENT_CHANGED_EVENT`, o `SettingsLayout` remonta a conexão pelo `key` e a navbar se atualiza (FR-019);
- em qualquer outra rota: `navigate(switchProjectPath(pathname, projectId))`, o comportamento atual (FR-020).

`ProjectSwitcher.select` e `AllProjectsModal.open` passam a usá-lo.

**Rationale**: Uma única regra para os dois pontos de troca, testável isoladamente. `touchRecent` já existe e já dispara o evento.

**Alternatives considered**:
- *Lógica duplicada em cada componente*: rejeitado; os dois precisam se comportar igual (US3, cenário 4).

`touch` depende de `ready` (usuário carregado) em `useRecentProjects`; dentro do `AppShell` o `RequireAuth` já garante o usuário, mas o hook deve ignorar a chamada enquanto `ready` for falso, como o `ProjectLayout` faz.

---

## R6 — Endereços e rótulos em `paths.ts`

**Decision**:
- `SETTINGS_PATH = '/settings'`, `SETTINGS_LABEL = 'Configurações'` (menu do avatar).
- `GLOBAL_SETTINGS_PATH = '/settings/globals'` (rótulo atual mantido).
- `TOKENS_PATH = '/settings/tokens'` (rótulo atual mantido).
- `USERS_PATH = '/settings/users'` (sem mudança).
- `BACK_TO_DASHBOARD_LABEL = 'Voltar ao dashboard'`.
- `SECTION_LABELS.settings = 'Propriedades'` (a chave e o segmento `settings` da URL do projeto não mudam — FR-022).
- `isSettingsPath(pathname)` para R2, R3 e R5.

**Rationale**: Todos os lugares que hoje montam esses endereços já importam as constantes; mudar o valor em um ponto move os links. O `useDocumentTitle(SECTION_LABELS.settings, …)` do `SettingsPage` passa a mostrar "Propriedades" sem tocar na página.

---

## R7 — Navbar e menu do avatar

**Decision**: Remover do `Navbar` os dois `IconLink` (chave e engrenagem), os `useMatch` que os acompanhavam e o styled `IconLink` se ficar sem uso. No `UserMenu`, trocar o item condicionado a `users.manage` por um `ItemLink` incondicional "Configurações" (`Settings` do lucide) para `SETTINGS_PATH`, logo antes de "Sair" (FR-013 a FR-015).

**Rationale**: Mudança direta; nenhuma outra tela depende desses ícones.

---

## R8 — Documentação que aponta para `/tokens`

**Decision**: Atualizar `README.md` (seção do servidor MCP, "No ícone de chave da navbar…") e `mcp-server/README.md` ("um token gerado em `/tokens`") para "menu do avatar → Configurações → Tokens de acesso (`/settings/tokens`)" (FR-024).

**Rationale**: Sem redirecionamento, essas instruções quebrariam. Os demais `/tokens` no repositório são o endpoint da API (`/api/v1/me/tokens`) e comentários de tipos, que não mudam.

---

## R9 — Testes

**Decision** (Vitest + Testing Library, já usados):
- `routes/paths.test.ts`: novos valores e `isSettingsPath`.
- `routes/AppRoutes.test.tsx`: substituir os testes de `/settings` antigo; cobrir `/settings` → `/settings/globals` com `replace`; `/tokens` → `/`; `/settings/foo` → `/`; sidebar de Configurações com e sem `users.manage`; navbar mostrando o recente com runner e pílula; "Nenhum projeto" sem recente; troca de projeto pelo seletor e pelo modal sem sair; "Voltar ao dashboard" com e sem projeto; "Novo projeto" nas Configurações indo ao runner.
- `components/layout/Sidebar.test.tsx`: adaptar ao componente genérico; rótulo "Propriedades"; preferência compartilhada entre as duas listas.
- `components/layout/Navbar.test.tsx`: remover os testes dos ícones; garantir que não existem.
- `components/auth/UserMenu.test.tsx`: "Configurações" para membro e admin, antes de "Sair"; sem "Usuários".
- `components/projects/ProjectSwitcher.test.tsx` e `AllProjectsModal.test.tsx`: troca nas Configurações não navega; nas telas de projeto, navega.
- Página de Configurações globais: link de Usuários ausente.

**Rationale**: Cobre FR-023 e mantém SC-005 (testes de `TokensPage` e `UsersPage` seguem valendo, só com o endereço novo).
