# Contract: UI de Discover

O Discover tem dois passos: **registrar** a ideia (ela fica em *Aguardando refinamento*, sem agente nem Runner) e **iniciar o refinamento** na tela da ideia, depois de revisar o texto e o contexto. Rotas, componentes e textos abaixo vêm do código em `frontend/src/`; os testes ao fim do documento os travam.

## Rotas (`src/routes/AppRoutes.tsx`, `src/routes/paths.ts`)

| Rota | Página |
|---|---|
| `projects/:projectId/discover` | `DiscoverPage` |
| `projects/:projectId/discover/:ideaId` | `IdeaChatPage` |
| `projects/:projectId/discover/:ideaId/review` | `IdeaReviewPage` |

- `Section` ganha `discover`, com `SECTION_LABELS.discover = "Discover"`.
- `PROJECT_ITEMS` em `Sidebar.tsx` tem o item "Discover" (ícone `Lightbulb`).

## Dados (`src/services/api.ts`, `src/hooks/useWebSocket.ts`)

- **`api`:** `listIdeas`, `getIdea`, `createIdea`, `updateIdeaText`, `startIdeaRefinement`, `addIdeaFiles`, `getIdeaFile`, `deleteIdeaFile`, `addIdeaLink`, `removeIdeaLink`, `sendIdeaMessage`, `answerIdeaQuestions`, `retryIdeaMessage`, `retryIdeaTurn`, `restartPreview`, `restartIdea`, `cancelIdeaTurn`, `closeIdea`, `confirmIdea`, `discardIdea`, conforme [discover-api.md](discover-api.md).
- **`queryKeys`:** `ideas(projectId)`, `idea(ideaId)`, `ideaFile(ideaId, fileId)` e `restartPreview(ideaId, messageId)`.
- **`useWebSocket`:**
  - `DISCOVER_UPDATED` invalida `ideas(projectId)`, `idea(event.idea_id)`, `restartPreview` e `ideaFile` da ideia.
  - `DISCOVER_LOG` é repassado a assinantes via `useDiscoverLog(ideaId)` (estado local, limitado às últimas 200 linhas).

## Passo 1: registrar (`DiscoverPage`)

| Componente | Comportamento |
|---|---|
| `IdeaComposer` | `TextArea` "Descreva sua ideia", o botão **Registrar ideia** e **Importar ideias** (`ImportIdeasModal`, que só preenche o texto). Desabilitado com o texto vazio ou acima de 20 mil caracteres. Chama `createIdea` (só registra: não exige Runner nem agente) e navega para a tela da ideia. Sem agente de Discover no pipeline, mostra o aviso informativo "Nenhum agente de Discover configurado" com o link para Propriedades → Pipelines → Discover: registrar continua possível. Uma frase explica os dois passos. |
| `IdeaList` | Itens com título, `IdeaStatusBadge` (Aguardando refinamento, Em refinamento, Fechada, Descartada) e "última atividade" relativa. Clique abre a tela da ideia. Estado vazio explica que registrar não aciona o agente e que o refinamento começa na tela da ideia. |

## Passo 2: preparar e iniciar (`IdeaChatPage`, ideia `awaiting`)

Enquanto a ideia está em `awaiting`, a página mostra o `IdeaAwaitingPanel` no lugar da conversa e nenhum turno existe.

| Componente | Comportamento |
|---|---|
| `IdeaAwaitingPanel` | O texto registrado, com **Editar** (edição no lugar, contador "N / 20.000 caracteres", **Salvar** e **Cancelar**; `updateIdeaText` com `expected_revision`); enquanto o texto é editado, um aviso diz "O título não acompanha mais o texto. Para mudá-lo, use Editar título no topo da tela." (`idea-title-detached`, `IdeaAwaitingPanel.tsx`). O aviso "Ideia registrada, aguardando refinamento: o agente ainda não foi acionado…" e o botão **Iniciar refinamento**, desabilitado com o motivo visível quando falta agente (`agent`) ou há edição aberta (`editing`). |
| `IdeaContextSection` (no `IdeaSideCard`) | Seção "Contexto (N arquivos, N links)", aberta em `awaiting`. Arquivos: uso dos limites (arquivos, caracteres, barra de progresso), **Anexar arquivos** (`.md`/`.markdown`, pré-validação no navegador em `ideaContextFiles.ts` e recusas do servidor em `rejected[]`, com o motivo por arquivo), **Visualizar** (`IdeaFileViewerModal`, via `getIdeaFile`) e **Excluir** (com confirmação). Links: formulário **Adicionar link** (URL, título e descrição opcionais) e **Remover** (com confirmação). Aviso de que o contexto fica visível a todas as pessoas do projeto. Fora de `awaiting` a seção é só leitura. |
| `StartRefinementDialog` | Abre em **Iniciar refinamento**. Resume o que o agente vai receber: o texto (trecho de 280 caracteres, com "Mostrar o texto completo"), os arquivos (nome e tamanho) e os links (título ou endereço), e avisa que depois de iniciar nada disso pode ser alterado. Confirmar chama `startIdeaRefinement` com a `context_revision` que o resumo mostrou. Cancelar não altera nada. |
| `IdeaSideCard` | Em `awaiting`: **Iniciar refinamento**, **Fechar ideia** (desabilitado, com a explicação de que só existe depois do início) e **Descartar** (confirmação diz que a ideia ainda não foi enviada ao agente). |
| `ChatInput` | Em `awaiting` fica desabilitado com o motivo "Inicie o refinamento para conversar com o agente". |

