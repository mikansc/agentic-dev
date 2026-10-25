# Research: Refatoração da Navegação do Frontend

**Feature**: `005-frontend-navigation-refactor` | **Date**: 2026-10-25

Cada item resolve uma incógnita do Technical Context do [plan.md](plan.md).

---

## R1. Roteamento no navegador

- **Decision**: adotar `react-router` **8.x** (`^8.4.0`) no modo declarativo (`BrowserRouter`, `Routes`, `Route`, `NavLink`, `Navigate`, `useParams`, `useNavigate`, `useLocation`). Os testes usam `MemoryRouter`.
- **Rationale**:
  - O frontend hoje não tem roteador; as abas são `useState` em `AppShell.tsx`.
  - O spec exige endereço próprio por página (FR-026), histórico do navegador (FR-028) e aba interna no endereço (FR-035). Tudo isso é o caso de uso central de um roteador.
  - O modo declarativo não exige loaders, actions nem plugin de build, e convive com o React Query, que continua sendo a camada de dados.
  - O 8.x declara `react >= 19.2.7` como peer, compatível com o `react ^19.3.1` do projeto. Conferimos que `8.4.0` exporta toda a API listada acima.
  - `NavLink` aplica `aria-current="page"` sozinho, o que atende o destaque do item ativo (FR-020) de forma acessível.
- **Alternatives considered**:
  - *Roteador próprio sobre a History API* (~80 linhas): elimina a dependência, mas reimplementa casamento de padrões, links, `aria-current`, redirecionamentos e um roteador em memória para testes. É mais código para manter do que a dependência custa.
  - *Modo "framework" do React Router (loaders/SSR)*: exige plugin Vite e reestrutura o carregamento de dados que já está em React Query. É desproporcional.
  - *`HashRouter`*: dispensaria mudança no backend (R2), mas gera URLs `/#/projects/…`. Ele também colide com âncoras e é pior para compartilhar links. Fica como plano B se o fallback do backend for vetado.
  - *TanStack Router*: tem boa tipagem, mas exige mais configuração (árvore de rotas tipada, geração de código opcional) para um app de seis rotas.

## R2. Links diretos em produção (fallback de SPA)

- **Decision**: no backend, trocar o `StaticFiles(directory, html=True)` montado em `/` por uma subclasse `SpaStaticFiles`. Ela devolve `index.html` quando o arquivo pedido não existe, **somente** para requisições `GET`/`HEAD` cujo caminho não começa com `api/`, `ws/`, `health` ou `docs`/`openapi.json`, e cujo último segmento não tem extensão. Cobrir isso com testes em `backend/tests/test_hosting.py`.
- **Rationale**:
  - Hoje `GET /projects/abc/board` devolve 404 no deploy de produção (Render/Docker), porque o `StaticFiles` só resolve arquivos reais. FR-027 (recarregar ou abrir o endereço) quebraria em produção.
  - O Vite dev server já faz esse fallback por padrão, então o problema só aparece em produção. Por isso precisa de teste.
  - Excluir caminhos com extensão evita que um `.js` inexistente receba HTML (erro de MIME difícil de diagnosticar). Excluir os prefixos de API mantém os 404 JSON da API.
  - O `BasicAuthMiddleware` continua na frente de tudo, sem mudança de segurança.
- **Alternatives considered**:
  - *Rota catch-all `@app.get("/{path:path}")`*: competiria com rotas reais e com o mount de estáticos, e é mais frágil quanto à ordem de registro.
  - *Exception handler global de 404*: afetaria também os 404 da API.
  - *`HashRouter`*: ver R1.

## R3. Estrutura de URLs

