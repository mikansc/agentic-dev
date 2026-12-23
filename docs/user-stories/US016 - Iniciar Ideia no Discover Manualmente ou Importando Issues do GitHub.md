# US016 - Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub

## 1. Identificação e Enquadramento
- **ID:** US016
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `POST /api/v1/ideas/{idea_id}/files`, `GET`/`DELETE /api/v1/ideas/{idea_id}/files/{file_id}`, `POST /api/v1/ideas/{idea_id}/links`, `DELETE /api/v1/ideas/{idea_id}/links/{link_id}`, `POST /api/v1/ideas/{idea_id}/start`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `get_idea`, `create_idea`, `update_idea_text`, `add_idea_files`, `get_idea_file`, `delete_idea_file`, `add_idea_link`, `delete_idea_link`, `start_idea_refinement`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_UPDATED`); interface web em `IdeaAwaitingPanel`, `IdeaContextSection`, `IdeaContextLinks` e `StartRefinementDialog`
- **Casos de Uso Relacionados:** [UC014](../use-cases/UC014%20-%20Criar%20Ideia%20no%20Discover%20e%20Importar%20Issues%20do%20GitHub.md)

## 2. História de Usuário
> **Como** membro planejando novas entregas no projeto,
> **Quero** registrar uma ideia no Discover descrevendo-a livremente ou importando uma issue aberta do GitHub com busca e filtro por labels, preparar o contexto dela (texto, arquivos Markdown e links) e só então iniciar o refinamento, confirmando o que o agente vai receber,
> **Para que** demandas reais do repositório fiquem guardadas sem transcrição manual e o agente de Discover só comece com o material certo e depois que alguém decidiu iniciar.

## 3. Contexto e Motivação
- Ideias de produto frequentemente nascem no backlog de issues do GitHub (`docs/adr/f64b910f-*`) ou como notas curtas no compositor do Discover (`specs/019-product-discover-flow`).
- Registrar e iniciar o refinamento são passos separados: o registro só exige acesso ao repositório, sem agente, Runner ou clone. O início é a única ação que aciona o agente e exige agente de Discover, Runner online (com protocolo 18 quando há contexto) e confirmação do resumo; antes dele a ideia fica em **Aguardando refinamento** e pode ser editada, receber arquivos e links ou ser descartada (`docs/adr/a3d8de89-D1`, `D7`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Registro manual sem acionar o agente
- **Dado** um usuário na página **Discover** do projeto com acesso ao repositório, com ou sem Runner online e com ou sem agente de Discover,
- **Quando** digita a ideia em `IdeaComposer` e aciona **Registrar ideia** (cliques repetidos geram uma única ideia),
- **Então** o sistema valida `require_dispatch_access`, grava `DiscoverIdea` (`kind = "product"`, `status = "awaiting"`) sem mensagem nem turno, não despacha `DISCOVER_DISPATCH` e redireciona para `/projects/:id/discover/:ideaId`.

### CA02 - Importação de issues abertas do GitHub com seletor de repositório, busca e labels
- **Dado** instalação do GitHub App com permissão `Issues: Read`,
- **Quando** o usuário abre **Importar ideias**, escolhe **Issues do GitHub** (`IssuesSourceScreen`), seleciona o repositório (pré-preenchido com 1 vínculo ativo; obrigatório com >1; trocar de repositório limpa labels e filtros), busca por título (até 128 chars, debounce 400ms), filtra por até 10 labels ou pagina resultados e seleciona **Importar** em uma issue,
- **Então** `formatIssueIdea` preenche `IdeaComposer` com título, `owner/repo#N`, link e corpo opcional da issue (sem importar comentários) para revisão; importar só preenche o campo e não registra a ideia.

