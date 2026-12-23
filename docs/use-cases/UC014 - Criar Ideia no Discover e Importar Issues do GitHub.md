# UC014 - Criar Ideia no Discover e Importar Issues do GitHub

## 1. Visão Geral
- **ID:** UC014
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Registrar uma nova ideia de produto no Discover a partir de texto livre ou importando uma issue aberta do repositório GitHub do projeto. A ideia fica em Aguardando refinamento: o agente de Discover não é acionado e o Local Runner não é necessário.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `create_idea`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** GitHub Search/Labels API (ou Simulador Local), Agente de Discover, Local Runner do solicitante.
- **Pré-condições de Permissão:** Para criar ideia (`POST .../ideas`), o usuário precisa de acesso ao repositório via GitHub App (`require_dispatch_access`) e escopo `write` em PAT/MCP. Para importar issues do GitHub, a instalação do GitHub App precisa da permissão **Repository → Issues: Read**.

## 3. Pré-condições
- Nenhuma de agente ou Runner: o registro não exige agente de Discover configurado, Local Runner online nem clone. Sem agente, a tela do Discover mostra um aviso apenas informativo.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro `DiscoverIdea` criado com `kind = "product"`, `status = "awaiting"`, `initial_text`, `created_by_id` e título derivado do texto; `started_at` e `started_by_id` nulos e `context_revision = 0`.
  - Nenhuma mensagem (`DiscoverMessage`) nem turno (`DiscoverTurn`) criados e nenhum `DISCOVER_DISPATCH` enviado.
  - Evento WS `DISCOVER_UPDATED` broadcastado ao projeto; usuário redirecionado para `/projects/:id/discover/:ideaId`.
- **Em caso de falha:**
  - Texto vazio ou acima de 20 mil caracteres (`422`) ou acesso negado ao repositório (`403 repo_access_denied`): nenhuma ideia é gravada.

## 5. Fluxo Principal
1. O usuário acessa a aba **Discover** (`/projects/:id/discover`), que exibe `IdeaComposer` e a lista paginada de ideias de produto (`GET /api/v1/projects/{project_id}/ideas`).
2. O usuário descreve a ideia manualmente no campo de texto (rascunho preservado localmente) ou clica em **Importar ideias** para abrir `ImportIdeasModal`.
3. Se escolher importar de **Issues do GitHub** (`IssuesSourceScreen`), o usuário seleciona o repositório ativo (pré-preenchido quando há um único vínculo; obrigatório quando há mais de um; trocar de repositório limpa labels e filtros imediatamente). Em seguida, o frontend consulta `GET /api/v1/projects/{project_id}/github/labels?repository_id=...` (sonda de permissão `Issues: Read`) e depois `GET /api/v1/projects/{project_id}/github/issues?repository_id=...` com busca por título (até 128 chars, debounce 400ms), filtro de até 10 labels, ordenação (`desc`/`asc`) e paginação infinita (`GitHubIssueRead` inclui `repository`).
4. Ao clicar em **Importar** em uma issue, `formatIssueIdea` preenche o texto no compositor com título na 1ª linha, `owner/repo#N` na 2ª linha, URL na 3ª linha e corpo opcional separado por linha em branco (comentários não são importados).
5. O usuário clica em **Registrar ideia** (desabilitado enquanto a requisição está pendente, para não duplicar), enviando `POST /api/v1/projects/{project_id}/ideas` com `{text}`.
6. O backend valida acesso ao repositório (`require_dispatch_access`), cria a ideia em `awaiting`, comita e emite `DISCOVER_UPDATED`, sem `check_discover_ready`, mensagem ou turno.
7. A interface navega para `/projects/:id/discover/:ideaId`, que mostra o texto registrado em destaque, o selo **Aguardando refinamento**, a orientação do próximo passo e o chat bloqueado ("Inicie o refinamento para conversar com o agente"); **Fechar ideia** fica indisponível, com a explicação, e **Editar** e **Descartar** ficam visíveis. Esta versão não traz a ação que inicia o refinamento.
8. Para corrigir o texto, qualquer usuário autenticado clica em **Editar** (`IdeaAwaitingPanel`), altera o texto (contador de 20 mil caracteres) e clica em **Salvar**, enviando `PATCH /api/v1/ideas/{idea_id}` com `{text, expected_revision}`; o backend atualiza `initial_text` e o título, incrementa `context_revision`, atualiza `updated_at` e emite `DISCOVER_UPDATED`, e os outros navegadores com a ideia aberta veem o texto novo sem recarregar. **Cancelar** descarta o rascunho e preserva o texto anterior.