- **Decision**:

  | Endereço | Página |
  |---|---|
  | `/` | redireciona para o projeto recente (ou o primeiro) → `/projects/:id/board` |
  | `/projects/:projectId` | redireciona para `board` |
  | `/projects/:projectId/board` | Kanban |
  | `/projects/:projectId/deliveries/:tab?` | Entregas; `tab` ∈ {omitido = Ativas, `archive`} |
  | `/projects/:projectId/pipelines/:tab?` | Pipelines; `tab` ∈ {omitido = Fases, `columns`} |
  | `/projects/:projectId/agents` | Agentes |
  | `/projects/:projectId/runner` | Configuração do runner |
  | `/projects/:projectId/*` (outro) | redireciona para `board` |
  | qualquer outro | redireciona para `/` |

  Detalhes no contrato [contracts/ui-routes.md](contracts/ui-routes.md).
- **Rationale**:
  - As abas internas (Entregas, Pipelines) usam **um único `Route` com segmento opcional**, e não duas rotas. Assim o mesmo elemento React continua montado ao trocar de aba, e o rascunho não salvo de Pipelines sobrevive à troca (FR-034) sem subir estado para fora do componente.
  - Segmento de caminho, em vez de `?tab=`, mantém URLs legíveis e casa com a forma das seções.
  - Valor de aba desconhecido cai na aba padrão.
  - A seção é o último segmento conhecido. Por isso trocar de projeto preservando a seção (FR-007) é só substituir o `:projectId` no caminho atual.
- **Alternatives considered**:
  - *Query string `?tab=archive`*: funciona, mas mistura dois mecanismos de endereço para a mesma ideia.
  - *Rotas filhas com `<Outlet>` para as abas*: desmontaria o conteúdo de cada aba ao trocar e exigiria subir o rascunho de Pipelines.
  - *Prefixo `/p/:id`*: é mais curto, mas menos legível. Não há colisão com `/api/v1/projects`, que vive sob `/api`.

## R4. Token do runner após criar projeto

- **Decision**: depois da criação, `navigate('/projects/:id/runner', { state: { runnerToken } })`. `RunnerPage` lê `location.state?.runnerToken` e o passa como `freshToken` ao `RunnerSetup` existente. Em seguida faz `navigate(location.pathname, { replace: true, state: null })`, que limpa o state.
- **Rationale**:
  - O token é segredo de exibição única. Ele **nunca** pode ir para a URL (histórico, logs, compartilhamento).
  - O `history.state` não aparece no endereço.
  - Limpar o state logo após a leitura impede que o token reapareça ao voltar ou avançar no histórico. O `RunnerSetup` já guarda o token no próprio `useState` durante a visita, então o comportamento atual se mantém.
- **Alternatives considered**:
  - *Estado global em contexto*: funciona, mas o token ficaria vivo em memória além da página.
  - *Query string*: vetada por segurança.

## R5. Projetos recentes e preferência da sidebar (persistência)

- **Decision**: guardar no `localStorage`, por usuário, através de um módulo `services/preferences.ts` com leitura e escrita protegidas por `try/catch` e validação de forma:
  - `agentic:v1:<username>:recent-projects`: array de até 5 IDs de projeto, mais recente primeiro;
  - `agentic:v1:<username>:sidebar-collapsed`: `"true"`/`"false"`.

  O `username` vem de `/me` (já carregado por `usePermissions`). Enquanto `/me` não respondeu, ou se falhou, usa-se `anonymous`.
- **Rationale**:
  - O spec define recentes e sidebar como preferência de interface por usuário e navegador, sem backend (Assumptions).
  - O deploy aceita vários logins (`AGENTIC_ADMIN_USERS`), então a chave inclui o usuário para não misturar históricos num navegador compartilhado.
  - Guardar só IDs (e não nomes) evita dados obsoletos: o nome e o status vêm sempre da lista de projetos já carregada. IDs que não existem mais são filtrados na leitura (FR-005), e o projeto inexistente aberto por link é removido (Edge Cases).
  - `try/catch` cobre modo privado e armazenamento bloqueado. Nesse caso o app funciona sem persistir.
  - O prefixo `v1` permite migrar o formato sem ler lixo.
