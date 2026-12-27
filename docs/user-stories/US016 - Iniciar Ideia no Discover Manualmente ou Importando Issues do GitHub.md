# US016 - Iniciar Ideia no Discover Manualmente ou Importando Issues do GitHub

## 1. Identificação e Enquadramento
- **ID:** US016
- **Épico / Domínio:** Discover de Ideias e PRD
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `PUT /api/v1/ideas/{idea_id}/title`, `POST /api/v1/ideas/{idea_id}/files`, `GET`/`DELETE /api/v1/ideas/{idea_id}/files/{file_id}`, `POST /api/v1/ideas/{idea_id}/links`, `DELETE /api/v1/ideas/{idea_id}/links/{link_id}`, `POST /api/v1/ideas/{idea_id}/start`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `get_idea`, `create_idea`, `update_idea_text`, `update_idea_title`, `add_idea_files`, `get_idea_file`, `delete_idea_file`, `add_idea_link`, `delete_idea_link`, `start_idea_refinement`), WebSocket (`DISCOVER_DISPATCH`, `DISCOVER_UPDATED`); interface web em `IdeaAwaitingPanel`, `IdeaContextSection`, `IdeaContextLinks` e `StartRefinementDialog`; lista de ideias em `IdeaList` e `IdeaFilters` (busca, situações, total e **Carregar mais** no link `?status=…&q=…`) e link de voltar em `IdeaHeader`; `GET /api/v1/projects/{project_id}/ideas` aceita `status` repetido e `q` e devolve `total` e `project_total`; MCP `list_ideas` com os mesmos parâmetros e campos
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
- **Então** o texto (sem alterar o título), os arquivos e os links ficam guardados na ideia, cada mudança incrementa `context_revision` e os outros navegadores a veem sem recarregar; arquivos recusados voltam com o motivo (`file_format`, `file_empty`, `file_unreadable`, `file_duplicate` ou `idea_context_limit`) sem impedir os demais do lote, e nada disso aciona o agente.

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

### CA07 - Filtrar e buscar ideias com total
- **Dado** um projeto com ideias em situações diferentes,
- **Quando** o usuário marca uma ou mais situações (Aguardando refinamento, Em refinamento, Fechada, Descartada) e digita parte do título em **Buscar** (acentos, maiúsculas e espaços nas pontas não importam; a busca só é aplicada depois de 400 ms sem digitar),
- **Então** a lista mostra só as ideias de produto que atendem aos filtros, da atividade mais recente para a mais antiga, o total ("N ideias") conta todas as que atendem, não só as carregadas, e **Carregar mais** traz o próximo bloco de 50 sem repetir ideias; a API recebe `status` repetido e `q`, e devolve `total` e `project_total`.

### CA08 - Filtros no link
- **Dado** uma visão filtrada da lista,
- **Quando** o usuário copia ou recarrega o link, ou abre o link de outra pessoa,
- **Então** as situações (`status=awaiting,refining`) e a busca (`q`) estão no link, gravados sem encher o histórico, e a mesma visão é reproduzida; valores desconhecidos de `status` são ignorados.

### CA09 - Estados vazios e de falha da lista
- **Dado** a lista de ideias do Discover,
- **Quando** o projeto não tem ideias, o filtro não encontra nenhuma ou a consulta falha,
- **Então** projeto sem ideias (`project_total = 0`) mostra a orientação de como registrar; filtro sem resultado mostra "Nenhuma ideia encontrada" com **Limpar filtros**; falha na primeira carga mostra o aviso com **Tentar novamente** e a barra de filtros; falha no bloco seguinte mantém a lista, o total e **Carregar mais**.

### CA10 - Voltar à visão de origem
- **Dado** uma ideia aberta a partir de uma lista filtrada,
- **Quando** o usuário aciona **Ideias** no cabeçalho (ou **Voltar às ideias**, numa ideia não encontrada),
- **Então** volta à lista com as mesmas situações e busca; sem origem filtrada (link direto) a lista volta completa.

### CA11 - Listagem com filtros pelo MCP
- **Dado** um assistente externo conectado,
- **Quando** chama `list_ideas` com `status` (uma situação ou uma lista), `q`, `limit` e `offset`,
- **Então** recebe as ideias que atendem aos filtros com `total`, `project_total` e `next_offset`; `status` fora das quatro situações é recusado.

### CA12 - Ajustar o título da ideia
- **Dado** uma ideia em **Aguardando refinamento** ou **Em refinamento**,
- **Quando** qualquer usuário autenticado clica em **Editar título** no cabeçalho (`IdeaHeader`) e salva, ou o assistente chama `update_idea_title` com o `title` lido em `get_idea` como `expected_title`,
- **Então** só o título (e `updated_at`) muda, sem alterar o texto, a `context_revision`, a conversa nem os turnos e sem acionar o agente (`PUT /api/v1/ideas/{idea_id}/title`); editar o texto depois não troca o título. Título vazio, acima de 120 caracteres ou com caractere de controle é recusado inteiro (`422 idea_title_invalid`), título alterado por outra pessoa devolve `409 idea_title_changed` com `current_title`, e ideia fechada ou descartada (`409 idea_not_refining`) não tem o título ajustado e não mostra o botão (`backend/tests/test_discover_api.py`, `test_rename_*`).

