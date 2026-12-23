# UC014 - Criar Ideia no Discover e Importar Issues do GitHub

## 1. Visão Geral
- **ID:** UC014
- **Domínio:** Discover (Ideação e PRD)
- **Objetivo:** Registrar uma nova ideia de produto no Discover a partir de texto livre ou importando uma issue aberta do repositório GitHub do projeto. A ideia fica em Aguardando refinamento: o agente de Discover não é acionado e o Local Runner não é necessário.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/discover`, `IdeaComposer`, `ImportIdeasModal`, `IssuesSourceScreen`), API REST (`GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `POST /api/v1/ideas/{idea_id}/files`, `GET`/`DELETE /api/v1/ideas/{idea_id}/files/{file_id}`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`), MCP (`list_ideas`, `create_idea`).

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
9. Abaixo dos detalhes, a seção **Contexto** (`IdeaContextSection`) lista os arquivos anexados (nome, tamanho, caracteres e autor) e, com a ideia aguardando, mostra o uso dos limites (arquivos e caracteres), o aviso de que os arquivos são enviados ao agente, ficam visíveis a todas as pessoas do projeto e não devem conter senhas, e o botão **Anexar arquivos**. O usuário escolhe um ou mais `.md`/`.markdown`; o navegador lê cada um como UTF-8 estrito, aplica as mesmas regras do backend e envia os aceitos num único `POST /api/v1/ideas/{idea_id}/files` com `{files: [{name, content}]}`. Os arquivos válidos entram e compõem o contexto; os recusados (pelo navegador ou pelo servidor) aparecem num aviso, cada um com o motivo, e a ideia permanece como estava quando nenhum entra. Os outros navegadores veem o contexto sem recarregar. Fora de `awaiting` a seção é só de consulta, sem botão, aviso nem indicador; uma ideia anterior ao contexto mostra "Esta ideia não tem contexto anexado". Abaixo de 900px a seção vira um bloco recolhível, aberto enquanto a ideia aguarda e fechado depois, operável por teclado. Ao lado do nome de cada arquivo há um menu com **Visualizar** e **Excluir**. **Visualizar**, em qualquer estágio da ideia, abre um modal somente leitura (`IdeaFileViewerModal`) com o Markdown formatado, lido de `GET /api/v1/ideas/{idea_id}/files/{file_id}` ao abrir: nenhum HTML ou script do arquivo é executado, imagens não são carregadas (viram link textual) e os links abrem em nova aba com `noopener noreferrer nofollow`. `Esc` fecha o modal e devolve o foco ao botão do menu. **Excluir**, com a ideia aguardando, pede uma confirmação curta e, ao confirmar (`DELETE /api/v1/ideas/{idea_id}/files/{file_id}`), remove o arquivo e libera o espaço nos limites; depois do início o item aparece indisponível, com a explicação. Esta versão não traz links nem a ação que inicia o refinamento.

## 6. Fluxos Alternativos
- **FA01 - Sem agente de Discover:**
  1. O registro continua possível: `AgentMissingNotice` aparece só como informação, apontando **Propriedades → Pipelines → Discover**.
- **FA02 - Paginação de ideias existentes (`list_ideas`):**
  1. `GET /api/v1/projects/{project_id}/ideas` suporta filtro por `status` (`awaiting`, `refining`, `closed`, `discarded`), `limit` (1–100) e `offset`, exibindo apenas ideias `kind = "product"` ordenadas por atividade mais recente.
- **FA03 - Texto alterado por outra pessoa durante a edição:**
  1. O `PATCH` responde `409 idea_changed` (log `discover.idea_changed`). A interface relê a ideia: se o texto continua o mesmo (só a revisão mudou), adota a revisão nova e reenvia uma vez sem aviso; se o texto mudou, mantém o rascunho e mostra o texto atual, e o usuário decide salvar de novo sobre a revisão que viu.
- **FA04 - Refinamento iniciado durante a edição:**
  1. O `PATCH` responde `409 idea_already_started` (ou o `DISCOVER_UPDATED` traz a ideia fora de `awaiting`). A interface avisa, guarda o rascunho não salvo para leitura e passa ao modo consulta, sem a ação **Editar**: o texto é a primeira mensagem da conversa.
- **FA05 - Lote com arquivos recusados:**
  1. Um `.md` válido junto com um `.pdf`: o `.pdf` é recusado como `file_format` (sem ser lido, no navegador) e o `.md` entra. Arquivo vazio, ilegível como texto, de nome repetido (sem diferenciar maiúsculas) ou que passa dos limites de 5 arquivos e 200 mil caracteres é recusado com o motivo (e, nos limites, quanto ainda cabe); um arquivo com mais de 800.003 bytes (200 mil caracteres de até 4 bytes, mais o BOM) não caberia em contexto nenhum e é recusado como `idea_context_limit` pelo tamanho, sem ser lido. as recusas do servidor voltam em `rejected` e são unidas às do navegador.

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
| `409 idea_already_started` (`POST .../files`) | Anexo a uma ideia em `refining` ou `closed` | Nada é gravado; a interface avisa, relê a ideia e a seção passa a consulta. |
| `409 idea_not_refining` (`POST .../files`) | Anexo a uma ideia descartada | Nada é gravado; a interface avisa e relê a ideia. |
| `file_format`, `file_empty`, `file_unreadable`, `file_duplicate`, `idea_context_limit` (em `rejected`, `200`) | Arquivo do lote recusado | O arquivo não entra, a ideia segue como estava para ele e a mensagem do motivo é exibida; os demais do lote entram. |
| `404` (`DELETE .../files/{file_id}`) | Arquivo já excluído por outra pessoa | Nada muda; a interface fecha a confirmação, avisa e relê a ideia. |
| `409 idea_already_started` / `idea_not_refining` (`DELETE .../files/{file_id}`) | Exclusão em ideia iniciada, fechada ou descartada | Nada é excluído; a interface avisa e relê a ideia (o item **Excluir** já aparece indisponível quando ela foi vista iniciada). |
| `404` (`GET .../files/{file_id}`) | Arquivo excluído enquanto o modal estava aberto | O modal avisa que o arquivo não existe mais e a ideia é relida. |
| `422` (`POST .../files`) | Lista vazia, mais de 20 itens, nome acima de 1000 ou conteúdo acima de 1 milhão de caracteres | Nada é gravado; a resposta não repete o conteúdo enviado. |
| `422` | Texto vazio ou acima de 20 mil caracteres | Nada é registrado; a interface bloqueia o botão e informa o limite. |
| `503 github_unavailable` | Rate limit (`reason: "rate_limited"`, `retry_after`) ou falha na Search API | Exibe mensagem específica e botão **Tentar de novo**. |

## 8. Regras de Negócio
- **RN01:** Registrar não aciona o agente: `POST .../ideas` não exige agente, runner nem clone. Ações de conversa sobre a ideia aguardando respondem `409 idea_not_started`.
- **RN02:** Conversas técnicas (`kind = "technical"`) não aparecem na listagem de ideias do Discover (`GET .../ideas`).
- **RN03:** Na busca de issues do GitHub, o backend fixa o escopo `repo:<owner>/<repo> is:issue is:open` e sanitiza aspas/barras dos termos enviados pelo cliente (limite da Search API: 1000 resultados).
- **RN04:** Qualquer usuário autenticado edita o texto de uma ideia `awaiting` (o `PATCH` não exige acesso ao repositório, como o descarte), só enquanto ela está em `awaiting`, e toda edição incrementa `context_revision`; texto igual ao atual não altera nada.

- **RN05:** O contexto aceita até 5 arquivos Markdown e 200 mil caracteres no total (code points, BOM removido), com nomes únicos sem diferenciar maiúsculas; cada arquivo é validado sozinho e o backend é a autoridade das regras (o navegador as espelha, travadas por `contracts/idea-context-file-cases.json`). Anexar incrementa `context_revision` uma vez por requisição, só quando algum arquivo entra, e só é possível em `awaiting`. `GET /ideas/{id}` traz os metadados dos arquivos, nunca o conteúdo; ele só sai de `GET /ideas/{id}/files/{file_id}`, em qualquer estágio. Excluir um arquivo só é possível em `awaiting`, incrementa `context_revision` e o 404 distingue o arquivo já excluído.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET/POST /api/v1/projects/{project_id}/ideas`, `PATCH /api/v1/ideas/{idea_id}`, `POST /api/v1/ideas/{idea_id}/files`, `GET`/`DELETE /api/v1/ideas/{idea_id}/files/{file_id}`, `GET /api/v1/projects/{project_id}/github/issues`, `GET /api/v1/projects/{project_id}/github/labels`, MCP `list_ideas`, `create_idea`, WS `DISCOVER_UPDATED`.
- **Modelos / Tabelas Principais:** `discover_ideas` (`started_at`, `started_by_id`, `context_revision`, migração `0056`), `discover_idea_files` (`idea_id`, `name`, `name_key`, `content`, `char_count`, `byte_size`, `created_by_id`, `created_at`, migração `0057`).
- **Arquivos de Referência no Código:** `backend/app/api/v1/discover.py`, `backend/app/api/v1/projects.py`, `backend/app/services/discover.py`, `backend/app/services/discover_context.py`, `backend/app/services/github_issues.py`, `backend/alembic/versions/0057_discover_idea_files.py`, `backend/tests/test_discover_api.py`, `backend/tests/test_discover_context.py`, `backend/tests/test_discover_context_api.py`, `backend/tests/test_discover_context_file_api.py`, `contracts/idea-context-file-cases.json`, `frontend/src/pages/DiscoverPage.tsx`, `frontend/src/components/discover/IdeaComposer.tsx`, `frontend/src/components/discover/IdeaAwaitingPanel.tsx`, `frontend/src/components/discover/useIdeaTextEdit.ts`, `frontend/src/components/discover/IdeaSideCard.tsx`, `frontend/src/components/discover/IdeaContextSection.tsx`, `frontend/src/components/discover/useIdeaFileUpload.ts`, `frontend/src/components/discover/useIdeaFileDelete.ts`, `frontend/src/components/discover/IdeaFileActions.tsx`, `frontend/src/components/discover/IdeaFileViewerModal.tsx`, `frontend/src/components/ui/markdown.tsx`, `frontend/src/components/discover/ideaContextFiles.ts`, `frontend/src/components/discover/ImportIdeasModal.tsx`, `frontend/src/components/discover/IssuesSourceScreen.tsx`.
- **Specs e ADRs Relacionados:** `specs/019-product-discover-flow/spec.md`, `specs/019-product-discover-flow/adr-0012-discover-sessions.md`, `docs/adr/f64b910f-D1-rotas-de-issues-e-labels-com-escopo-de-p.md`, `docs/adr/f64b910f-D2-busca-pela-search-api-com-query-montada.md`, `docs/adr/f64b910f-D6-modal-com-registro-de-fontes-de-ideias.md`, `docs/adr/f64b910f-D10-implantacao-da-permissao-issues-read.md`.