### CA03 - Preparar o contexto antes de iniciar
- **Dado** uma ideia em **Aguardando refinamento**,
- **Quando** qualquer usuário autenticado edita o texto (**Editar**/**Salvar**), anexa arquivos `.md`/`.markdown` (até 5, 200 mil caracteres no total) ou adiciona links `http`/`https` (até 10) em **Contexto**,
- **Então** o texto, os arquivos e os links ficam guardados na ideia, cada mudança incrementa `context_revision` e os outros navegadores a veem sem recarregar; arquivos recusados voltam com o motivo (`file_format`, `file_empty`, `file_unreadable`, `file_duplicate` ou `idea_context_limit`) sem impedir os demais do lote, e nada disso aciona o agente.

### CA04 - Iniciar o refinamento com confirmação
- **Dado** uma ideia `awaiting`, um agente de Discover configurado e um Runner online (protocolo 18 quando a ideia tem arquivos ou links),
- **Quando** o usuário aciona **Iniciar refinamento** e confirma o resumo em `StartRefinementDialog` (texto, arquivos com nome e tamanho, links, e o aviso de que depois nada disso pode ser alterado),
- **Então** `POST /api/v1/ideas/{idea_id}/start` envia a `context_revision` do resumo; a ideia passa a **Em refinamento**, o texto vira a primeira mensagem, uma ideia com contexto ganha a linha discreta "Contexto lido: 2 arquivos e 1 link" (sem o conteúdo dos arquivos), o primeiro turno do agente começa no Runner de quem iniciou e o texto, os arquivos e os links ficam congelados (`409 idea_already_started` em qualquer escrita).

### CA05 - Recusa do início sem perder o que foi preparado
- **Dado** uma ideia `awaiting` com a confirmação aberta,
- **Quando** o início é recusado por falta de agente (`discover_agent_missing`), Runner offline (`runner_offline`) ou desatualizado (`runner_outdated`), por acesso ao repositório (`403 repo_access_denied`), por alteração da ideia (`idea_changed`) ou porque outra pessoa iniciou ou descartou antes (`idea_already_started`, `idea_not_refining`),
- **Então** nada é gravado e a ideia segue **Aguardando refinamento** (ou só para consulta, nos dois últimos casos); o aviso aparece no diálogo, e com `idea_changed` o diálogo mostra o resumo novo para confirmar de novo.

### CA06 - Mesmo fluxo pelo MCP, com confirmação explícita
- **Dado** um assistente externo conectado com token `write`,
- **Quando** registra com `create_idea`, prepara o contexto com as tools de ideia e chama `start_idea_refinement` com `expected_revision` e `confirm=true` depois do ok do usuário sobre o resumo de `get_idea`,
- **Então** a ideia começa como na web; sem `confirm=true` a chamada é recusada (`validacao`) e nenhum agente é acionado, e `create_idea` sozinho nunca inicia a conversa.

## 5. Regras e Restrições de Negócio
- **RN01:** `POST .../ideas` não depende de Runner nem de agente; mensagens em ideia `awaiting` respondem `409 idea_not_started`.
- **RN04:** O início é o único gatilho do agente numa ideia `awaiting`, é atômico sob o lock da ideia e confere a `context_revision` do resumo confirmado (`409 idea_changed` se divergir); depois dele o texto e o contexto não mudam. O contexto vai ao agente no `idea_context` do `DISCOVER_DISPATCH` em todo turno (protocolo 18).
- **RN05:** A linha de contexto lido é uma mensagem de sistema (`kind = "context"`) com só metadados; fica fora do transcript do agente e permanece depois de recomeço, reabertura e nova tentativa (`docs/adr/a3d8de89-D9`).
- **RN02:** A busca de issues restringe sempre ao escopo `repo:<owner>/<repo> is:issue is:open` (máximo de 1000 resultados da Search API) e sanitiza aspas/barras.
- **RN03:** `GET .../ideas` lista somente ideias de produto (`kind = "product"`), nunca expondo conversas técnicas internas de épicos (`kind = "technical"`).

## 6. Cenários de Borda e Segurança
- **CB01 - Permissão `Issues: Read` ausente no GitHub App (`403 github_issues_permission_missing`):** O modal informa de forma clara a permissão pendente na instalação sem travar a criação manual de ideias.
- **CB02 - Rate limit da Search API (`503 github_unavailable`):** Informa indisponibilidade e oferece **Tentar de novo**.
- **CB03 - Agente de Discover ausente:** O registro continua possível; a interface mostra um aviso informativo que orienta configurar em **Propriedades → Pipelines**.
- **CB05 - Texto vazio ou acima de 20 mil caracteres (`422`):** Nada é registrado e a interface bloqueia o botão com mensagem clara.
- **CB04 - Repositório obrigatório ou desvinculado em issues/labels:** Omitir `repository_id` em projeto multi-repositório responde `422 repository_required`; informar vínculo desvinculado responde `409 repository_unlinked`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Registro manual/MCP sem agente nem Runner (`backend/tests/test_discover_api.py`, `frontend/src/pages/DiscoverPage.test.tsx`), modal de importação com sonda de labels e busca sanitizada; preparo do contexto (`backend/tests/test_discover_context_api.py`, `backend/tests/test_discover_context_file_api.py`, `backend/tests/test_discover_context_links_api.py`, `frontend/src/components/discover/IdeaContextSection.test.tsx`); início com confirmação, recusas e linha de contexto (`backend/tests/test_discover_orchestration.py`, `frontend/src/components/discover/StartRefinementDialog.test.tsx`, `frontend/src/pages/IdeaChatPage.test.tsx`); fluxo MCP (`mcp-server/tests/integration/test_flows.py`).
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`, `frontend/src/components/discover/IdeaAwaitingPanel.tsx`, `frontend/src/components/discover/IdeaContextSection.tsx`, `frontend/src/components/discover/StartRefinementDialog.tsx`, `mcp-server/agentic_mcp/tools/discover.py`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`, `docs/adr/a3d8de89-D1-estagio-awaiting-e-registro-sem-disparo.md`, `docs/adr/a3d8de89-D7-inicio-do-refinamento-como-operacao-atom.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`, `docs/adr/a3d8de89-D11-mcp-com-o-mesmo-fluxo-e-confirmacao-expl.md`.