## 5. Regras e Restrições de Negócio
- **RN01:** `POST .../ideas` não depende de Runner nem de agente; mensagens em ideia `awaiting` respondem `409 idea_not_started`.
- **RN04:** O início é o único gatilho do agente numa ideia `awaiting`, é atômico sob o lock da ideia e confere a `context_revision` do resumo confirmado (`409 idea_changed` se divergir); depois dele o texto e o contexto não mudam. O contexto vai ao agente no `idea_context` do `DISCOVER_DISPATCH` em todo turno (protocolo 18).
- **RN05:** A linha de contexto lido é uma mensagem de sistema (`kind = "context"`) com só metadados; fica fora do transcript do agente e permanece depois de recomeço, reabertura e nova tentativa (`docs/adr/a3d8de89-D9`).
- **RN02:** A busca de issues restringe sempre ao escopo `repo:<owner>/<repo> is:issue is:open` (máximo de 1000 resultados da Search API) e sanitiza aspas/barras.
- **RN03:** `GET .../ideas` lista somente ideias de produto (`kind = "product"`), nunca expondo conversas técnicas internas de épicos (`kind = "technical"`).
- **RN06:** `total` conta as ideias de produto que atendem a `status` e `q`; `project_total` conta as do projeto sem filtros e distingue projeto vazio de filtro sem resultado; nenhum conta conversas técnicas. `q` ignora acentos, maiúsculas e espaços das pontas, trata `%`, `_` e aspas como texto, e um termo acima de 120 caracteres devolve a lista vazia sem erro. O link da web usa `status=a,b` (vírgula), enquanto a API recebe `status` repetido; a volta da ideia usa `discoverSearch` no estado do histórico (`backend/tests/test_discover_api.py`, `frontend/src/hooks/useIdeaFilters.ts`, `frontend/src/routes/paths.ts`).

## 6. Cenários de Borda e Segurança
- **CB01 - Permissão `Issues: Read` ausente no GitHub App (`403 github_issues_permission_missing`):** O modal informa de forma clara a permissão pendente na instalação sem travar a criação manual de ideias.
- **CB02 - Rate limit da Search API (`503 github_unavailable`):** Informa indisponibilidade e oferece **Tentar de novo**.
- **CB03 - Agente de Discover ausente:** O registro continua possível; a interface mostra um aviso informativo que orienta configurar em **Propriedades → Pipelines**.
- **CB05 - Texto vazio ou acima de 20 mil caracteres (`422`):** Nada é registrado e a interface bloqueia o botão com mensagem clara.
- **CB04 - Repositório obrigatório ou desvinculado em issues/labels:** Omitir `repository_id` em projeto multi-repositório responde `422 repository_required`; informar vínculo desvinculado responde `409 repository_unlinked`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Registro manual/MCP sem agente nem Runner (`backend/tests/test_discover_api.py`, `frontend/src/pages/DiscoverPage.test.tsx`), modal de importação com sonda de labels e busca sanitizada; preparo do contexto (`backend/tests/test_discover_context_api.py`, `backend/tests/test_discover_context_file_api.py`, `backend/tests/test_discover_context_links_api.py`, `frontend/src/components/discover/IdeaContextSection.test.tsx`); início com confirmação, recusas e linha de contexto (`backend/tests/test_discover_orchestration.py`, `frontend/src/components/discover/StartRefinementDialog.test.tsx`, `frontend/src/pages/IdeaChatPage.test.tsx`); fluxo MCP (`mcp-server/tests/integration/test_flows.py`); filtros, busca e totais da API (`backend/tests/test_discover_api.py`, testes `test_list_ideas_*`), da ferramenta `list_ideas` (`mcp-server/tests/contract/test_tools.py`) e da lista (`frontend/src/pages/DiscoverPage.test.tsx`, `frontend/src/hooks/useIdeaFilters.test.tsx`, `frontend/src/pages/infiniteNextPageError.test.tsx`, `frontend/src/pages/IdeaBackLink.test.tsx`).
- **Referências no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/github_issues.py`, `frontend/src/components/discover/useIdeaTitleEdit.ts`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`, `frontend/src/components/discover/IdeaAwaitingPanel.tsx`, `frontend/src/components/discover/IdeaContextSection.tsx`, `frontend/src/components/discover/StartRefinementDialog.tsx`, `mcp-server/agentic_mcp/tools/discover.py`, `frontend/src/components/discover/IdeaList.tsx`, `frontend/src/components/discover/IdeaFilters.tsx`, `frontend/src/components/discover/IdeaHeader.tsx`, `frontend/src/hooks/useIdeaFilters.ts`, `frontend/src/routes/paths.ts`.
- **Specs e ADRs Associados:** `specs/019-product-discover-flow/spec.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`, `docs/adr/a3d8de89-D1-estagio-awaiting-e-registro-sem-disparo.md`, `docs/adr/a3d8de89-D7-inicio-do-refinamento-como-operacao-atom.md`, `docs/adr/a3d8de89-D9-mensagem-discreta-de-contexto-lido-como.md`, `docs/adr/a3d8de89-D11-mcp-com-o-mesmo-fluxo-e-confirmacao-expl.md`.
