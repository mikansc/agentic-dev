# UC010 - Monitorar Portfólio e Estado Operacional da Instância

## 1. Visão Geral
- **ID:** UC010
- **Domínio:** Portfólio, Operações, Projetos e Agentes
- **Objetivo:** Oferecer uma página inicial enxuta (*launcher*) com o portfólio de projetos e atividade recente, acompanhada por uma faixa operacional em tempo real no shell, por uma paleta de comandos acionável via teclado (`Cmd/Ctrl-K`) e pela entrada global **Templates** para criação de projetos por template.
- **Superfícies de Acesso:** Interface Web (`/`, shell global `AppShell`, `OperationsStrip`, `CommandPalette`, entrada **Templates**), API REST (`GET /api/v1/operations/summary`, `GET /api/v1/projects`), WebSocket (`/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** WebSocket Hub (`/ws/clients`), Local Runners.
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode visualizar o resumo operacional e todos os projetos da instância (não há ACL por projeto); tokens pessoais de escopo `runner` não acessam essas rotas.

## 3. Pré-condições
- Usuário autenticado na aplicação web (`RequireAuth` validado via `GET /api/v1/me`).

## 4. Pós-condições
- **Em caso de sucesso:**
  - Página inicial lista projetos (com recentes priorizados e selo neutro `Recente`, URL do repositório e `ProjectStatusChip` ao vivo) e até 8 itens de atividade recente (`ActivityItem`).
  - Faixa operacional exibe contagem consolidada (`running`, `queued`, `failed`) ou `"Sem atividade"` quando tudo zerado, tokens gastos hoje e estado da conexão (`Ao vivo` / `Reconectando…`).
  - Paleta de comandos executa navegação ou ações registradas pelo contexto atual (ex.: `Novo projeto`, `Novo card`, ações da seleção em lote).
- **Em caso de falha:**
  - Erros de carregamento na Home exibem aviso com botão **Tentar novamente**; perda de conexão atualiza o indicador da faixa para `Reconectando…`.

## 5. Fluxo Principal
1. Ao entrar na raiz `/`, `HomePage` carrega a lista de projetos (`GET /api/v1/projects`), identifica os recentes salvos localmente (`useRecentProjects`) e consulta `GET /api/v1/operations/summary?tz=<IANA>`.
2. Simultaneamente, `OperationsStrip` no shell consulta o resumo operacional (global na Home/Configurações/Runner, ou filtrado por `project_id` dentro de um projeto) e monitora eventos WebSocket em `/ws/clients` (quando em contexto de projeto) para atualizar contagens ao vivo.
3. O backend em `operations.summarize` agrega cards ativos (`TaskCard.status`: `running` vs `queued`/`waiting_slot`/`waiting_clone` vs `failed`/`runner_disconnected`) somados aos jobs de épico em andamento (`Epic.job_action`), calcula `tokens_today` reutilizando `usage.summarize` no fuso horário do cliente e lista os 8 cards não arquivados e não `idle` modificados mais recentemente.
4. Na Home, o usuário seleciona um projeto para abrir seu Kanban padrão (`/projects/:projectId/board`) ou aciona **Novo projeto** (única ação primária da página).
5. De qualquer página, o usuário pressiona `Cmd/Ctrl-K` (ou aciona a paleta) para abrir `CommandPalette`, digita com normalização sem acentos, navega com setas (`aria-activedescendant` e foco preso por `Tab`) e pressiona `Enter` para saltar para um projeto, `/templates`, `/runner`, `/settings` ou executar uma ação registrada.

## 6. Fluxos Alternativos
- **FA01 - Instância sem projetos:**
  1. Quando `projects` está vazio, `HomePage` exibe `EmptyState` explicativo com a ação primária **Criar o primeiro projeto**.
- **FA02 - Instância ociosa:**
  1. Quando `running`, `queued` e `failed` são todos zero, `OperationsStrip` colapsa os contadores em um único badge neutro `"Sem atividade"`, evitando ruído visual.
- **FA03 - Comandos contextuais na paleta:**
  1. Páginas como `BoardPage` e `Board` registram dinamicamente comandos no `ShellContext` (ex.: `Novo card`, `Executar seleção`, `Cancelar seleção`, `Mover seleção…`).
- **FA04 - Entrada global de Templates:**
  1. O shell mantém a entrada **Templates** na faixa operacional (`IconLink` para `/templates`) e na paleta de comandos (`nav-templates`, com o hint "Criar projeto por template"), acessível independentemente do projeto aberto.
  2. A seleção abre a página `/templates` com as abas **Criar projeto** e **Gerenciar templates** (UC038 e UC039).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | `GET /api/v1/operations/summary` recebe `project_id` inexistente | Retorna `"Projeto não encontrado"`. |
| `401 unauthenticated` | Sessão expirada ou inexistente | `RequireAuth` redireciona para `/login`. |
| Queda de WebSocket ou erro de rede | Socket `/ws/clients` desconectado ou polling falha | `OperationsStrip` exibe `Reconectando…`; `HomePage` oferece botão **Tentar novamente**. |

## 8. Regras de Negócio
- **RN01:** As contagens globais da instância são exatamente a soma das contagens por projeto (`running` inclui cards em `running` e jobs de épico com `job_id != null`; `queued` inclui cards em `queued`/`waiting_slot`/`waiting_clone` e jobs de épico sem `job_id`).
- **RN02:** Cards `idle` não aparecem na lista de atividade recente (`_recent`).
- **RN03:** A telemetria operacional da instância é exibida uma única vez no shell (`OperationsStrip`), sem duplicação em painel extra na Home.
- **RN04:** Projetos recentes e estado de recolhimento da sidebar são persistidos localmente no navegador por usuário.
- **RN05:** A entrada **Templates** é uma rota de nível de aplicação (`/templates`), disponível na faixa operacional e na paleta de comandos, sem depender de um projeto estar aberto.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/operations/summary`, `GET /api/v1/projects`, rota `/templates` (entrada **Templates** na faixa operacional e na paleta), WS `/ws/clients`.
- **Modelos / Tabelas Principais:** `projects`, `task_cards`, `epics`, `usage_records`, `repo_templates`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/operations.py`, `backend/app/services/operations.py`, `backend/app/schemas/operations.py`, `frontend/src/pages/HomePage.tsx`, `frontend/src/pages/TemplatesPage.tsx`, `frontend/src/components/home/RecentActivity.tsx`, `frontend/src/components/operations/OperationsStrip.tsx`, `frontend/src/components/layout/CommandPalette.tsx`, `frontend/src/components/layout/AppShell.tsx`, `frontend/src/routes/paths.ts`.
- **Specs e ADRs Relacionados:** `specs/037-home-shell-redesign/spec.md`, `specs/038-home-shell-refine/spec.md`, `specs/005-frontend-navigation-refactor/adr-0004-frontend-routing.md`.
