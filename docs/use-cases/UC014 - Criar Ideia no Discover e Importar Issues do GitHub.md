# UC014 - Criar Ideia no Discover e Importar Issues do GitHub

## 1. Visão Geral
- **ID:** UC014
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Iniciar uma nova conversa de refinamento de produto no Discover a partir de texto livre ou importando uma issue aberta do repositório GitHub do projeto, já disparando o primeiro turno do agente de Discover no Local Runner.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `create_idea`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** GitHub Search/Labels API (ou Simulador Local), Agente de Discover, Local Runner do solicitante.
- **Pré-condições de Permissão:** Para criar ideia (`POST .../ideas`), o usuário precisa de acesso ao repositório via GitHub App (`require_dispatch_access`) e escopo `write` em PAT/MCP. Para importar issues do GitHub, a instalação do GitHub App precisa da permissão **Repository → Issues: Read**.

## 3. Pré-condições
- Projeto possui agente compatível configurado no pipeline **Discover** (ou nome livre para auto-semeadura do preset `Discover`).
- Usuário possui pelo menos um Local Runner online com o harness exigido pelo agente e (se não houver clone ainda) aceita fluxo de clone.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Registro `DiscoverIdea` criado com `kind = "product"`, `status = "refining"` e título derivado do texto inicial.
  - Primeira mensagem do usuário (`DiscoverMessage`) e primeiro turno (`DiscoverTurn`, `kind = "chat"`) persistidos e despachados via `DISCOVER_DISPATCH` ao runner do solicitante (ou aguardando clone em `waiting_clone`).
  - Evento WS `DISCOVER_UPDATED` broadcastado ao projeto; usuário redirecionado para `/projects/:id/discover/:ideaId`.
- **Em caso de falha:**
  - Pré-condições de agente/runner/acesso validadas antes de gravar a ideia: nenhuma ideia órfã sem primeiro turno é criada.

## 5. Fluxo Principal
1. O usuário acessa a aba **Discover** (`/projects/:id/discover`), que exibe `IdeaComposer` e a lista paginada de ideias de produto (`GET /api/v1/projects/{project_id}/ideas`).
2. O usuário descreve a ideia manualmente no campo de texto (rascunho preservado localmente) ou clica em **Importar ideias** para abrir `ImportIdeasModal`.
3. Se escolher importar de **Issues do GitHub** (`IssuesSourceScreen`), o usuário seleciona o repositório ativo (pré-preenchido quando há um único vínculo; obrigatório quando há mais de um; trocar de repositório limpa labels e filtros imediatamente). Em seguida, o frontend consulta `GET /api/v1/projects/{project_id}/github/labels?repository_id=...` (sonda de permissão `Issues: Read`) e depois `GET /api/v1/projects/{project_id}/github/issues?repository_id=...` com busca por título (até 128 chars, debounce 400ms), filtro de até 10 labels, ordenação (`desc`/`asc`) e paginação infinita (`GitHubIssueRead` inclui `repository`).
4. Ao clicar em **Importar** em uma issue, `formatIssueIdea` preenche o texto no compositor com título na 1ª linha, `owner/repo#N` na 2ª linha, URL na 3ª linha e corpo opcional separado por linha em branco (comentários não são importados).
5. O usuário clica em **Iniciar refinamento**, enviando `POST /api/v1/projects/{project_id}/ideas` com `{text}`.
6. O backend valida acesso ao repositório (`require_dispatch_access`), verifica prontidão do pipeline/agente de Discover e do runner compatível do usuário (`check_discover_ready`), cria a ideia, a 1ª mensagem e o 1º turno, comita e despacha `DISCOVER_DISPATCH` ao runner.
7. A interface navega para `/projects/:id/discover/:ideaId` exibindo `ThinkingIndicator` enquanto o agente processa.

## 6. Fluxos Alternativos
- **FA01 - Runner sem o clone do projeto:**
  1. Se o usuário tem runner online compatível mas sem o clone do repositório, o turno nasce em `waiting_clone` e abre o modal global de confirmação de clone (`UC032`) sem impedir a criação da ideia.
- **FA02 - Paginação de ideias existentes (`list_ideas`):**
  1. `GET /api/v1/projects/{project_id}/ideas` suporta filtro por `status` (`refining`, `closed`, `discarded`), `limit` (1–100) e `offset`, exibindo apenas ideias `kind = "product"` ordenadas por atividade mais recente.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 github_issues_permission_missing` | GitHub App não tem `Issues: Read` aprovado na instalação | Modal explica a permissão pendente na instalação sem travar a criação manual de ideias. |
| `403 repo_access_denied` | Usuário não acessa algum vínculo ativo do projeto no GitHub App | Recusa criação/disparo da ideia nomeando os repositórios negados (`repositories`) e registra auditoria `DISPATCH_ACCESS_DENIED`. |
| `409 repository_unlinked` | `repository_id` aponta para vínculo já desvinculado | Recusa a listagem de issues/labels. |
| `422 repository_required` | Projeto com mais de um vínculo ativo e `repository_id` omitido | Exige informar `repository_id` para listar issues/labels. |
| `409 github_authorization_required` | Token OAuth do usuário inválido/expirado | Exibe componente `GitHubReauthorize`. |
| `409 discover_agent_missing` | Pipeline Discover sem agente compatível | Informa erro e orienta configurar agente Discover em Pipelines. |
| `409 runner_offline` | Usuário não possui runner online (nem em `waiting_clone`) | Bloqueia início do refinamento informando que não há fila offline no Discover. |
| `503 github_unavailable` | Rate limit (`reason: "rate_limited"`, `retry_after`) ou falha na Search API | Exibe mensagem específica e botão **Tentar de novo**. |

## 8. Regras de Negócio
- **RN01:** Não há fila offline para turnos de Discover: se nenhum runner do solicitante estiver online, o envio é recusado imediatamente (`409 runner_offline`).
- **RN02:** Conversas técnicas (`kind = "technical"`) não aparecem na listagem de ideias do Discover (`GET .../ideas`).
- **RN03:** Na busca de issues do GitHub, o backend fixa o escopo `repo:<owner>/<repo> is:issue is:open` e sanitiza aspas/barras dos termos enviados pelo cliente (limite da Search API: 1000 resultados).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/ideas`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`, MCP `list_ideas`, `create_idea`, WS `DISCOVER_DISPATCH`, `DISCOVER_UPDATED`.
- **Modelos / Tabelas Principais:** `discover_ideas`, `discover_messages`, `discover_turns`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/IdeaComposer.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `specs/019-product-discover-flow/adr-0012-discover-sessions.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`.
