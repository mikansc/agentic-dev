# US016 - Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub

## 1. Identificação e Enquadramento
- **ID:** US016
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `create_idea`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_UPDATED`)
- **Casos de Uso Relacionados:** [UC014](../use-cases/UC014%20-%20Criar%20Ideia%20no%20Discover%20e%20Importar%20Issues%20do%20GitHub.md)

## 2. História de Usuário
> **Como** membro planejando novas entregas no projeto,
> **Quero** iniciar uma conversa de Discover descrevendo uma ideia livremente ou importando uma issue aberta do GitHub com busca e filtro por labels,
> **Para que** demandas reais do repositório virem rapidamente especificações refinadas sem transcrição manual e com disparo imediato do agente de Discover.

## 3. Contexto e Motivação
- Ideias de produto frequentemente nascem no backlog de issues do GitHub (`docs/adr/f64b910f-*`) ou como notas curtas no compositor do Discover (`specs/019-product-discover-flow`).
- Validar prontidão do agente, acesso ao repositório e Runner online antes de gravar a ideia evita deixar conversas órfãs sem primeiro turno.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Início manual com rascunho preservado
- **Dado** um usuário na página **Discover** do projeto com acesso ao repositório e Runner online compatível,
- **Quando** digita a ideia em `IdeaComposer` e aciona **Iniciar refinamento**,
- **Então** o sistema valida `require_dispatch_access` e `check_discover_ready`, grava `DiscoverIdea` (`kind = "product"`, `status = "refining"`), a 1ª mensagem e o 1º turno `chat`, despacha `DISCOVER_DISPATCH` e redireciona para `/projects/:id/discover/:ideaId`.

### CA02 - Importação de issues abertas do GitHub com seletor de repositório, busca e labels
- **Dado** instalação do GitHub App com permissão `Issues: Read`,
- **Quando** o usuário abre **Importar ideias**, escolhe **Issues do GitHub** (`IssuesSourceScreen`), seleciona o repositório (pré-preenchido com 1 vínculo ativo; obrigatório com >1; trocar de repositório limpa labels e filtros), busca por título (até 128 chars, debounce 400ms), filtra por até 10 labels ou pagina resultados e seleciona **Importar** em uma issue,
- **Então** `formatIssueIdea` preenche `IdeaComposer` com título, `owner/repo#N`, link e corpo opcional da issue (sem importar comentários) para revisão e início do refinamento.

### CA03 - Runner online sem clone local (espera explícita por clone)
- **Dado** usuário com Runner compatível online, porém sem clone local do projeto,
- **Quando** inicia a ideia,
- **Então** o primeiro turno nasce em `waiting_clone` e aciona o fluxo global de confirmação de clone (`US034`) sem perder a ideia recém-criada.

## 5. Regras e Restrições de Negócio
- **RN01:** Não há fila offline no Discover; se o solicitante não tiver nenhum Runner online, `POST .../ideas` recusa com `409 runner_offline`.
- **RN02:** A busca de issues restringe sempre ao escopo `repo:<owner>/<repo> is:issue is:open` (máximo de 1000 resultados da Search API) e sanitiza aspas/barras.
- **RN03:** `GET .../ideas` lista somente ideias de produto (`kind = "product"`), nunca expondo conversas técnicas internas de épicos (`kind = "technical"`).

## 6. Cenários de Borda e Segurança
- **CB01 - Permissão `Issues: Read` ausente no GitHub App (`403 github_issues_permission_missing`):** O modal informa de forma clara a permissão pendente na instalação sem travar a criação manual de ideias.
- **CB02 - Rate limit da Search API (`503 github_unavailable`):** Informa indisponibilidade e oferece **Tentar de novo**.
- **CB03 - Agente de Discover ausente (`409 discover_agent_missing`):** Impede gravação órfã e orienta configurar em **Propriedades → Pipelines**.
- **CB04 - Repositório obrigatório ou desvinculado em issues/labels:** Omitir `repository_id` em projeto multi-repositório responde `422 repository_required`; informar vínculo desvinculado responde `409 repository_unlinked`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Criação manual/MCP, modal de importação com sonda de labels e busca sanitizada, validação prévia de prontidão e fluxo `waiting_clone`.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`.