### Recusas do início (`409`), mostradas no diálogo
A ideia continua em `awaiting` e nada muda em qualquer uma:

| Código | Comportamento da tela |
|---|---|
| `idea_changed` | Relê a ideia e mantém o diálogo aberto com o resumo novo e o aviso "A ideia foi alterada por outra pessoa"; a pessoa confere e confirma de novo. |
| `discover_agent_missing` | Texto no diálogo; o pipeline é relido e o botão passa a mostrar o motivo `agent`. |
| `runner_offline` | Texto "conecte um Runner ao projeto para iniciar o refinamento". |
| `runner_outdated` | Texto "atualize o Local Runner para a versão mais recente para iniciar o refinamento". |
| `idea_already_started`, `idea_not_refining` | A ideia saiu de `awaiting` sem a pessoa (outra pessoa iniciou ou descartou): o diálogo fecha e um aviso diz que ela agora é só para consulta. Vale também se a ideia mudar de estágio com o diálogo aberto, sem uma recusa. |

A edição do texto trata `idea_changed` (mostra o texto atual e mantém o rascunho) e `idea_already_started` (a ideia saiu de `awaiting` durante a edição: o rascunho não salvo fica legível).

## Conversa (`IdeaChatPage`, ideia `refining`, `closed` ou `discarded`)

| Componente | Comportamento |
|---|---|
| `ChatThread` | Lista de `MessageBubble` por `seq`, com rolagem para o fim a cada nova mensagem. |
| `MessageBubble` | `text` do usuário em texto simples e do agente em `Markdown`. `error` em estilo de alerta. `prd_status` como linha de sistema ("Gerando PRD…", "PRD gerado — Revisar", "Falha ao gerar PRD"). `context` (autor `system`) como linha discreta, com o clipe e o corpo `Contexto lido: 2 arquivos e 1 link`, e abaixo os nomes dos arquivos e os links (título ou endereço; só `http`/`https` viram link); nunca mostra o conteúdo dos arquivos. Selo "interrompida" ou "falhou" na mensagem do usuário; na última falha, **Reenviar** (`retryIdeaMessage`) e, no erro do turno com `retry_turn_id`, **Tentar novamente** (`retryIdeaTurn`). Em respostas do agente, a ação **Recomeçar daqui**. |
| `QuestionCard` | Uma seção por pergunta: chip com o `header`, enunciado e opções (radio ou checkbox conforme `multiSelect`), selo "Recomendada" e campo "Outro". **Enviar respostas** só habilita com todas as perguntas respondidas. Em modo leitura (`answered`), mostra as escolhas da mensagem `answers` correspondente. |
| `ThinkingIndicator` | Balão do agente com "Pensando…" animado (respeita `prefers-reduced-motion`), botão **Interromper** e, recolhida, a atividade de `DISCOVER_LOG`. |
| `ChatInput` | `TextArea` + **Enviar** (Enter envia, Shift+Enter quebra linha). Desabilitado com o motivo visível: ideia `awaiting` ("Inicie o refinamento para conversar com o agente"), turno ativo ("Aguardando o agente…"), perguntas pendentes ("Responda às perguntas acima") e agente de Discover ausente. Em ideia fechada ou descartada o input some e entra o banner somente leitura. |
| `RestartDialog` | **Recomeçar daqui** abre o diálogo, que lê `restartPreview` e mostra o impacto exato (mensagens arquivadas, rascunho do PRD descartado, produto reaberto, rodadas e decisões revertidas) antes de **Recomeçar** (`restartIdea`). Os erros do servidor (incluindo `runner_offline` e `runner_outdated`) aparecem no diálogo; nada é arquivado se o recomeço for recusado. Só aparece com a ideia sem turno ativo. |
| `IdeaHeader` / `IdeaSideCard` | O cabeçalho traz o título e o link "Ideias". Em `awaiting` e `refining` o botão **Editar título** (`aria-label` "Editar título da ideia") troca o título por um campo no lugar, com contador "N / 120 caracteres", **Enter** para salvar e **Esc** para cancelar; a colagem de várias linhas vira uma só (`IdeaHeader.tsx`, `useIdeaTitleEdit.ts`; `updateIdeaTitle` com `expected_title`). Título vazio ("O título não pode ficar vazio.") ou acima do limite ("O título pode ter no máximo 120 caracteres: N a mais.") bloqueia o salvar. Se outra pessoa mudou o título, o aviso "Outra pessoa alterou o título enquanto você editava…" mostra o título atual e mantém o rascunho (`idea-title-conflict`); se a ideia foi fechada ou descartada durante a edição, o aviso "A ideia foi fechada ou descartada enquanto você editava o título…" mostra o rascunho não salvo (`idea-title-lost`). Em ideia fechada ou descartada o botão não aparece. O card lateral traz o status, as datas, o contexto e as ações: **Fechar ideia** (só em `refining`, sem turno ativo), **Revisar PRD** (com rascunho), **Descartar** (com `ConfirmDialog`, em `awaiting` e `refining`, e não numa ideia reaberta de um épico) e **Ver épico** (com `epic_id`). |
| `PrdReview` (`IdeaReviewPage`) | Campos título e objetivo, abas "Editar"/"Visualizar" para o PRD, **Voltar ao chat** e **Criar épico**. Pré-preenchido com `idea.draft`. Sem rascunho, redireciona para o chat. |
| `components/ui/markdown.tsx` | `react-markdown` + `remark-gfm`, sem HTML bruto, com tipografia do tema. |

