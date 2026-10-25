# Contract: Rotas e navegação da interface

**Feature**: `005-frontend-navigation-refactor`

Este contrato define os endereços da aplicação web, o que cada um exibe e os elementos de navegação. Os testes de frontend verificam este contrato.

---

## 1. Mapa de rotas

| Endereço | Comportamento | Título da aba do navegador |
|---|---|---|
| `/` | Com projetos: `replace` para `/projects/<recente ou primeiro>/board`. Sem projetos: tela vazia com convite para criar projeto. | `Agentic Dev` |
| `/projects/:projectId` | `replace` → `/projects/:projectId/board` | — |
| `/projects/:projectId/board` | Página Kanban | `Kanban · <Projeto> · Agentic Dev` |
| `/projects/:projectId/deliveries` | Página Entregas, aba **Ativas** | `Entregas · <Projeto> · Agentic Dev` |
| `/projects/:projectId/deliveries/archive` | Página Entregas, aba **Arquivo** | `Entregas · <Projeto> · Agentic Dev` |
| `/projects/:projectId/pipelines` | Página Pipelines, aba **Fases da entrega** | `Pipelines · <Projeto> · Agentic Dev` |
| `/projects/:projectId/pipelines/columns` | Página Pipelines, aba **Colunas do Kanban** | `Pipelines · <Projeto> · Agentic Dev` |
| `/projects/:projectId/agents` | Página Agentes | `Agentes · <Projeto> · Agentic Dev` |
| `/projects/:projectId/runner` | Página de configuração do runner | `Runner · <Projeto> · Agentic Dev` |
| `/projects/:projectId/deliveries/<outro>` e `/pipelines/<outro>` | `replace` para a aba padrão da página | — |
| `/projects/:projectId/<outro>` | `replace` → `/projects/:projectId/board` | — |
| qualquer outro caminho | `replace` → `/` | — |

**Projeto inexistente** (qualquer rota `/projects/:projectId/…` cujo `GET /api/v1/projects/:projectId` responda 404): exibe "Projeto não encontrado" com os botões "Escolher projeto" e "Visualizar todos", e remove o ID dos recentes. A URL não muda.

**Regras de rota**
- Entregas e Pipelines são **uma rota cada**, com segmento opcional (`deliveries/:tab?`, `pipelines/:tab?`). Trocar de aba não desmonta a página.
- Toda navegação iniciada pelo usuário (sidebar, abas, seletor, tabela, botão de status) é `push`. Redirecionamentos e normalizações são `replace`.
- Trocar de projeto substitui apenas o segmento `:projectId` do caminho atual.

## 2. Navbar (`<header>` com `role="banner"`)

Ordem, da esquerda para a direita:

| # | Elemento | Contrato |
|---|---|---|
| 1 | Identidade "Agentic Dev" | Link para `/` |
| 2 | Seletor de projeto | `button` com `aria-haspopup="menu"` e `aria-expanded`. Rótulo: nome do projeto atual, ou "Nenhum projeto". Nome longo truncado, com o nome completo em `title`. |
| 3 | Botão "Novo projeto" | `button` com `aria-label="Novo projeto"`. Abre a `ProjectForm` existente. |
| 4 | Botão de status do runner | `a` (link) para `/projects/:id/runner` com aparência de botão, texto "Runner online" ou "Runner offline", ícone e cor distintos, e `data-testid="runner-status"`. Fica oculto sem projeto atual. |
| 5 | Indicador "Tempo real"/"Reconectando…" | Somente leitura, com `title="Conexão em tempo real com o backend"`. Fica oculto sem projeto atual. |

### 2.1 Dropdown do seletor (`role="menu"`, `aria-label="Projetos recentes"`)

- Itens `role="menuitem"`: até 5 projetos recentes, do mais recente para o mais antigo. O atual tem `aria-current="true"`.
- Último item: `menuitem` "Visualizar todos", sempre presente.
- Teclado: ↓/↑ movem o foco, Enter/Espaço ativam, Esc fecha e devolve o foco ao seletor, Tab fecha. Clique fora fecha.
- Selecionar um projeto: fecha, navega (push) para o mesmo caminho com o novo `:projectId` e o registra nos recentes.

### 2.2 Modal "Todos os projetos" (`role="dialog"`, `aria-label="Todos os projetos"`)

- Cabeçalho do corpo: `input` `type="search"` com `aria-label="Buscar projeto por nome"` e foco automático. Ao lado, o botão "Novo projeto".
- Tabela com as colunas **Nome**, **Repositório** e **Runner** (online/offline). A linha do projeto atual leva o selo "Atual".
- Filtro: `nome` contém o texto, sem diferenciar maiúsculas/minúsculas nem acentos, a cada tecla.
- Sem resultados: linha única com "Nenhum projeto corresponde à busca."
- Ativar uma linha (clique, ou Enter no botão do nome): fecha a modal, navega para o projeto (mantendo a seção atual) e o registra nos recentes.
- "Novo projeto": fecha esta modal e abre a `ProjectForm`.
- Ao abrir: recarrega a lista de projetos (`invalidateQueries(['projects'])`).

### 2.3 Criação de projeto

- As duas origens abrem o mesmo `ProjectForm` (sem mudança de campos ou regras).
- No sucesso: invalida a lista de projetos, registra o novo ID nos recentes e navega (push) para `/projects/<novo>/runner` com `state: { runnerToken }`. A página do runner exibe o token uma única vez e limpa o `state` (`replace`).

## 3. Sidebar (`<nav aria-label="Seções do projeto">`)

- Itens, em ordem: **Kanban** (`board`), **Entregas** (`deliveries`), **Pipelines** (`pipelines`), **Agentes** (`agents`). Não há item Runner.
- Cada item é um link (`NavLink`) para `/projects/:id/<seção>`. O item ativo tem `aria-current="page"`. Na página do runner, nenhum item fica ativo.
- Expandida: ícone + nome visível.
- Recolhida: apenas o ícone, com `title="<Nome>"` (tooltip nativo) e `aria-label="<Nome>"`.
- Botão de alternância: `aria-label="Recolher menu"` ou `"Expandir menu"`, com `aria-expanded` refletindo o estado e `aria-controls` apontando para a lista.
- O estado persiste por usuário em `localStorage` (ver [data-model.md](../data-model.md#sidebarpreference)).
- A sidebar não é renderizada quando não há projeto atual.

## 4. Abas internas

Padrão WAI-ARIA *tabs* com ativação por link: `role="tablist"` contendo links com `role="tab"`, `aria-selected` e `aria-controls`. O painel tem `role="tabpanel"`.

| Página | Abas (rótulo → caminho) | Padrão |
|---|---|---|
| Entregas | "Ativas" → `deliveries` · "Arquivo" → `deliveries/archive` | Ativas |
| Pipelines | "Fases da entrega" → `pipelines` · "Colunas do Kanban" → `pipelines/columns` | Fases da entrega |

- Pipelines: o rascunho não salvo é preservado entre abas. O botão "Salvar pipeline" fica visível nas duas abas e grava o rascunho inteiro (fases + colunas).
- Entregas: ao desarquivar no relatório, navega para `deliveries` (aba Ativas) com a entrega desarquivada selecionada (comportamento atual).

## 5. Atalhos e visualizador de logs

- O link "catálogo de agentes" em Pipelines navega (push) para `/projects/:id/agents`.
- O visualizador de logs de um card fecha quando o caminho muda ou o projeto muda.