- **Alternatives considered**:
  - *Endpoint de preferências no backend*: sincronizaria entre dispositivos, mas exige migração, schema e testes para algo que o spec declarou local.
  - *Chave só por navegador*: mais simples, mas contraria "por usuário".
  - *Cookie*: iria para o servidor a cada requisição sem necessidade.

## R6. Sidebar recolhível

- **Decision**:
  - O layout é um grid de duas colunas (`sidebar | conteúdo`), abaixo da navbar fixa. A coluna da sidebar alterna entre ~220 px e ~56 px. A largura muda pelo `grid-template-columns`, então o conteúdo se expande sozinho (FR-023).
  - Recolhida, cada `NavLink` mostra só o ícone, com `title="<Seção>"` (tooltip nativo, pedido no spec) e `aria-label="<Seção>"`, que mantém o nome acessível porque o `title` sozinho não é confiável para leitores de tela.
  - Um botão no rodapé da sidebar alterna o estado, com `aria-expanded` e `aria-controls`.
  - O estado inicial vem da preferência salva (R5). Sem preferência, a sidebar começa recolhida quando `window.matchMedia('(max-width: 760px)')` casa (FR-025).
- **Rationale**: o mesmo breakpoint de 760 px já existe em `AppShell`. Transição de largura de 150 ms, desligada com `prefers-reduced-motion`. SC-004 pede ≥ 150 px de ganho, e 220 − 56 = 164 px.
- **Alternatives considered**:
  - *Sidebar sobreposta (drawer) no mobile*: é melhor em telas muito estreitas, mas é escopo extra. O modo só-ícones já resolve 375 px.
  - *Tooltip customizado*: o spec pede explicitamente o tooltip nativo.

## R7. Seletor de projeto (dropdown) e modal de todos os projetos

- **Decision**:
  - **Dropdown**: componente próprio em styled-components no padrão *menu button*: botão com `aria-haspopup="menu"` e `aria-expanded`, e lista com `role="menu"` e itens `role="menuitem"`. Setas ↑/↓ movem o foco, Enter ativa, Esc fecha e devolve o foco ao botão, e clique fora fecha (FR-006). O último item é "Visualizar todos".
  - **Modal de todos os projetos**: reutiliza `components/layout/Modal.tsx`. Leva um `Input` de busca com foco automático, um botão "Novo projeto" ao lado (FR-012) e uma `<table>` com as colunas Nome, Repositório e Runner. A linha inteira é clicável, e o nome é um `<button>` para acesso por teclado. O projeto atual é marcado com "Atual" e `aria-current`.
  - **Filtro**: `normalize(s) = s.normalize('NFD').replace(/\p{Diacritic}/gu, '').toLowerCase()`, comparado com `includes` sobre a lista em memória (FR-009).
  - Ao abrir a modal, `invalidateQueries(queryKeys.projects)` atualiza o status do runner dos outros projetos, já que o WebSocket só acompanha o projeto atual.
- **Rationale**:
  - Não há biblioteca de componentes no projeto, e a constituição fixa styled-components. Um menu simples não justifica uma dependência headless.
  - Filtrar em memória 500 itens é sub-milissegundo (SC-008).
  - `GET /projects` já retorna a lista completa com `runner_online`, então não há mudança de API.
- **Alternatives considered**:
  - *`<select>` nativo*: não comporta o botão "Visualizar todos" nem estilos.
  - *Radix/Headless UI*: dependência nova para dois componentes.
  - *Busca no servidor*: desnecessária na escala atual (Assumptions).

## R8. Status do runner na navbar em tempo real

- **Decision**:
  - `useWebSocket(projectId)` passa a ser chamado no layout do projeto (`ProjectLayout`), e não dentro da página. Uma conexão por projeto atual, como hoje.
  - O botão de status lê `queryKeys.project(projectId)`, que o handler `RUNNER_STATUS` já atualiza via `setQueryData`. O botão é um `Link` para `runner` com aparência de botão, ícone e texto "Runner online/offline", então não depende só de cor (FR-015).
  - O indicador "Tempo real/Reconectando…" (`connected`) vai para a navbar (FR-019). Como o `useWebSocket` fica no `ProjectLayout`, o valor chega à navbar por um contexto leve (`ProjectContext`: `{ project, connected }`).
