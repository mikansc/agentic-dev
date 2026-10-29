# Contract: UI de Discover

## Rotas (`src/routes/AppRoutes.tsx`, `src/routes/paths.ts`)

| Rota | Página |
|---|---|
| `projects/:projectId/discover` | `DiscoverPage` |
| `projects/:projectId/discover/:ideaId` | `IdeaChatPage` |
| `projects/:projectId/discover/:ideaId/review` | `IdeaReviewPage` |

- `Section` ganha `discover`, com `SECTION_LABELS.discover = "Discover"`.
- `PROJECT_ITEMS` em `Sidebar.tsx` recebe o item "Discover" (ícone `Lightbulb`) logo antes de "Entregas".

## Dados (`src/services/api.ts`, `src/hooks/useWebSocket.ts`)

- **`api`:** `listIdeas`, `getIdea`, `createIdea`, `sendIdeaMessage`, `answerIdeaQuestions`, `retryIdeaMessage`, `cancelIdeaTurn`, `closeIdea`, `confirmIdea`, `discardIdea`, conforme [discover-api.md](discover-api.md).
- **`queryKeys`:** `ideas(projectId)` e `idea(ideaId)`.
- **`useWebSocket`:**
  - `DISCOVER_UPDATED` invalida `ideas(projectId)` e `idea(event.idea_id)`.
  - `DISCOVER_LOG` é repassado a assinantes via `useDiscoverLog(ideaId)` (estado local, limitado às últimas 200 linhas).
- **Runner online:** reaproveita o estado de `RUNNER_STATUS` já usado pela tela do runner, no hook existente ou em `useRunnerOnline(projectId)`.

## Componentes (`src/components/discover/`, styled-components)

| Componente | Comportamento |
|---|---|
| `IdeaComposer` | `TextArea` "Descreva sua ideia" e botão "Iniciar refinamento". Desabilitado com texto vazio, runner offline (aviso "Runner offline") ou sem agente (aviso com link para Pipelines → Discover). Ao enviar, navega para o chat. |
| `IdeaList` | Itens com título, `IdeaStatusBadge` e "última atividade" relativa. Clique abre o chat. Estado vazio com texto explicativo. |
| `ChatThread` | Lista de `MessageBubble` por `seq`, com rolagem para o fim a cada nova mensagem. |
| `MessageBubble` | `text` do usuário em texto simples e do agente em `Markdown`. `error` em estilo de alerta. `prd_status` como linha de sistema ("Gerando PRD…", "PRD gerado — Revisar", "Falha ao gerar PRD"). Selo "interrompida" ou "falhou" na mensagem do usuário; na última falha, botão "Reenviar". |
| `QuestionCard` | Uma seção por pergunta: chip com o `header`, enunciado e opções (radio ou checkbox conforme `multiSelect`), selo "Recomendada" e campo "Outro". O botão "Enviar respostas" só habilita com todas as perguntas respondidas. Em modo leitura (`answered`), mostra as escolhas a partir da mensagem `answers` correspondente. |
| `ThinkingIndicator` | Balão do agente com "Pensando…" animado (respeita `prefers-reduced-motion`), botão "Interromper" e, recolhida, a atividade de `DISCOVER_LOG`. |
| `ChatInput` | `TextArea` + "Enviar" (Enter envia, Shift+Enter quebra linha). Fica desabilitado com o motivo visível em quatro casos: turno ativo ("Aguardando o agente…"), perguntas pendentes ("Responda às perguntas acima"), runner offline e ideia fechada ou descartada (o input some e entra um banner). |
| `IdeaHeader` | Título, status e ações: "Fechar ideia" (habilitado só em `refining` sem turno ativo e com runner online) e "Descartar" (com `ConfirmDialog`). Em `closed`, link "Ver Entrega". Com rascunho existente, link "Revisar PRD". |
| `PrdReview` (`IdeaReviewPage`) | Campos título e objetivo, abas "Editar"/"Visualizar" para o PRD (`TextArea` / `Markdown`), botões "Voltar ao chat" e "Criar Entrega". Pré-preenchido com `idea.draft`. Se não houver rascunho, redireciona para o chat. Ao confirmar, navega para a Entrega criada. |
| `components/common/Markdown.tsx` | `react-markdown` + `remark-gfm`, sem HTML bruto, com tipografia do tema. |

## Fluxos visíveis

1. **Turno em andamento.** Enquanto `idea.active_turn` não for nulo, a tela mostra `ThinkingIndicator` e `ChatInput` desabilitado. O estado vem da API, então vale também ao reabrir a tela.
2. **Fechar ideia.** Ao clicar em "Fechar ideia", aparece a mensagem de sistema "Gerando PRD…" + `ThinkingIndicator`. Quando a `prd_status` vira `ready`, um toast/banner oferece "Revisar PRD"; não há navegação automática se o usuário estiver em outra tela.
3. **Entrega.** Na página da Entrega, se `source_idea_id` estiver presente, aparece o link "Ver conversa de origem" (FR-035).
4. **Pipelines.** `PipelineSettings` ganha a aba "Discover", com um único seletor de agente. A lista mostra só agentes com `can_write = false` e sem `command`.

## Testes (Vitest)

`QuestionCard.test.tsx`, `ChatInput.test.tsx`, `IdeaChatPage.test.tsx`, `IdeaReviewPage.test.tsx`, `DiscoverPage.test.tsx`, `useWebSocket.test.ts` (eventos novos) e `PipelineSettings.test.tsx` (aba Discover).
