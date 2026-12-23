# US016 - Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub

## 1. Identificação e Enquadramento
- **ID:** US016
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `create_idea`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_UPDATED`)
- **Casos de Uso Relacionados:** [UC014](../use-cases/UC014%20-%20Criar%20Ideia%20no%20Discover%20e%20Importar%20Issues%20do%20GitHub.md)

## 2. História de Usuário
> **Como** membro planejando novas entregas no projeto,
> **Quero** registrar uma ideia no Discover descrevendo-a livremente ou importando uma issue aberta do GitHub com busca e filtro por labels,
> **Para que** demandas reais do repositório fiquem guardadas sem transcrição manual e sem acionar o agente de Discover antes da hora.

## 3. Contexto e Motivação
- Ideias de produto frequentemente nascem no backlog de issues do GitHub (`docs/adr/f64b910f-*`) ou como notas curtas no compositor do Discover (`specs/019-product-discover-flow`).
- Registrar e iniciar o refinamento são passos separados: o registro só exige acesso ao repositório, sem agente, Runner ou clone. O início do refinamento não existe nesta versão.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Registro manual sem acionar o agente
- **Dado** um usuário na página **Discover** do projeto com acesso ao repositório, com ou sem Runner online e com ou sem agente de Discover,
- **Quando** digita a ideia em `IdeaComposer` e aciona **Registrar ideia** (cliques repetidos geram uma única ideia),
- **Então** o sistema valida `require_dispatch_access`, grava `DiscoverIdea` (`kind = "product"`, `status = "awaiting"`) sem mensagem nem turno, não despacha `DISCOVER_DISPATCH` e redireciona para `/projects/:id/discover/:ideaId`.

### CA02 - Importação de issues abertas do GitHub com seletor de repositório, busca e labels
- **Dado** instalação do GitHub App com permissão `Issues: Read`,
- **Quando** o usuário abre **Importar ideias**, escolhe **Issues do GitHub** (`IssuesSourceScreen`), seleciona o repositório (pré-preenchido com 1 vínculo ativo; obrigatório com >1; trocar de repositório limpa labels e filtros), busca por título (até 128 chars, debounce 400ms), filtra por até 10 labels ou pagina resultados e seleciona **Importar** em uma issue,
- **Então** `formatIssueIdea` preenche `IdeaComposer` com título, `owner/repo#N`, link e corpo opcional da issue (sem importar comentários) para revisão; importar só preenche o campo e não registra a ideia.

## 5. Regras e Restrições de Negócio
- **RN01:** `POST .../ideas` não depende de Runner nem de agente; mensagens em ideia `awaiting` respondem `409 idea_not_started`.
- **RN02:** A busca de issues restringe sempre ao escopo `repo:<owner>/<repo> is:issue is:open` (máximo de 1000 resultados da Search API) e sanitiza aspas/barras.
- **RN03:** `GET .../ideas` lista somente ideias de produto (`kind = "product"`), nunca expondo conversas técnicas internas de épicos (`kind = "technical"`).

## 6. Cenários de Borda e Segurança
- **CB01 - Permissão `Issues: Read` ausente no GitHub App (`403 github_issues_permission_missing`):** O modal informa de forma clara a permissão pendente na instalação sem travar a criação manual de ideias.
- **CB02 - Rate limit da Search API (`503 github_unavailable`):** Informa indisponibilidade e oferece **Tentar de novo**.
- **CB03 - Agente de Discover ausente:** O registro continua possível; a interface mostra um aviso informativo que orienta configurar em **Propriedades → Pipelines**.
- **CB05 - Texto vazio ou acima de 20 mil caracteres (`422`):** Nada é registrado e a interface bloqueia o botão com mensagem clara.
- **CB04 - Repositório obrigatório ou desvinculado em issues/labels:** Omitir `repository_id` em projeto multi-repositório responde `422 repository_required`; informar vínculo desvinculado responde `409 repository_unlinked`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Registro manual/MCP sem agente nem Runner (`backend/tests/test_discover_api.py`, `frontend/src/pages/DiscoverPage.test.tsx`), modal de importação com sonda de labels e busca sanitizada.
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`.