- **Rationale**:
  - Nenhuma mudança de protocolo. O `RUNNER_STATUS` já existe e é enviado na conexão e a cada mudança, o que atende SC-005.
  - Hoje o hook vive no workspace do projeto, e trocar de aba não reconecta. Colocá-lo no layout que envolve todas as páginas preserva isso: trocar de página não reconecta o WebSocket; trocar de projeto, sim.
- **Alternatives considered**:
  - *Polling de `GET /projects/:id`*: regressão em relação ao WebSocket.
  - *WebSocket global multi-projeto*: mudaria o protocolo e está fora do escopo.

## R9. Visualizador de logs (card aberto) e atalhos entre seções

- **Decision**:
  - O `openCard` continua como estado local, agora no `ProjectLayout`, exposto às páginas por `ProjectContext.openCard(card)`.
  - O visualizador fecha ao mudar `pathname` (efeito em `location.pathname`) e ao trocar de projeto, porque o layout é remontado com `key={projectId}` (Edge Cases).
  - O atalho "abrir catálogo de agentes" de `PipelineSettings` (`onOpenAgents`) passa a fazer `navigate('../agents')` (FR-038).
- **Rationale**: as páginas e componentes mudam o mínimo. `Board` e `DeliveriesView` continuam recebendo `onOpenCard` como prop.
- **Alternatives considered**: abrir o card por URL (`?card=…`) seria útil para compartilhar, mas está fora do escopo do spec.

## R10. Projeto inexistente e estados vazios

- **Decision**:
  - `ProjectLayout` trata 404 de `GET /projects/:id` com a página "Projeto não encontrado". Ela tem botões para abrir o seletor e "Visualizar todos", e chama `removeRecent(id)`.
  - Sem nenhum projeto, `/` mostra o convite atual para criar projeto. A navbar mostra o seletor com "Nenhum projeto" e o botão de criação, sem o botão de status. A sidebar não é renderizada.
  - Outros erros (rede, 5xx) mostram `ErrorText` com `errorMessage`, como hoje.
- **Rationale**: atende os Edge Cases do spec com os componentes de erro que já existem.

## R11. Título da aba do navegador

- **Decision**: um hook `useDocumentTitle(parts)` define `document.title = "<Página> · <Projeto> · Agentic Dev"` em cada página (FR-030).
- **Rationale**: é trivial, não precisa de dependência e é testável via `document.title`.

## R12. Estratégia de testes

- **Decision**:
  - **Frontend (Vitest + Testing Library)**:
    - `renderWithProviders` ganha a opção `route` (envolve em `MemoryRouter initialEntries`).
    - Testes novos: `AppRoutes.test.tsx` (redirecionamentos, link direto, seção desconhecida, projeto inexistente), `ProjectSwitcher.test.tsx` (5 recentes, ordem, Esc, teclado), `AllProjectsModal.test.tsx` (busca sem acento, vazio, criar), `Sidebar.test.tsx` (recolher, `title`/`aria-label`, persistência), `RunnerStatusButton.test.tsx` (online/offline, link, atualização via `setQueryData`) e `preferences.test.ts` (localStorage indisponível, dados inválidos, limite 5, dedupe).
    - Os testes existentes de `DeliveriesView` e `PipelineSettings` são ajustados para a aba vir da rota. Ganham um caso de rascunho preservado entre abas.
  - **Backend (pytest)**: casos novos em `test_hosting.py` para o fallback de SPA. Deep link devolve `index.html`. `/api/v1/naoexiste` continua 404 JSON. `/assets/inexistente.js` continua 404. Basic auth continua exigido no deep link.
- **Rationale**: a constituição (V) exige testes para endpoints HTTP, e o fallback altera o comportamento HTTP do servidor. O spec (SC-007) exige que os fluxos já testados continuem passando.