Os erros de ações da conversa usam o texto do código: `turn_in_progress`, `questions_pending`, `runner_offline`, `idea_not_refining`, `idea_not_started` ("Inicie o refinamento para conversar com o agente"), `idea_already_started`, `idea_changed`, `not_retryable`, `turn_not_running` e `answers_invalid`.

## Fluxos visíveis

1. **Turno em andamento.** Enquanto `idea.active_turn` não for nulo, a tela mostra `ThinkingIndicator` e `ChatInput` desabilitado. O estado vem da API, então vale também ao reabrir a tela.
2. **Primeira mensagem.** Ao iniciar, a conversa abre com o texto da ideia, a linha de contexto lido (só com arquivos ou links) e o turno do agente em andamento. Sem clone na máquina de quem iniciou, o turno espera o clone, como qualquer outro.
3. **Fechar ideia.** **Fechar ideia** mostra "Gerando PRD…" + `ThinkingIndicator`. Quando o `prd_status` vira `ready`, um aviso oferece **Revisar PRD**; não há navegação automática se a pessoa estiver em outra tela.
4. **Descarte na espera.** **Descartar** em `awaiting` não chama agente nem Runner: a ideia vira "Descartada", somente leitura, com o texto registrado e o contexto visíveis.
5. **Ideia alterada por outra pessoa.** As mudanças de outra pessoa chegam por `DISCOVER_UPDATED`: o contexto, o texto e o estágio se atualizam sem recarregar a página.
6. **Pipelines.** `PipelineSettings` tem a aba "Discover", com um único seletor de agente. A lista mostra só agentes com `can_write = false` e sem `command`.

## Testes (Vitest)

`IdeaAwaitingPanel.test.tsx`, `IdeaContextSection.test.tsx`, `IdeaContextLinks.test.tsx`, `IdeaFileViewerModal.test.tsx`, `ideaContextFiles.test.ts`, `StartRefinementDialog.test.tsx`, `RestartDialog.test.tsx`, `MessageBubble.test.tsx` (linha `context`), `ChatInput.test.tsx`, `QuestionCard.test.tsx`, `IdeaStatusBadge.test.tsx`, `ThinkingIndicator.test.tsx`, `DiscoverPage.test.tsx`, `IdeaChatPage.test.tsx`, `IdeaReviewPage.test.tsx`, `useWebSocket.test.ts` e `PipelineSettings.test.tsx`.