## 6. Fluxos Alternativos
- **FA01 - Sem agente de Discover:**
  1. O registro continua possível: `AgentMissingNotice` aparece só como informação, apontando **Propriedades → Pipelines → Discover**.
- **FA02 - Paginação de ideias existentes (`list_ideas`):**
  1. `GET /api/v1/projects/{project_id}/ideas` suporta filtro por `status` (`awaiting`, `refining`, `closed`, `discarded`), `limit` (1–100) e `offset`, exibindo apenas ideias `kind = "product"` ordenadas por atividade mais recente.
- **FA03 - Texto alterado por outra pessoa durante a edição:**
  1. O `PATCH` responde `409 idea_changed` (log `discover.idea_changed`). A interface relê a ideia: se o texto continua o mesmo (só a revisão mudou), adota a revisão nova e reenvia uma vez sem aviso; se o texto mudou, mantém o rascunho e mostra o texto atual, e o usuário decide salvar de novo sobre a revisão que viu.
- **FA04 - Refinamento iniciado durante a edição:**
  1. O `PATCH` responde `409 idea_already_started` (ou o `DISCOVER_UPDATED` traz a ideia fora de `awaiting`). A interface avisa, guarda o rascunho não salvo para leitura e passa ao modo consulta, sem a ação **Editar**: o texto é a primeira mensagem da conversa.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 github_issues_permission_missing` | GitHub App não tem `Issues: Read` aprovado na instalação | Modal explica a permissão pendente na instalação sem travar a criação manual de ideias. |
| `403 repo_access_denied` | Usuário não acessa algum vínculo ativo do projeto no GitHub App | Recusa criação/disparo da ideia nomeando os repositórios negados (`repositories`) e registra auditoria `DISPATCH_ACCESS_DENIED`. |
| `409 repository_unlinked` | `repository_id` aponta para vínculo já desvinculado | Recusa a listagem de issues/labels. |
| `422 repository_required` | Projeto com mais de um vínculo ativo e `repository_id` omitido | Exige informar `repository_id` para listar issues/labels. |
| `409 github_authorization_required` | Token OAuth do usuário inválido/expirado | Exibe componente `GitHubReauthorize`. |
| `409 idea_changed` | `expected_revision` diferente da `context_revision` atual da ideia | Nada é gravado; a interface relê a ideia e resolve como em FA03. |
| `409 idea_already_started` | Edição do texto de uma ideia que já está em `refining` | Nada é gravado; modo consulta com o rascunho guardado (FA04). |
| `409 idea_not_refining` | Edição do texto de uma ideia fechada ou descartada | Nada é gravado; modo consulta (FA04). |
| `422` | Texto vazio ou acima de 20 mil caracteres | Nada é registrado; a interface bloqueia o botão e informa o limite. |
| `503 github_unavailable` | Rate limit (`reason: "rate_limited"`, `retry_after`) ou falha na Search API | Exibe mensagem específica e botão **Tentar de novo**. |

## 8. Regras de Negócio
- **RN01:** Registrar não aciona o agente: `POST .../ideas` não exige agente, runner nem clone. Ações de conversa sobre a ideia aguardando respondem `409 idea_not_started`.
- **RN02:** Conversas técnicas (`kind = "technical"`) não aparecem na listagem de ideias do Discover (`GET .../ideas`).
- **RN03:** Na busca de issues do GitHub, o backend fixa o escopo `repo:<owner>/<repo> is:issue is:open` e sanitiza aspas/barras dos termos enviados pelo cliente (limite da Search API: 1000 resultados).
- **RN04:** Qualquer usuário autenticado edita o texto de uma ideia `awaiting` (o `PATCH` não exige acesso ao repositório, como o descarte), só enquanto ela está em `awaiting`, e toda edição incrementa `context_revision`; texto igual ao atual não altera nada.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`, MCP `list_ideas`, `create_idea`, WS `DISCOVER_UPDATED`.
- **Modelos / Tabelas Principais:** `discover_ideas` (`started_at`, `started_by_id`, `context_revision`, migração `0056`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `backend/tests/test_discover_api.py`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/IdeaComposer.tsx`, `frontend/src/components/discover/IdeaAwaitingPanel.tsx`, `frontend/src/components/discover/useIdeaTextEdit.ts`, `frontend/src/components/discover/IdeaSideCard.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `specs/019-product-discover-flow/adr-0012-discover-sessions.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`.
