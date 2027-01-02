# Agentic Dev

Gerenciador de processos de desenvolvimento agêntico: projetos vinculados ao GitHub, **épicos** que levam uma
ideia do PRD à main (Discover → épico técnico com decisões aprovadas uma a uma → feature branch com ADRs e PR →
cards no Kanban), pipelines configuráveis de agentes e um Kanban reativo cujas colunas disparam agentes num
**Local Runner** conectado por WebSocket reverso.

## Metadados do repositório

| Métrica | Valor (até 01/01/2027) |
| --- | --- |
| Criado em | 23/10/2026 |
| Linhas (arquivos rastreados no Git) | 363.454 |
| Commits | 2.893 |
| Pull Requests | 556 |
| Issues fechadas | 103 |

| Diretório   | Stack                                                        |
| ----------- | ------------------------------------------------------------ |
| `backend/`  | FastAPI, SQLAlchemy 2.0 async, Alembic, PostgreSQL 16        |
| `runner/`   | CLI Python (Typer + websockets + rich)                       |
| `frontend/` | React 19 + TypeScript + Styled Components + `@dnd-kit`       |
| `mcp-server/` | Servidor MCP (SDK `mcp` + `httpx`): local por stdio e servido pelo backend em `/mcp`, ver [Servidor MCP](#servidor-mcp) |

Especificações: [`specs/001-core-platform/`](specs/001-core-platform/),
[`specs/002-agent-catalog/`](specs/002-agent-catalog/) (catálogo de agentes e execuções sem escrita),
[`specs/003-write-agent-permissions/`](specs/003-write-agent-permissions/),
[`specs/004-archive-delete-deliveries/`](specs/004-archive-delete-deliveries/) (arquivo e exclusão),
[`specs/010-agentic-dev-mcp-server/`](specs/010-agentic-dev-mcp-server/) (servidor MCP e tokens de acesso) e
[`specs/029-epics-replace-deliveries/`](specs/029-epics-replace-deliveries/) (épicos no lugar das entregas e
das fases).

## Rodando localmente

Antes, crie o GitHub App de desenvolvimento (callback `http://localhost:5173/api/v1/auth/github/callback`) e
preencha `backend/.env` a partir de `backend/.env.example`: o login é sempre pelo GitHub, também em dev
(ver [Login com GitHub e usuários](#login-com-github-e-usuários)).

```bash
docker compose up -d                                   # PostgreSQL 16
cd backend && uv sync && uv run alembic upgrade head
uv run uvicorn app.main:app --reload                   # http://localhost:8000
```

```bash
cd frontend && npm install && npm run dev              # http://localhost:5173 (abra este endereço)
```

O `alembic upgrade head` aplica também as migrações dos épicos (`0016_epics` converte as entregas existentes em
épicos e remove as fases; `0017_epic_jobs`). Rode-o sempre que atualizar o backend.

Gere um token pessoal de escopo **runner** na tela de tokens (um por máquina), configure o runner uma vez e
inicie-o em segundo plano (macOS e Linux):

```bash
cd runner && uv sync
uv run agentic-runner setup    # URL do servidor, token (oculto), pasta raiz e nome da máquina
uv run agentic-runner start    # "Runner iniciado (PID N). Logs em ~/.agentic-runner/runner.log"
uv run agentic-runner status   # rodando/parado, conexão, último heartbeat, pasta raiz e jobs ativos
uv run agentic-runner stop     # com jobs em andamento, pergunta: esperar terminarem ou cancelar agora
```

O `setup` valida o token no backend (`GET /api/v1/runner/whoami`) antes de gravar
`~/.agentic-runner/config.toml` (permissão 600) e explica a recusa (token inválido, revogado, expirado, sem o
escopo runner ou backend inacessível), sem gravar nada. Rodá-lo de novo mostra os valores atuais, com o token só
pelo prefixo (Enter o mantém), e oferece iniciar ou reiniciar o runner. O token nunca vai para a linha de comando,
o ambiente, o log ou a saída dos comandos. `start` não abre uma segunda instância (informa o PID da que roda), e
`status` sai com código 3 quando o runner está parado, mostrando as últimas linhas de erro do log. `stop` não
deixa agentes órfãos: com jobs em andamento, lista os jobs e pergunta se espera terminarem (`--wait`) ou cancela
agora (`--cancel`, o padrão sem terminal interativo); enquanto espera, o backend não envia jobs novos à máquina,
e os cards novos vão para outra máquina sua ou ficam em `queued`. Todos os
comandos aceitam `--home` (ou `AGENTIC_RUNNER_HOME`) para usar outra pasta no lugar de `~/.agentic-runner`.
As opções `--token`, `--server-url` e `--root` do `start` antigo foram removidas. Detalhes em
[`runner/README.md`](runner/README.md).

A pasta raiz é a dos clones: cada projeto é atendido a partir de `<raiz>/<repo>` (o nome do repositório,
como o `git clone` cria), cujo `origin` precisa ser o primeiro vínculo ativo do projeto (HTTPS ou SSH). Sem o clone, ou com
um `origin` de outro repositório, o job falha antes de qualquer agente com o comando `git clone` a rodar.

O runner precisa do [`gh`](https://cli.github.com/) autenticado (`gh auth login`) com permissão de **push e
merge** no repositório: ele cria a feature branch do épico, abre e mergeia os PRs. Backend e runner sobem
juntos: o runner fala o protocolo 25 (uma conexão por máquina, com os repositórios da raiz, os jobs ativos
na reconexão, o modelo de fallback em cards do Kanban, geração de cards, Discover e refinamento técnico, o contexto da ideia no Discover, as referências do handoff, a seleção de ações dos passos de card e o comentário único de ADRs no PR de feature no modo desligado) e runners abaixo do protocolo 19 são recusados; jobs de card só vão para runners no protocolo 20 ou superior, o protocolo 21 é necessário para publicar ou republicar comentários de ADRs quando `write_adrs` está desligado, e o fallback em Discover/refinamento técnico requer o protocolo 22 ou superior, e o Codex como ferramenta de agente exige o protocolo 24.

### Seed para testes locais

`backend/app/seed.py` popula um banco **local** com dados de exemplo em todas as 36 tabelas da aplicação:
usuários, projetos, quadros, agentes, épicos, Discover, cards, handoffs, execuções, consumo do Claude,
runners e clones. A partir de `backend/`, com as migrações aplicadas e o `.env` preenchido:

```bash
uv run python -m app.seed            # popula o banco
uv run python -m app.seed --reset    # apaga as tabelas da aplicação e popula de novo
uv run python -m app.seed --force    # permite um banco que não é local (use com cuidado)
uv run python -m app.seed --print-secrets  # imprime as credenciais mesmo com --force (em banco não local, use também --force)
```

O seed recusa um banco que não seja SQLite, `localhost`, `127.0.0.1`, `::1` ou um Unix socket, a menos que
`--force` seja passado: o `--reset` apaga todas as tabelas da aplicação. Sem `--reset`, o seed não altera
nada se já tiver sido aplicado (o marcador é a conta `ana.souza@example.com`) e recusa um banco com dados de
aplicação. Ao final ele imprime o **cookie de sessão** do administrador raiz (para usar em
`http://localhost:5173`) e os tokens: um token pessoal de escrita, um de leitura e dois de escopo **runner**
(um por máquina de exemplo). Por segurança, essas credenciais só aparecem automaticamente quando o
banco é local e `--force` não foi usado; nos demais casos, use `--print-secrets` explicitamente
(em banco não local, junto com `--force`; evite em CI). Se o seed já foi aplicado, `--print-secrets`
sozinho não exibe nada: é preciso `--reset --print-secrets` (`--reset` apaga os dados e gera novos
tokens). Todos os PATs criados pelo seed expiram em 30 dias.

Os dados de exemplo incluem dois projetos com quadros e agentes, quatro épicos em estágios diferentes
(um em execução, um preparando, um concluído e um arquivado), seis ideias no Discover (uma aguardando refinamento), nove cards com
status variados, três handoffs, execuções com logs, registros de consumo e dois runners. O teste em
`backend/tests/test_seed.py` garante que o seed cobre todas as tabelas e é idempotente.

## Projetos e vínculos de repositório

Um projeto pode ter **um ou mais repositórios GitHub vinculados** (tabela `project_repositories`). Ao criar um
projeto em **Novo projeto**, o `RepoPicker` permite selecionar vários repositórios; cada um vira um chip e
ganha campos próprios de rótulo (opcional; em branco, usa `owner/repo`) e branch base (`main` por padrão). O
frontend envia `POST /api/v1/projects` com `repositories: [{ repo_url, alias, default_branch, ... }]` (mínimo
de um item, sem slugs ou rótulos repetidos). O backend valida o formato de cada URL, confere acesso via GitHub
App por repositório e grava a URL canônica `html_url`. Repositório repetido responde `409 duplicate_repository`;
rótulo repetido no mesmo projeto (sem diferenciar maiúsculas) responde `409 duplicate_alias`; sem nenhum
repositório, o schema recusa com `422 validation_error` e o serviço guarda `repository_required`. A criação
continua atômica: projeto, vínculos, quadro Kanban padrão e agentes/pipelines nascem juntos.

Em **Propriedades → Geral**, a seção **Repositórios** lista os vínculos ativos e permite **Adicionar
repositório**, **Editar** e **Desvincular**:

- A URL do repositório é imutável depois de criada; em cada vínculo editam-se apenas rótulo, branch base,
  comando de setup da cópia de trabalho e diretório de ADRs (`PATCH /api/v1/projects/{id}/repositories/{repository_id}`).
- **Desvincular** (`DELETE /api/v1/projects/{id}/repositories/{repository_id}`) é lógico: o vínculo fica
  somente leitura (`unlinked_at`, `unlinked_by_id`), preserva rótulo, configuração e histórico, e deixa de
  aparecer em `GET /projects/{id}/repositories` e em `ProjectRead.repositories`. O último vínculo ativo não
  pode ser removido (`409 last_repository`). Se houver cards não arquivados ou épicos que não estejam concluídos
  nem arquivados no projeto, a remoção é bloqueada com `409 repository_unlink_blocked` e a resposta traz
  `blockers.cards` (com `card_id` e `key`) e `blockers.epics` (com `epic_id` e `title`); a interface lista esses
  bloqueios no diálogo de confirmação. Enquanto os cards e épicos não guardam repositório próprio, o bloqueio é
  conservador e considera o projeto inteiro.
- Incluir de novo o mesmo repositório (`POST /api/v1/projects/{id}/repositories`) reativa o vínculo
  desvinculado existente, com o mesmo id, posição e histórico, aplicando a configuração editável enviada e
  revalidando o rótulo; se o slug nunca existiu, cria um vínculo novo. Editar ou desvincular um vínculo já
  desvinculado responde `409 repository_unlinked`.
- Toda mudança de vínculo publica `PROJECT_UPDATED` (`{ type: "PROJECT_UPDATED", project_id }`) aos sockets do
  projeto; a tela recarrega projeto, lista de projetos e acesso aos repositórios.
- `GET /api/v1/projects/{id}/repository-access` verifica todos os vínculos ativos em paralelo (com cache de 5 minutos por usuário e repositório) e devolve `access` agregado (`denied` > `unknown` > `granted`) e `repositories` com o acesso de cada vínculo; o `ProjectLayout` exibe aviso nomeando os repositórios negados, e o despacho manual de agentes é recusado se algum vínculo ativo estiver sem acesso (`403 repo_access_denied` com a lista em `repositories`, auditoria `DISPATCH_ACCESS_DENIED` e log estruturado `dispatch_access_denied`).
- A importação de issues e labels (`GET /api/v1/projects/{id}/github/issues` e `/labels`) aceita `repository_id` (obrigatório com mais de um vínculo ativo, implícito com um só), inclui `repository` em `GitHubIssueRead`, exige seleção no modal multi-repositório e grava `owner/repo#N` e a URL no texto da ideia.

Os leitores legados que ainda não operam por repositório (quadros, cards, épicos, clones, consumo e
provisionamento) resolvem os dados do projeto pelo **primeiro vínculo ativo**; um projeto com um único vínculo
mantém exatamente o comportamento anterior. A execução de jobs, clones e épicos por repositório (por exemplo, uma
worktree por vínculo) ainda não existe. Já a instanciação de templates suporta tanto projeto novo
(`POST /api/v1/projects/from-template`) quanto vínculo direto em projeto existente
(`POST /api/v1/projects/{project_id}/repositories/from-template`), com escolha de destino em `/templates`,
compensação atômica pré-commit e broadcast `PROJECT_UPDATED`.

Pelo MCP, `create_project` recebe `repositories` e `write_adrs` (padrão `true`), `update_project` altera nome,
descrição e `write_adrs`, `create_project_from_template` aceita `write_adrs` apenas para projeto novo e os vínculos
são geridos por `list_project_repositories`, `add_project_repository`, `update_project_repository` e
`unlink_project_repository`.

**Atualizando para vínculos de repositório:** a migração `0048` cria `project_repositories` e converte cada
projeto existente em um vínculo ativo com o **mesmo UUID do projeto**, copiando `repo_url`, `default_branch`,
`worktree_setup_command` e `adr_dir`; as quatro colunas saem de `projects`. O `downgrade` recria as colunas e
restaura apenas o primeiro vínculo de cada projeto. `ProjectRead` não expõe mais os campos antigos de
repositório: passam a vir em `repositories`, o que exige atualizar clientes REST.

## Épicos: da ideia à main

Todo o trabalho de uma ideia vive num **épico** (aba **Épicos**, `/projects/<id>/epics`), com três abas:
**Produto** (o PRD), **Técnico** (o épico técnico) e **Tarefas** (o progresso dos cards). O ciclo:

1. **PRD**: confirmar uma ideia no Discover cria o épico com o PRD aprovado por quem confirmou (ou crie um
   épico direto, com o PRD aprovado por você). O PRD numera os requisitos (`RF-NN`, `RNF-NN`) e as histórias
   (`US-NN`) e só pode ser editado enquanto o épico está em **Planejamento**.
2. **Épico técnico**: **Iniciar refinamento técnico** abre uma conversa no mesmo formato do Discover com o agente
   do pipeline **Técnico** (sem um, o projeto recebe o preset "Arquiteto técnico"). **Fechar refinamento** gera o
   resumo arquitetural e as decisões `D1`, `D2`… Cada decisão cita os requisitos que atende ou é
   **Transversal**, e traz trade-offs, impactos, ADR opcional e o histórico de versões.
3. **Aprovação decisão por decisão**: cada decisão tem o seletor **Aprovado | Revisar** (com comentário
   opcional). "Enviar N para revisão" abre uma rodada só com essas decisões; ao fechá-la, as revisadas ganham
   nova versão e as que o agente mudou fora do escopo aparecem com o selo "alterada nesta rodada" e o diff.
   Enviar para revisão num épico já aprovado invalida a aprovação, sem mexer nos cards.
4. **Aprovar épico**: com todas em Aprovado, escolha o quadro dos cards (o diálogo mostra a prévia do destino das ADRs
   conforme `write_adrs` e `adr_count`). Na primeira aprovação o valor de `projects.write_adrs` é congelado em
   `epics.write_adrs` e não muda em reaprovações nem após revisões. O runner cria a feature branch
   `epic/<id8>-<slug>` a partir da branch base do primeiro vínculo ativo. Quando `write_adrs` está ligado (padrão),
   grava uma ADR por decisão que tenha ADR em `<adr_dir>/<id8>-<D>-<slug>.md` (configurado por vínculo em
   **Propriedades → Geral → Repositórios** ou `adr_dir` em `add_project_repository`/`update_project_repository`; padrão
   `docs/adr`), faz push e abre o **PR de feature em rascunho**. Quando `write_adrs` está desligado, nenhum arquivo de
   ADR é gravado no commit (mas `adr_dir` segue obrigatório e preservado) e o runner publica/atualiza um **único
   comentário Markdown** no PR de feature via `gh` (protocolo 21); se o comentário falhar (inclusive em runner v19/v20),
   a preparação não bloqueia, o épico segue para `executing` e a aba **Tarefas** exibe aviso com **Publicar de novo**
   (`POST /api/v1/projects/{id}/epics/{epic_id}/repositories/{repository_id}/adr-comment/publish`, job `comment_adrs`,
   exclusivo da web/REST). Em seguida o
   agente do pipeline **Geração de cards** (preset "Gerador de cards") cria os cards no Backlog do quadro
   escolhido, cada um com os requisitos e decisões que implementa. Uma reaprovação só atualiza as ADRs; os cards
   das decisões alteradas saem em **Gerar cards para as mudanças**. Se algo falhar, a aba Tarefas mostra o
   motivo e **Tentar de novo** repete o passo.
5. **Execução**: os cards do épico partem da feature branch e os PRs deles apontam para ela. Ao chegar na
   coluna final com o **merge automático** ligado, o PR do card é mergeado na feature branch (mesmo sem agentes na
   coluna); com ele desligado, nenhum merge é pedido e quem mescla é um agente ou você. Um conflito devolve o
   card à última coluna com agentes, com o aviso "resolver conflito com a feature branch" gravado no card
   (`platform_notices`) e enviado como instrução de plataforma, independente do manifesto, aos passos com escrita da
   coluna (ou ao primeiro passo, se nenhum escreve); o aviso é limpo quando o merge acontece.
6. **Conclusão**: quando o último card ativo é concluído (ou excluído), o PR de feature recebe o relatório do
   épico e sai de rascunho; o épico fica **Aguardando merge**. O backend consulta o PR a cada 30 s (e quando um
   runner conecta): mergeado na main, o épico fica **Concluído**; fechado sem merge, continua aguardando.

As entregas antigas viram épicos na migração: com cards ativos ficam **Em execução**, com todos arquivados
**Concluído**, sem cards **Planejamento**; o texto das fases antigas aparece na aba Técnico. O Kanban filtra
por épico (`?epic=<id>`, com um chip para remover o filtro). Pelo MCP, veja as operações de épicos em
[Servidor MCP](#servidor-mcp). Decisão registrada em
[`specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md`](specs/029-epics-replace-deliveries/adr-0019-epics-replace-deliveries.md).

## Discover: da ideia ao épico

A aba **Discover** do projeto transforma uma ideia num épico por meio de uma conversa de refinamento
(grilling) com um agente rodando no runner local.

- Descreva a ideia e clique em **Registrar ideia**. Ela é criada em **Aguardando refinamento**, sem Runner,
  sem agente e sem clone, e a tela da ideia mostra o texto registrado com o chat bloqueado ("Inicie o
  refinamento para conversar com o agente", `409 idea_not_started`). **Iniciar refinamento** é o único gatilho do
  agente: abre uma confirmação que resume o texto, os arquivos (nome e tamanho) e os links que o agente vai receber e
  avisa que depois disso nada disso poderá ser alterado; ao confirmar (`POST /ideas/{id}/start` com
  `expected_revision`, `202`) a ideia vai a **Em refinamento**, o texto vira a primeira mensagem, uma ideia com
  arquivos ou links ganha logo depois uma linha discreta "Contexto lido: 2 arquivos e 1 link" (nomes dos arquivos e links em
  nova aba, sem o conteúdo; fora do transcript do agente e mantida em recomeço, reabertura e nova tentativa) e o agente
  começa no Runner de quem iniciou, com "Pensando…" enquanto trabalha e **Interromper** para cancelar o turno. Sem agente de
  Discover o botão fica indisponível, com a orientação; sem Runner online (`409 runner_offline`), com Runner antigo
  (`409 runner_outdated`) ou sem acesso aos repositórios (`403 repo_access_denied`) o aviso aparece na confirmação e a
  ideia segue aguardando, intacta; sem clone o turno espera o clone. Se o texto ou o contexto mudaram com a confirmação
  aberta (`409 idea_changed`) o resumo é atualizado, e quem perdeu um início concorrente (`409 idea_already_started`)
  vê o aviso e a ideia em modo consulta. Uma ideia aguardando mostra o texto em destaque com a orientação do
  próximo passo, deixa **Fechar ideia** indisponível (com a explicação) e pode ser **Descartada** com confirmação
  própria. **Editar** troca só o texto, na própria tela, com contador de 20 mil caracteres, salvar e
  cancelar (o título não acompanha mais o texto: ele é ajustado no topo da tela, em **Editar título**, em Aguardando
  refinamento e em Em refinamento, e fica fixo em ideia fechada ou descartada); a edição manda a revisão lida (`PATCH /ideas/{id}`, `expected_revision`) e, se outra pessoa alterou a
  ideia antes (`409 idea_changed`), a tela mantém o rascunho e mostra o texto atual. Depois que o refinamento
  começa o texto é fixo (`409 idea_already_started`) e passa a ser a primeira mensagem da conversa. Qualquer
  participante do projeto pode editar, e os outros navegadores veem a mudança sem recarregar.
  A seção **Contexto** da barra lateral lista os arquivos anexados e, enquanto a ideia aguarda, deixa **Anexar
  arquivos Markdown** (`.md`/`.markdown`, até 5 arquivos e 200 mil caracteres no total, com aviso de que o conteúdo vai
  ao agente, fica visível ao projeto e não deve ter senhas): cada arquivo é validado sozinho (`POST /ideas/{id}/files`),
  os válidos entram e os recusados voltam com o motivo (`file_format`, `file_empty`, `file_unreadable`,
  `file_duplicate`, `idea_context_limit`). Depois que o refinamento começa a seção é só de consulta
  (`409 idea_already_started`), e em telas estreitas ela é recolhível. A parte **Links** guarda até 10 endereços de
  referência (`http`/`https`, inclusive de sistemas internos), cada um com título e descrição opcionais: **Adicionar
  link** envia `POST /ideas/{id}/links` e **Remover**, depois de uma confirmação, `DELETE /ideas/{id}/links/{link_id}`,
  só enquanto a ideia aguarda (`409 idea_already_started` depois). Endereço vazio, de outro protocolo, sem servidor, com
  usuário ou senha embutidos ou grande demais é recusado como `422 link_invalid`, o repetido (sem diferenciar maiúsculas no esquema e no servidor)
  como `422 link_duplicate` e o 11º como `409 idea_context_limit`, sempre com o motivo; cada link abre numa nova aba e o
  produto nunca acessa a página. Não há rota para editar um link: remova e adicione de novo. Ao iniciar, o agente
  recebe o texto, o conteúdo dos arquivos e os links no campo `idea_context` do `DISCOVER_DISPATCH` (protocolo 18) em
  todo turno da ideia, também em mensagens, respostas, nova tentativa, recomeço e fechamento; uma ideia com contexto só
  roda em Runner v18 (`409 runner_outdated`: "Atualize o Local Runner para usar o contexto da ideia"). Uma ideia sem
  contexto não exige o v18, mas num projeto com mais de um repositório o Runner ainda precisa do protocolo 16, como em
  qualquer turno do Discover.
- A lista de ideias do Discover tem uma barra de filtros: **Buscar** por título (sem diferenciar acentos nem
  maiúsculas, aplicada após 400 ms sem digitar) e uma caixa por situação (Aguardando refinamento, Em refinamento,
  Fechada, Descartada; várias podem ficar marcadas). Os filtros ficam no link (`?status=awaiting,refining&q=login`),
  então a mesma visão pode ser recarregada ou compartilhada. A lista mostra o total de ideias que atendem aos filtros
  ("N ideias") e traz mais 50 por vez em **Carregar mais**. Projeto sem ideias mostra a orientação de registro; um
  filtro sem resultado mostra "Nenhuma ideia encontrada" com **Limpar filtros**; se a consulta falha, o aviso oferece
  **Tentar novamente** sem perder o que já carregou. Ao abrir uma ideia da lista filtrada, o link **Ideias** do
  cabeçalho volta à mesma visão. `GET /projects/{id}/ideas` aceita `status` repetido (`?status=awaiting&status=refining`)
  e `q`, e responde com `items`, `next_offset`, `total` (ideias que atendem aos filtros) e `project_total` (ideias do
  projeto sem filtros); um `status` desconhecido é `422`. Pelo MCP, `list_ideas` aceita os mesmos `status` (uma
  situação ou uma lista), `q`, `limit` e `offset` e devolve `total`, `project_total` e `next_offset`: use
  `next_offset` como `offset` do próximo bloco.
- Quando precisa de uma decisão sua, o agente envia **perguntas estruturadas**: 2 a 4 opções, a recomendada
  marcada, seleção única ou múltipla e um campo "Outro". Enquanto houver perguntas pendentes, o campo de
  texto livre fica bloqueado.
- A conversa fica salva e pode ser retomada pela lista de ideias, mesmo de outra máquina: o runner retoma a
  sessão do agente (`--resume`) e, se ela não existir mais localmente, reenvia o histórico salvo e o contexto da ideia.
  Se um turno falha, **Tentar novamente** (`POST /ideas/{id}/turns/{turn_id}/retry`) o roda de novo, e **Recomeçar
  daqui** em uma resposta do agente mostra o impacto (`GET .../restart-preview`) e, ao confirmar (`POST
  .../restart`), arquiva a resposta e o que veio depois e pede outra ao agente; ambos passam pela mesma prontidão do
  início (agente, Runner online e protocolo) e a linha de contexto lido é mantida.
- **Fechar ideia** pede ao agente um PRD (Problema, Objetivos, Usuários, Escopo, Requisitos numerados,
  Critérios de aceite, Decisões e Questões em aberto). Você revisa e edita título, objetivo e PRD, ou volta ao
  chat. Ao confirmar, nasce um épico com o PRD aprovado por você, e a ideia fica **Fechada**, com o chat
  somente leitura e links nos dois sentidos. Ideias também podem ser **Descartadas**, inclusive em **Aguardando
  refinamento**, sem acionar agente nem Runner.
- O agente é o vinculado em **Pipelines → Discover**. Cada projeto recebe um agente "Discover" padrão, que
  pode ser editado. Ele precisa ser somente leitura e não pode ter comando próprio.
- O agente lê o código num workspace dedicado, somente leitura (`<data-dir>/workspaces/<projeto>/discover/`, com o
  data dir padrão na pasta do runner, `~/.agentic-runner`): uma pasta comum com uma git worktree por repositório
  ativo do projeto, em checkout destacado do branch base e atualizada antes de cada turno. Assim, os turnos não
  esperam nem interferem nos cards em execução. A conversa técnica dos épicos usa o mesmo mecanismo.
- Sem runner online, os envios ficam bloqueados (não há fila). Pelo MCP, registre com `create_idea`
  (a ideia fica aguardando, sem acionar o agente), prepare o contexto, apresente o resumo de `get_idea` e inicie
  com `start_idea_refinement` e `confirm=true` após o ok do usuário. Esse é um passo extra para assistentes e
  automações: quem esperava que `create_idea` já iniciasse a conversa precisa acrescentá-lo. Depois use `send_idea_message`,
  `answer_idea_questions`, `close_idea` e `confirm_idea`, consultando `get_idea` até `active_turn` ficar nulo.
  Veja a [nota de release](docs/releases/contexto-da-ideia-no-discover.md).

## Quadros Kanban

Um projeto pode ter vários quadros Kanban, cada um com suas colunas e os agentes de cada coluna — por exemplo,
um quadro de movimentação manual e outro para um fluxo executado por speckit. Eles ficam em
**Propriedades → Quadros Kanban**:

- **Novo quadro**: nome (único no projeto), prefixo e descrição. O prefixo (2 a 10 letras, sugerido a partir do
  nome e imutável) forma a chave legível dos cards, como `SPEC-7`, numerada por quadro e nunca reaproveitada.
  O quadro nasce com as 6 colunas padrão, sem agentes, e com o avanço automático das configurações globais.
- **Edição do quadro** (`/projects/<id>/settings/boards/<PREFIXO>`): título e descrição salvos ao sair do campo,
  **Tornar padrão** e **Excluir quadro** (só um quadro não padrão e sem cards ativos; os arquivados vão junto).
  As colunas podem ser renomeadas, descritas, reordenadas e adicionadas (até 12), com os
  agentes e ligar o avanço automático, tudo salvo na hora. Todo quadro tem **exatamente uma coluna inicial** (onde
  os cards novos entram e onde só eles podem ser editados ou excluídos) **e uma final**, escolhidas pelo
  **papel** da coluna (`board_columns.role`), nunca pela chave: o quadro novo começa com **Backlog** inicial e
  **Production** final. Para trocar, edite uma coluna livre e torne-a inicial ou final (a anterior vira livre no mesmo
  save); no editor, a inicial e a final ficam sempre nas pontas da lista (a API aceita qualquer posição). A API (`PUT /boards/{id}/columns`, com `role`) recusa
  um quadro sem uma das duas ou com duas de um papel: `422` com `code: column_roles_invalid` e, em cada erro de `errors`, um
  `reason` (`no_initial`, `multiple_initial`, `no_final`, `multiple_final`). A opção **Abrir PR** (`open_pr`) pode
  ficar ativa em **no máximo uma coluna por quadro** (no quadro novo e nos existentes ela começa em **Review**, e
  pode ser movida para qualquer outra coluna, inclusive customizada): ao entrar nessa coluna, antes dos agentes, o PR
  do card é aberto ou reaproveitado com título e corpo `[<chave>] <título>`. A API recusa uma segunda coluna com
  `open_pr` (`422` com `code: column_open_pr_invalid` e `reason: multiple_open_pr`). Na UI, quando uma coluna já
  está ativa, o controle **Abrir PR** das outras fica desabilitado com o tooltip "Ativa em <nome da coluna>". A coluna final tem duas opções
  independentes: **Mesclar o PR automaticamente** (`auto_merge`) e **Arquivar automaticamente** (`auto_archive`);
  ambas valem só nela (nas demais ficam desligadas) e começam ligadas nos quadros existentes e no padrão. Com o
  arquivamento desligado, o card fica na coluna final e é arquivado à mão (**Confirmar deploy e arquivar**, ou o MCP
  `archive_card`). Uma coluna com cards ativos não pode ser removida.
- **Kanban**: o seletor no topo troca o quadro exibido, guardado na URL (`?board=SPEC`; sem a query, o quadro
  padrão). Um prefixo desconhecido cai no padrão com um aviso.
- **Épicos** podem ter cards em qualquer quadro: os cards gerados vão para o quadro escolhido ao aprovar o épico.

Decisão registrada em
[`specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md`](specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md).

## Cards avulsos

Além dos cards gerados pelos épicos, dá para criar cards direto no Kanban com **+ Novo card**:
título, descrição e, opcionalmente, um épico ativo (padrão **Nenhum**, o card avulso), em qualquer quadro. O card
nasce no fim da coluna inicial do quadro exibido (o Backlog, no quadro padrão) e percorre as colunas com os mesmos agentes, branch e avanço automático
dos cards de épico.

- No Kanban, cards vinculados mostram um ícone com o nome do épico no tooltip; avulsos não têm ícone.
- Enquanto está na coluna inicial, sem agente executando ou em fila, qualquer card pode ser **editado** (título,
  descrição, vincular, trocar ou remover o épico) e **excluído**. A exclusão é definitiva e apaga também as
  execuções e os logs.
- Arquivar ou excluir um épico afeta só os cards vinculados a ele naquele momento.
- Avulsos já implantados saem do quadro e podem ser consultados pela API (`GET …/board?standalone=true&include_archived=true`)
  ou pelo MCP (`get_kanban_board`).

Decisão registrada em
[`specs/014-standalone-cards/adr-0010-standalone-cards.md`](specs/014-standalone-cards/adr-0010-standalone-cards.md).

## Cards finalizados

A seção **Finalizados** (`/projects/<id>/finished`) lista os cards arquivados do projeto, de todos os quadros e
épicos, incluindo avulsos e cards de épicos ativos ou arquivados, sem incluir cards ativos. Os cards aparecem em
grade responsiva de três, duas ou uma coluna, do arquivamento mais recente ao mais antigo, com a data de
finalização em `pt-BR` no fuso do navegador. A paginação carrega 30 cards por vez com **Carregar mais**, que some
na última página, e o total é anunciado a leitores de tela.

Acima da grade, a barra de filtros mantém na URL a busca (`q`, gravada após 400 ms de debounce), o período de
finalização por dias locais (`from`, `to`), o épico (`epic`) e o usuário (`user`) usando `replace` e preservando os
demais parâmetros, como `card` e `board`. A busca consulta título ou chave no servidor; o período limita um campo
ao outro e, quando **De** é posterior a **Até**, mostra **A data inicial é posterior à final** junto aos campos sem
aplicar o período. Os selects usam as opções de `GET /cards/archived/filters` (épicos ativos e arquivados, com
**(arquivado)** nos arquivados, **Sem épico (avulsos)**, solicitantes e **Sem usuário** quando aplicável, além de
**Épico não encontrado** / **Usuário não encontrado** para UUIDs fora das opções). Cada mudança volta à primeira
página e faz uma nova consulta paginada, e o total acompanha os filtros. Um projeto sem cards finalizados mostra
**Nenhum card finalizado**; filtros ativos sem resultado mostram **Nenhum card encontrado** com **Limpar filtros**.

Clicar no card, ou acioná-lo por teclado, abre o detalhe somente leitura com logs, handoffs, respostas, resumo,
PR e issue e o rótulo **Arquivado**, sem ações de editar, mover, executar ou arquivar; ao fechar, o foco volta ao
card.

## Agentes e pipelines

Os agentes são cadastrados uma vez por projeto em **Propriedades → Agentes** (nome, descrição, modelo compatível com CLI `claude`, prompt, skills) e
selecionados nos pipelines do projeto (**Propriedades → Pipelines**: Discover, Técnico e Geração de cards) e
de cada coluna de cada quadro (**Propriedades → Quadros Kanban**). Em cada passo dá para ligar
"usar resposta do passo anterior", que passa a resposta final do agente anterior para o próximo.

**Contrato do prompt:** todo agente é autossuficiente. O prompt tem as seções `## Entrada` (o que o agente recebe:
card, handoff, repositório, mensagens) e `## Saída` (o que ele entrega) e não cita outro agente, coluna, posição nem
"etapa anterior" ou "próximo agente". Os agentes dos quadros não usam `read.source = previous_step` (o valor segue no
schema do manifesto, para os quadros fora desse contrato). A regra é travada em `backend/tests/test_agent_prompt_contract.py`
para os presets, o Discover padrão e os agentes do seed.

**Catálogo global de tags:** o botão **Gerenciar tags** do cabeçalho de **Propriedades → Agentes** (visível mesmo sem
agentes no projeto) abre o catálogo de tags da instância, compartilhado por todos os projetos: um aviso lembra que
renomear, recolorir ou excluir vale para todos. Cada tag mostra a cor e o uso (`N agentes · M projetos`; com um agente
global vinculado, os projetos são todos os da instância). Dá para criar (cor automática ou uma das 8 da paleta fixa:
Ardósia, Violeta, Índigo, Turquesa, Rosa, Fúcsia, Coral e Lima), renomear, recolorir e excluir; tag sem uso sai
direto, e tag em uso pede confirmação mostrando agentes e projetos afetados antes de desvincular. Nomes equivalentes
ignorando espaços nas pontas, maiúsculas e acentos são a mesma tag. A API é `/api/v1/agent-tags`
(`backend/app/api/v1/agent_tags.py`): `GET` ordenado com `agent_count`, `global_agent_count` e `project_count`; `POST`
sem `color` escolhe a cor menos usada (`422` para nome em branco ou cor fora da paleta); `PATCH`; e
`DELETE ?confirm=<bool>` (`204`; `409` com `tag_in_use` e as contagens se em uso e sem `confirm=true`). Colisão de nome
responde `409` com `tag_name_conflict`. As tabelas são `agent_tags` e `agent_tag_links` (migração
`backend/alembic/versions/0066_agent_tags.py`); as tags não entram nos campos de execução nem na versão do agente, e já
podem ser vinculadas aos agentes, usadas nos filtros da listagem e operadas pelas tools MCP.

**Ações do Agentic Dev e skills:** em **Ações do agente** o cadastro lista as operações do servidor MCP por grupos
(Consulta, Cards, Movimentação, Execução, Épicos, Discover e Notas). Marcar um grupo grava as ações dele naquele
momento; o grupo fica parcial quando só parte está marcada e uma ação criada depois nunca entra sozinha. Agentes novos
nascem sem nenhuma ação. Fora dos grupos, a seção **Sempre bloqueadas** lista as operações que nenhum agente
executa, cada uma com o motivo: irreversível (por exemplo `delete_card`), configuração (por exemplo `update_agent`) ou
aprovação ou fechamento que depende de pessoa (por exemplo `approve_epic`). Em jobs de card no Claude, o runner nega
por nome as ações não selecionadas e as bloqueadas; no `agy` e no `codex` valem só os bloqueios fixos; em agente com comando
próprio nada é aplicado, e o cadastro avisa quando o modelo (principal ou fallback) está fora do Claude ou há comando
personalizado. A lista de **skills** passou a ser regra no Claude: o runner desliga as skills do repositório e do
usuário que não estão nela (lista vazia desliga todas; skills de plugins de marketplace ficam fora do controle). Uma
skill listada que não existe gera o aviso `skill_not_found` na execução, sem falhar o passo, e o detalhe do agente
mostra as que a última execução da versão não achou. Se o `AGENTIC_AGENT_COMMAND` do runner não tem `{tool_flags}`,
nem as ações nem as skills são aplicadas e a execução avisa com `tool_flags_missing`. A garantia é do cliente: em
agentes com escrita, trate como defesa em profundidade. A seleção depende de o servidor MCP estar registrado no Claude
Code com o nome `agentic-dev`.

**Virada das ações e skills:** a migração `0063` preencheu, no deploy, as ações e as skills de cada agente usado em
colunas com o que ele chamou nos últimos 90 dias (só passos com detalhe de uso), sem as operações bloqueadas, subiu a
versão do agente e gravou o resumo, exibido no agente enquanto a versão for a da virada. Agentes sem histórico ficaram
sem ações e sem skills, marcados como tal; usos raros fora da janela exigem ajuste manual. Detalhes na
[nota de release](docs/releases/acoes-e-skills-dos-agentes.md).

Cada execução devolve ao app a **resposta final** do agente, as skills chamadas e eventuais avisos (detalhe do
card → **Respostas**).

**Escrita no repositório:** por padrão um agente **não pode gravar** no repositório. O runner bloqueia as
ferramentas de edição do agente e, ao final, desfaz qualquer arquivo criado, alterado ou apagado (inclusive
commits e trocas de branch), preservando alterações que você já tinha antes. Ligue **Pode gravar no
repositório** só para agentes que implementam código (ex.: coluna Doing). Caminhos ignorados pelo
`.gitignore` ficam fora dessa proteção. A proteção vale para a worktree do job (veja
[Execução em paralelo e worktrees](#execução-em-paralelo-e-worktrees)), nunca para o seu clone.

Por padrão cada agente é executado com
`claude -p --output-format stream-json --verbose {model_flags} {tool_flags} {session_flags} {system_prompt_flags} -- <prompt>`; troque com a variável
`AGENTIC_AGENT_COMMAND` (definida antes do `start`)
(placeholders `{prompt}`, `{model}`, `{name}`, `{model_flags}`, `{tool_flags}`, `{session_flags}` e `{system_prompt_flags}`, já com escape de shell; `{model_flags}` vale `--model <identificador>` quando o agente tem modelo e fica vazio sem modelo; `{session_flags}` fica vazio na 1ª tentativa e envia `--resume <session_id>` na retomada de handoff; `{system_prompt_flags}` envia a parte fixa do texto do agente de card (prompt do agente, regras de workspace, instruções de handoff e veredito) como system prompt, com `--append-system-prompt-file <arquivo> --exclude-dynamic-system-prompt-sections`, e `{prompt}` leva só a parte variável (card, épico, handoff recebido, saída anterior); o arquivo fica em `<data-dir>/system-prompts/`, fora da worktree, e é removido no fim da execução. Um template sem `{system_prompt_flags}`, um agente com comando próprio e os outros harnesses (`agy` e `codex`) recebem as duas partes concatenadas em `{prompt}`, a fixa primeiro; para desligar a separação, defina `AGENTIC_AGENT_COMMAND` sem o placeholder; identificadores iniciados por `-` são recusados e o passo falha) ou defina um comando
fixo no agente (seção **Avançado**, ex.: `make test`) — nesse caso a saída inteira é a resposta, sem
nenhuma flag de permissão. O que `{tool_flags}` concede em cada tipo de agente (as ações do Agentic Dev e as skills do cadastro entram nas mesmas flags, só em jobs de card no Claude):

| Agente | Permissões |
|--------|------------|
| Sem escrita (inclui Discover e geração de cards) | Bloqueia `Edit`, `Write` e `NotebookEdit` (o guard desfaz o resto). Libera comandos de leitura: `git status/diff/log/show/grep/blame/ls-files/…`, `gh pr view/diff/list/checks/status`, `gh issue view/list`, `gh repo view`, `gh run list/view`, `gh release list/view`, `gh search`, `ls`, `cat`, `head`, `tail`, `wc`, `grep`, `rg`, `tree`, `sort`, `uniq`, `cut`, `jq`, todos também com o prefixo `rtk`, e `rtk gain/discover/ls/grep/find/read/tree`. Nega os comandos com efeito fora da worktree: `git push`, `gh` que cria, edita, mergeia ou apaga (pr, issue, repo, release, label, secret, variable, workflow, run), `gh api` e `npm/pnpm/yarn/cargo/uv/poetry publish`, `twine upload`, `gem push`, com e sem `rtk`. |
| Com escrita | Aceita edições dentro do repositório (`--permission-mode acceptEdits`) e libera qualquer comando shell (`--allowedTools Bash`), inclusive `git push`, `gh pr create` e `* publish`. |
| Servidor MCP `agentic-dev` (qualquer agente de card no Claude) | Nega por nome exato cada ação do catálogo fora da seleção do agente e, sempre, as bloqueadas (também como `mcp__*__<operação>`); `restricted`, `actions` e `denied_actions` chegam no `StepSpec` (protocolo 20). |

Agentes sem escrita carregam as suas configurações de usuário do Claude Code; se um hook seu reescreve
`git status` em `rtk git status`, as duas formas já estão liberadas. `find`, `sed`, `awk` e `rtk proxy`
ficam de fora, porque podem executar ou alterar qualquer coisa. A lista completa está em
`runner/agentic_runner/tools/command_policy.py` ([ADR-0020](specs/032-runner-command-policy/adr-0020-runner-command-policy.md)).
Quando um agente sem escrita é negado num comando que só agentes com escrita executam, o aviso
`permission_denied` termina com **(exige agente com escrita)**: ligue **Pode gravar no repositório** no agente
ou deixe o passo para uma coluna com escrita.

**Arquivo de permissões:** para liberar ou negar outros comandos sem editar o runner, crie
`<data-dir>/permissions.toml` (padrão `~/.agentic-runner/permissions.toml`) ou aponte outro arquivo com
`AGENTIC_RUNNER_PERMISSIONS` antes do `start`. O arquivo só **soma** prefixos às listas padrão (cada um
vale também com `rtk`):

```toml
[read_only]
allow = ["uv run pytest", "npm test"]  # liberados para agentes sem escrita
deny = ["gh pr checkout"]              # negados para agentes sem escrita
[write]
deny = ["git push --force"]            # negados para agentes com escrita
```

O runner registra no log o arquivo carregado ao iniciar. Um arquivo inválido (TOML com erro, chave desconhecida, valor
que não é lista de textos, ou um `allow` que a lista de negação bloquearia) impede o runner de iniciar.

Agentes com escrita rodam com `--setting-sources project,local`, ou seja, ignoram hooks, permissões e
plugins das suas configurações de usuário do Claude Code (`~/.claude`). As do projeto continuam valendo. O servidor
MCP `agentic-dev` do seu escopo de usuário é a exceção: o runner passa essa entrada ao agente por `--mcp-config` (ver
[runner/README.md](runner/README.md#claude-code)).
Toda ação negada aparece na execução como aviso; num agente **com** escrita ela também faz o passo
falhar, para que o card não avance sem o trabalho feito. Se você depende das suas configurações
pessoais, use um `AGENTIC_AGENT_COMMAND` sem `{tool_flags}` e cuide das permissões nele. A coluna
**Review** garante um Pull Request via `gh` antes dos agentes (para cards de épico, apontando para a feature
branch), e a coluna final mergeia o PR dos cards de épico na feature branch, se o merge automático dela estiver ligado.

### Executar, reiniciar ou parar um agente do card

O detalhe do card mostra os agentes da coluna atual, na ordem da cadeia, com o status da execução mais
recente de cada um. Cada agente tem no máximo um ícone:

- **Parar agente** (■) no agente em execução: interrompe o agente e o restante da cadeia; o card fica
  `cancelled` e os agentes seguintes, "Não executado".
- **Reiniciar agente** (↺) num agente parado, com falha ou concluído, desde que todos os anteriores tenham
  concluído com sucesso: cria uma nova execução que **começa nele e segue até o fim da cadeia**, recebe a
  resposta do agente anterior (se o passo usa "resposta do passo anterior") e aplica as ações e o avanço
  automático da coluna, como no fluxo normal. Os agentes anteriores não rodam de novo, o histórico anterior
  fica intacto e a configuração usada é a **atual** do catálogo (dá para parar, ajustar o prompt e reiniciar).

O Play de um passo — executar **só** um agente que não rodou, foi pulado ou foi cancelado, sem rodar os
anteriores nem os seguintes, com o card terminando em `ready_for_review` na coluna atual — está disponível
via API (`POST /cards/{id}/steps/{step_index}/run`) e MCP (`run_card_agent`), sem botão no detalhe do
card; a elegibilidade vem de `can_run` / `run_blocked_reason` em `GET /cards/{id}/chain`.

Sem runner online, o reinício fica na fila e retoma a partir do agente escolhido quando o runner conectar;
se a cadeia da coluna mudou enquanto esperava, o card vai para `failed` explicando o motivo. "Tentar
novamente" e "Executar agentes" continuam rodando a **cadeia inteira** desde o primeiro agente. Pelo MCP:
`get_card_chain`, `run_card_agent` (Play de um agente), `restart_card_agent` (do passo até o fim) e
`stop_card_agent`, com as mesmas regras; `run_card` e `retry_card` rodam a cadeia inteira. Requer runner com
protocolo 3 ou superior (veja [Protocolo do Runner](#protocolo-do-runner)).
Decisão registrada em
[`specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`](specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md).

### Handoff entre colunas

Em **Propriedades → Quadros Kanban**, cada coluna pode **produzir** e/ou **consumir** handoff (tudo vem
desligado). Numa coluna produtora, o último agente recebe a instrução de terminar com um bloco
`<handoff>{"summary", "decisions", "pending", "risks"}</handoff>`. Se o bloco faltar ou for inválido e houver
sessão retomável (sem `command` próprio), o runner faz até **1 retomada somente leitura** com `--resume` sob
`WorkspaceGuard` (`handoff_retried`, preservando a 1ª resposta e somando o consumo); se persistir inválido (ou
sem sessão), o runner preserva `commit_hash` e `pr_url` e envia a resposta bruta (`handoff_unparsed`) ao
backend, que tenta normalizá-la via `Instructor` + `LiteLLM` (`handoff_normalized`) sem inventar conteúdo —
somente quando irrecuperável a execução e o card ficam `failed`. O mesmo normalizador multi-provedor atua como
fallback em fechamentos de PRD e blocos estruturados do Discover, decisões do Refinamento Técnico e Geração de
Cards (`envelope_normalized`). Se a cadeia terminar com handoff válido, uma nova versão é gravada no card. Uma coluna consumidora
entrega a **todos** os seus agentes, em qualquer ponto de partida (cadeia inteira, "Tentar novamente", reinício de
passo e Play), a versão mais recente da última outra coluna que produziu, com as **referências** (arquivos alterados e
lidos, commits, PR, testes e lint; a seção só entra quando existem); sem nenhuma versão, o card fica `failed`
("Handoff indisponível") e nenhum job é enviado. O agente produtor pode declarar arquivos lidos e checks no bloco
`<handoff>`; referências inválidas usam a mesma nova tentativa e, se persistirem, são descartadas com aviso
(`handoff_refs_discarded`) sem derrubar a coluna. Edições à mão e pelo MCP herdam as referências e recusam `refs`
(`handoff_refs_read_only`). A aba **Handoff** do card mostra as versões
e permite editar ou criar uma (gera uma versão humana, só com o card parado). Ao ligar o consumo na Review, a
tela oferece o agente **PR writer**, que reescreve o corpo do PR a partir do handoff. Pelo MCP:
`get_card_handoff` e `update_card_handoff`. Requer runner com protocolo 5 ou superior. Decisões registradas em
[`specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`](specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md) e
[`specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`](specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md);
as referências e a entrega a todos os agentes estão em
[`specs/040-handoff-references/spec.md`](specs/040-handoff-references/spec.md).

### Veredito do agente

Além do handoff, um agente pode terminar a resposta final com um **veredito** num bloco `<agent_status>` para
sinalizar sucesso ou reprovação:

```
<agent_status>{"status":"success"}</agent_status>
<agent_status>{"status":"error","reason":"O PR não cobre o requisito RF-03."}</agent_status>
```

- Vale o **último** bloco válido; sem bloco, a execução é tratada como `success`.
- Um veredito de **erro** **interrompe a cadeia**: os passos seguintes são pulados, o card fica `failed` com
  `last_error` igual ao motivo e o avanço automático é bloqueado.
- O veredito de erro **tem precedência sobre o `<handoff>`**: não há retomada de handoff nem "Invalid handoff".
- Um bloco inválido (JSON quebrado ou status desconhecido) é ignorado com o aviso `agent_status_invalid`.
- O runner (qualquer harness) faz o parsing e reporta `outcome` (`success`/`error`) e `outcome_reason` no
  `AGENT_RUN_FINISHED`; o motivo é truncado em 500 caracteres e tokens com cara de segredo são removidos.
- Para reprocessar uma passada reprovada, use **Tentar novamente** (`retry_card`).

### Coluna Review: Mapeador, Corretor e Juiz

O fluxo de revisão de PR de um quadro (ex.: o quadro **AD**) encadeia três agentes globais, com escrita no
repositório e modelo OpenRouter DeepSeek, na coluna de Review (`chain_previous=true` a partir do segundo):

**[downstream][OR] PR writer** → **[downstream][OR] Review - Mapeador** → **[downstream][OR] Review - Corretor** → **[downstream][OR] Review - Juiz**

- **Mapeador**: comenta no PR apenas os achados **novos**.
- **Corretor**: corrige os achados, valida, commita `fix(review): …` e responde `Resolvido em <sha>`.
- **Juiz**: relê o PR, roda a validação de novo, publica um único resumo `<!-- review-pass -->` e emite o
  veredito: `success` quando aprova, `error` com o motivo em uma frase quando reprova.

O critério de aprovação é não haver achado **crítica/alta/média** em aberto e a validação verde (ou só
falhas comprovadamente pré-existentes). Após uma reprovação, **Tentar novamente** (`retry_card`) roda a
passada de novo; o Mapeador pula os achados já resolvidos ou existentes. Para aplicar o fluxo a outro
quadro, crie os três agentes (`create_agent(is_global=true, can_write=true)`) e ligue-os com `set_pipeline`
na coluna de Review do quadro. Passo a passo em
[`docs/flows/review-agents.md`](docs/flows/review-agents.md).

### Execução em paralelo e worktrees

Cada clone em `<raiz>/<repo>` serve **só de origem**: nenhum job troca o branch dele nem grava arquivos nele. Cada
card roda numa git worktree própria em `<data-dir>/worktrees/<projeto>/cards/<card>` (no branch do card,
reaproveitada em todas as colunas de qualquer quadro), e os jobs de cada épico (branch, ADRs e geração de cards)
rodam em `<data-dir>/worktrees/<projeto>/epics/<épico>`, com a feature branch do épico em checkout. O caminho aparece na primeira linha do log do job. Se o
branch do card estiver em checkout no seu clone, o runner desanexa o clone (detached HEAD) quando ele está
limpo e avisa no log; com mudanças pendentes, o job falha explicando o que fazer.

O **limite de jobs em paralelo por máquina** (1 a 8, padrão 2) fica na página do runner: quantos jobs de card
e de épico cada máquina executa ao mesmo tempo. Mudar o valor vale na hora, sem reiniciar o runner. Turnos do
Discover e da conversa técnica e as checagens do PR de feature não ocupam vaga. O **comando de setup da cópia
de trabalho** (opcional) é configurado por vínculo em **Propriedades → Geral → Repositórios**: roda dentro de
cada worktree nova, antes dos agentes, com a saída no log (ex.: `npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .`).
Recebe `AGENTIC_WORKTREE` e `AGENTIC_ORIGIN_REPO`, tem limite de 30 minutos e roda de novo quando o comando
muda. Se falhar, o job falha sem rodar agentes e o setup é refeito na próxima tentativa. Enquanto a execução
por repositório não existe, o runner usa a branch base, o setup e o diretório de ADRs do primeiro vínculo ativo
do projeto.

Sem vaga, cards (de todos os quadros) e jobs de épico ficam **Aguardando vaga (Nº)**, numa fila única do projeto por
ordem de chegada, e começam sozinhos quando uma vaga libera. O card que avança por auto-avanço usa a vaga que
acabou de liberar. **Aguardando runner** continua significando que não há runner online. As worktrees são
removidas quando o card é arquivado ou excluído e quando o épico é arquivado, excluído ou concluído (o branch
local fica); cancelar um job mantém a worktree para o *Tentar novamente*. Ao conectar, o runner remove as que
sobraram enquanto estava desligado. Requer runner com protocolo 6 ou superior (`cd runner && uv sync`). Decisão registrada
em [`specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`](specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md).

## Consumo do Claude

A aba **Consumo** das **Propriedades** do projeto (`/projects/<id>/settings/usage`) mostra os tokens e o custo
estimado das execuções naquele projeto: passos de agente em cards, geração de
cards dos épicos, turnos do Discover e da conversa técnica no runner e chamadas de **normalização estruturada**
executadas diretamente pelo backend (origem **Plataforma**, `source: "backend"`, estágio `structured_fallback`,
associadas ao projeto e ao épico quando aplicável; execuções antigas de fases de entrega continuam
na conta). O consumo é sempre do projeto aberto, sem filtro de projeto. Os filtros
(período, agente, origem e status) ficam na URL e as datas seguem o fuso do navegador. Links antigos para
`/usage` redirecionam para essa aba (do projeto do link ou do último usado). A aba traz:

- **Cartões**: custo estimado, tokens (input, output, cache read e cache write), número de runs e custo médio por run.
- **Gráfico**: custo ou tokens por dia (por semana ou mês em períodos maiores), empilhado pelos 5 agentes que mais gastaram.
- **Tabela por agente**: "Agente · Projeto", com o custo médio de cada versão do agente e os tokens por origem
  (**Agente principal**, **Subagentes** e **Origem não identificada**). Chamadas gravadas antes da captura da origem,
  da Plataforma ou sem dados de uso ficam fora da divisão; quando o período tem chamadas assim, a aba avisa
  "Divisão por origem disponível desde <data>". A coluna não identificada soma os totais dessas chamadas, então a
  soma das colunas pode diferir de **Tokens**; o selo `parcial` marca chamadas cortadas no limite de 500 passos.
- **Quebra por modelo**: o modelo que de fato rodou.
- **Candidatos à economia** e **chamadas**: grupos de chamadas por etapa e agente, com os mesmos tokens por origem,
  sinais de economia e triagem. O detalhe de uma chamada lista os passos, com o selo de origem de cada um e o
  arquivo lido por `cat`/`sed`/`head`/`tail` (os prefixos `cd` são pulados); passo em que o provedor não enviou
  nenhum contador mostra "não informado pelo provedor" (caso do OpenRouter, conclusão provisória em
  [`docs/runbooks/openrouter-tokens-por-passo.md`](docs/runbooks/openrouter-tokens-por-passo.md)).

O tamanho em caracteres das seis partes do prompt de cada execução de card também é gravado (sem conteúdo e sem
tela), para a análise de remedição somente leitura
(`uv run --no-dev python -m app.analysis.remeasure`, ver [`docs/runbooks/remedicao-de-consumo.md`](docs/runbooks/remedicao-de-consumo.md)).

O detalhe do card mostra o consumo de cada run e o total do card.

O custo das runs no runner é o `total_cost_usd` que o próprio Claude Code calcula com **preços de API** (ou o cálculo pelos preços do catálogo de modelos nas chamadas de **Plataforma**). Em assinatura Pro/Max
ele não é o valor cobrado, por isso aparece sempre como **custo estimado**. Uma run interrompida antes do
fim registra os tokens consumidos até ali, sem custo ("consumo parcial"). Agentes com comando customizado, ou
runners anteriores a esta versão, aparecem como "sem dados de uso". Só execuções a partir desta versão entram
na conta. Excluir um projeto apaga o consumo dele; excluir um agente mantém o consumo, com o nome que o agente
tinha. Decisão registrada em
[`specs/020-claude-usage-dashboard/adr-0013-usage-records.md`](specs/020-claude-usage-dashboard/adr-0013-usage-records.md).

## Navegação e URLs

A navbar traz a marca, o seletor de projeto (os 5 últimos acessados e **Visualizar todos**, com busca por
nome), o botão **Novo projeto** e o status do runner, que leva à configuração dele. Logo abaixo, uma **faixa
operacional** mostra em tempo real os jobs em execução, na fila e com falha, os tokens gastos hoje e o estado da
conexão (reduzida a "Sem atividade" quando não há nada rodando). **Cmd/Ctrl-K** abre a paleta de comandos, que
salta para um projeto, o Runner ou as Configurações e também executa comandos (novo projeto, novo card e as ações
da seleção em lote) ao digitar. A sidebar lista as seções do projeto e pode ser recolhida; **Propriedades** abre
uma sidebar própria (Voltar ao dashboard, Geral, Consumo, Agentes, Pipelines e Quadros Kanban). O menu do avatar
leva às configurações da conta, à **Ajuda** e a sair. Cada página tem endereço próprio:

| Endereço | Página |
|----------|--------|
| `/projects/<id>/board` · `?board=<PREFIXO>` | Kanban do quadro padrão, ou do quadro indicado |
| `/projects/<id>/board?epic=<id>` | Kanban filtrado pelos cards de um épico |
| `/projects/<id>/epics` · `/epics/archive` | Épicos: abas Ativos e Arquivo |
| `/projects/<id>/epics/<épico>/<aba>` | Épico: abas `produto` (padrão), `tecnico` e `tarefas` |
| `/projects/<id>/finished` | Finalizados: cards arquivados do projeto em grade paginada, somente leitura, com filtros de busca, período, épico e usuário na URL |
| `/projects/<id>/runner` | Configuração do runner |
| `/projects/<id>/settings` · `/settings/usage` | Propriedades: Geral (nome, descrição, seção **Repositórios** com adicionar/editar/desvincular vínculos e **Máquinas**) e Consumo do Claude |
| `/projects/<id>/settings/agents` | Propriedades: Agentes |
| `/projects/<id>/settings/pipelines` · `/pipelines/technical` · `/pipelines/card_generation` | Propriedades: Pipelines, abas Discover, Técnico e Geração de cards |
| `/projects/<id>/settings/boards` · `/boards/<PREFIXO>` | Propriedades: Quadros Kanban e a edição de um quadro |

As configurações da conta ficam numa área própria, aberta por **Configurações** no menu do avatar. Ela tem
sidebar própria, cujo primeiro item, **Voltar ao dashboard**, volta ao Kanban do projeto selecionado. A navbar
continua mostrando o último projeto usado e o status do runner (o estado da conexão fica na faixa operacional);
trocar de projeto ali não sai das configurações.

| Endereço | Página |
|----------|--------|
| `/settings/globals` | Configurações globais: nome da instância, avanço automático padrão e modelo padrão de normalização (`/settings` abre esta) |
| `/settings/models` | Perfis de Provedor e Catálogo de Modelos |
| `/settings/tokens` | Tokens de acesso pessoais (servidor MCP e runner) |
| `/settings/users` | Usuários e auditoria (administradores) |

`/` abre a **página inicial** (Início): a lista de projetos (cada um com o seu estado ao vivo — jobs em execução,
na fila ou com falha) e a atividade recente, com o botão **Continuar em …** para reabrir o projeto usado por
último. A telemetria da instância fica só na faixa operacional do shell; a página é um lançador enxuto. Os
projetos recentes e o estado da sidebar ficam no navegador, por usuário. A faixa operacional, a atividade recente
e o estado por projeto vêm de `GET /api/v1/operations/summary` (contagens de jobs em execução/na fila/com falha,
tokens de hoje, a lista de atividade e o detalhamento por projeto; aceita `project_id` opcional e `tz`). Quando o
backend serve o frontend (`AGENTIC_STATIC_DIR`), qualquer endereço de página devolve o `index.html`, então
recarregar ou abrir um link direto funciona; arquivos e rotas da API que não existem continuam respondendo 404.

## Arquivo e exclusão de épicos

- **Arquivar**: qualquer usuário, no cabeçalho do épico, informando um motivo. O épico sai da aba
  **Ativos** e do quadro, vai para a aba **Arquivo** e fica somente leitura. Não é possível arquivar
  enquanto houver agentes em execução ou cards aguardando runner.
- **Arquivar é permanente**: nenhum usuário, nem administrador, pode desarquivar
  (`POST …/unarchive` responde `409 epic_archive_permanent`). Desarquivamentos antigos continuam no histórico.
- **Relatório**: abrir um épico no Arquivo mostra uma página única com o motivo, o PRD, o épico técnico, o
  resumo das execuções, o resultado da última execução de cada agente e os cards. Use **Imprimir**
  para gerar um PDF pelo navegador.
- **Registro de auditoria**: ao arquivar, o relatório completo é gravado na mesma transação em
  `epics.report_snapshot` (JSON com `schema_version`, `generated_at`, `backfilled` e `report`). O relatório
  de um épico arquivado vem desse registro, então mudanças posteriores em agentes ou projeto não o
  alteram. O registro nunca é reescrito e só some com a exclusão do épico. Relatórios gravados antes dos
  épicos (entregas) continuam legíveis.
- **Excluir**: só administradores. Pede o título como confirmação e apaga o épico com o épico técnico,
  cards, execuções, logs e o registro de auditoria. Só fica um registro de quem excluiu e quando
  (`epic_deletions`).

Quem é administrador vem do cadastro de usuários (próxima seção). A UI consulta `GET /api/v1/me` e mostra as
ações conforme as permissões (`epic.delete`, `settings.manage`, `users.manage`).

## Login com GitHub e usuários

Cada pessoa entra com a própria conta do GitHub, por um GitHub App (feature 012,
[`ADR-0009`](specs/012-github-login/adr-0009-github-login.md)). Não há cadastro aberto nem senha:

- Um administrador cadastra o **email do GitHub** da pessoa em **Configurações → Usuários**
  (`/settings/users`) e escolhe o papel: **administrador** (todas as permissões) ou **membro** (nenhuma das
  permissões de administração). O sistema não envia email.
- No primeiro login, a conta do GitHub é vinculada ao cadastro cujo email esteja entre os emails
  **verificados** dela. Daí em diante a pessoa é reconhecida pela conta, mesmo que troque de email no GitHub.
- A sessão dura 14 dias sem uso e se renova a cada acesso. **Sair** fica no avatar da navbar.
- Desativar um usuário encerra as sessões e revoga os tokens de acesso dele na hora. Usuários nunca são
  excluídos; o histórico continua apontando para eles.
- O primeiro administrador (*root*) vem de `AGENTIC_ROOT_ADMIN_EMAIL` e é criado quando não há nenhum
  administrador. Ele não pode ser rebaixado nem desativado.
- A aba **Auditoria** registra logins (inclusive recusados, com o motivo) e toda mudança de usuários.
- Ao criar um projeto, um ou mais repositórios são escolhidos numa lista dos repositórios que você acessa nas
  instalações do App (com chips para revisar a seleção e rótulo/branch base por repositório); os vínculos podem
  ser adicionados, editados ou desvinculados depois em **Propriedades → Geral → Repositórios**. Ao abrir um
  projeto cujo repositório você não acessa, aparece um aviso (o projeto continua usável); com vários vínculos,
  o aviso considera o acesso agregado a todos eles.
- O App pede **Account → Email addresses: Read**, **Repository → Metadata: Read** e **Repository → Issues: Read**,
  esta última para importar issues no Discover. Para criar repositórios em organizações e enviar arquivos às
  instalações do App, também são necessárias **Repository → Administration: Read & Write** e
  **Repository → Contents: Read & Write**.
- Em um App que já existe, cada instalação precisa aprovar cada permissão nova, e quem aprova é um administrador da
  instalação. O deploy não depende dessas aprovações: até lá, a modal **Importar ideias** explica o que falta.
- Quando faltar uma das permissões de escrita, a lista unificada de donos (`GET /api/v1/github/owners`) sinaliza
  `can_create_repositories` como `false` (ou `null` quando o GitHub não informa as permissões) e devolve
  `install_url`; a criação/commit recusa com `403` e `code: github_app_permission_missing`, também com
  `install_url`. Para resolver, abra as configurações do GitHub App em
  **GitHub → Settings → Developer settings → GitHub Apps** (ou no perfil da organização), conceda
  **Administration: Read & Write** e **Contents: Read & Write** e faça um administrador de cada instalação
  aprovar as permissões no link de instalação/reconfiguração.

### Token pessoal do GitHub

Para criar repositórios na sua conta pessoal, além dos repositórios das instalações do App, cadastre um
**Personal Access Token** em **Configurações → Tokens de acesso → Token pessoal do GitHub**
(`/settings/tokens#github-pat`):

- O token é validado no GitHub (`GET /user`) antes de ser aceito e precisa pertencer à sua conta do GitHub.
- **Classic**: exige os escopos `repo` e `delete_repo` (o segundo permite remover o repositório órfão quando
  a criação do projeto falha). **Fine-grained**: conceda a permissão **Administration (Read and write)**
  aos repositórios desejados; a falta de permissão só é detectada na tentativa de criar o repositório.
- O valor é gravado cifrado com Fernet (`AGENTIC_TOKEN_ENCRYPTION_KEY`) e nunca é devolvido pela API nem
  renderizado pela interface: a tela mostra apenas tipo, conta, escopos e data de atualização.
- A rota `/api/v1/me/github-pat` aceita somente a sessão do navegador. Tokens `agd_pat_` (MCP ou runner) não
  leem nem alteram o PAT.
- Remover o token ou desativar o usuário apaga o valor guardado; sem ele, a criação de repositórios na conta
  pessoal fica indisponível até um novo cadastro.

Variáveis obrigatórias (o backend não sobe sem elas):

| Variável | Uso |
|----------|-----|
| `AGENTIC_PUBLIC_URL` | Endereço público da instância; em dev, `http://localhost:5173` (o Vite repassa `/api` e `/ws` ao backend). |
| `AGENTIC_ROOT_ADMIN_EMAIL` | Email do primeiro administrador. |
| `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG` | O GitHub App do login. |
| `AGENTIC_TOKEN_ENCRYPTION_KEY` | Chave Fernet que cifra os tokens do GitHub guardados. |

Como criar os Apps (um de produção, outro de desenvolvimento local) e validar tudo:
[`specs/012-github-login/quickstart.md`](specs/012-github-login/quickstart.md).

**Simulador local do GitHub (automação por IA / dev offline)**: em execução estritamente local
(`AGENTIC_PUBLIC_URL` em `localhost`, `127.0.0.1` ou `::1`), defina `AGENTIC_MOCK_GITHUB=true` no `backend/.env`
para montar um simulador embutido em `/_mock/github` (o Vite repassa `/_mock` ao backend). Ao clicar em **Entrar com
GitHub** em `/login`, o login conclui em 1 clique sem acessar `github.com`, espelhando o administrador raiz (ou o
usuário indicado em `AGENTIC_MOCK_GITHUB_EMAIL`) e aprovando repositórios/issues localmente (com dados extras opcionais
via `AGENTIC_MOCK_GITHUB_FIXTURE`). Fora de loopback o backend recusa subir. Detalhes em
[`specs/036-local-github-mock/quickstart.md`](specs/036-local-github-mock/quickstart.md) e
[`specs/036-local-github-mock/adr-0023-local-github-mock.md`](specs/036-local-github-mock/adr-0023-local-github-mock.md).

## Configurações globais

**Configurações globais** fica em `/settings/globals` (menu do avatar → **Configurações**). Todos veem os valores;
só quem tem `settings.manage` (administradores) altera, testa a extração, descarta ou restaura os padrões.

- **Nome da instância** (1 a 60 caracteres): aparece na marca da navbar e no fim do título das abas.
  Enquanto nenhum nome for salvo, vale `AGENTIC_APP_NAME` (padrão `Agentic Dev Control Plane`); o nome
  salvo prevalece sobre a variável. Para manter o nome curto antigo, use `AGENTIC_APP_NAME="Agentic Dev"`.
- **Avanço automático padrão** (Backlog, To Do, Doing, Review e Staging): copiado para as colunas de cada
  quadro criado depois, inclusive o quadro inicial de novos projetos. Quadros existentes não mudam.
- **Saídas estruturadas**: define opcionalmente o **Modelo padrão de normalização** (qualquer modelo do catálogo
  com Perfil de Provedor vinculado) para o fallback via `Instructor` + `LiteLLM` no backend. Sem modelo padrão,
  o backend usa automaticamente o modelo e o perfil do próprio agente quando disponível (ou mantém o fallback
  inativo se o agente usar apenas login local do CLI). O botão **Testar extração estruturada** valida o modelo
  selecionado antes ou depois de salvar, exibindo status, modo efetivo, tokens e latência sem gravar consumo em
  projetos. Enquanto selecionado aqui, o modelo é tratado como "em uso" (não permite remover seu Perfil de
  Provedor e pede confirmação pelo título ao excluir do catálogo).
- **Restaurar padrões**: pede confirmação, volta o nome a seguir `AGENTIC_APP_NAME`, desliga todas as colunas e
  limpa o modelo padrão de normalização.

API: `GET /api/v1/settings`, `PUT /api/v1/settings`, `POST /api/v1/settings/reset` e
`POST /api/v1/settings/structured-output/test` (as três últimas respondem `403` sem `settings.manage`). Decisão
registrada em [`specs/009-global-app-settings/adr-0006-global-app-settings.md`](specs/009-global-app-settings/adr-0006-global-app-settings.md).

### Perfis de provedor e catálogo de modelos

A página **Modelos** (`/settings/models`) reúne os **Perfis de Provedor** e o **Catálogo de Modelos** da
instância (edição restrita a `settings.manage`):

- **Perfis de Provedor** (`/api/v1/provider-profiles`): guardam credenciais cifradas com Fernet (somente escrita;
  nunca expostas em respostas, logs ou diagnósticos) para 7 provedores suportados — `Anthropic` (padrão em novos
  cadastros e mantido nos perfis pré-existentes), `OpenAI`, `Gemini`, `DeepSeek` e `OpenRouter` (com **URL base
  opcional**, usando o endereço oficial padrão quando em branco) e `Ollama` e `OpenAI Compatível (Custom)` (com
  **URL base obrigatória**). Enquanto houver modelos `claude` vinculados a um perfil `Anthropic`, trocar o
  provedor para outro retorna `409`.
- **Catálogo de Modelos** (`/api/v1/models`): define título, identificador único, preços por milhão de tokens
  (input/output), **tipo de execução** (`harness`, fixado na criação e somente leitura na edição: `claude` para
  agentes CLI no runner + plataforma, aceitando perfil `Anthropic` ou nenhum; `litellm` exclusivo para chamadas da
  plataforma, exigindo Perfil de Provedor e bloqueado em Agentes de projeto) e **modo de extração estruturada**
  (`instructor_mode`: `auto`, `tools`, `json` ou `md_json`). Cada linha com Perfil de Provedor traz a ação
  **Testar extração estruturada**.

Decisão registrada em
[`specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`](specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md).

## Documentação da API (Swagger)

O backend serve a especificação OpenAPI em `/openapi.json`, o Swagger UI em `/docs` e o ReDoc em `/redoc`. Em
dev, abra pelo endereço do frontend (`http://localhost:5173/docs`): o Vite encaminha as três rotas ao backend, e
o "Try it out" com a sessão do navegador passa na checagem de `Origin` das escritas. Em `http://localhost:8000/docs`
as escritas com o cookie respondem `403 origin_not_allowed`.

O botão **Authorize** aceita um token de acesso (`BearerAuth`, cole o `agd_pat_...` sem o `Bearer`), que dispensa
a checagem de `Origin` e fica salvo ao recarregar a página. Valem as regras de sempre: token `read` só lê, token
`runner` só chega a `/api/v1/runner/whoami` e `/api/v1/tokens*` exige a sessão (`CookieAuth`). WebSockets
(`/ws/*`) e `/mcp` ficam fora da especificação.

Os erros seguem o schema `ErrorResponse` (`detail` e um `code` estável, mais campos de alguns códigos). Cada
operação de `/api/v1` documenta `401` e `403`; as que têm parâmetro no caminho, `404`; as escritas, `409`.

| Variável (servidor) | Uso |
| --- | --- |
| `AGENTIC_OPENAPI_ENABLED` | `false` desliga `/openapi.json`, `/docs` e `/redoc` (respondem 404); padrão `true`. |
| `AGENTIC_OPENAPI_REQUIRES_LOGIN` | `true` exige a sessão ou um token (exceto `runner`) nas três rotas, que respondem `401` sem credencial; padrão `false`. Entre na UI antes de abrir `/docs`. |

## Servidor MCP

O `agentic-mcp` deixa assistentes de IA compatíveis com MCP (Claude Code, Claude Desktop, Cursor…) consultarem e
conduzirem o Agentic Dev em nome de um usuário. Há duas formas de conectar, com as mesmas 88 operações:

- **Remota** (passo 2): a própria instância serve o MCP em `https://<instância>/mcp`. O cliente só precisa da URL
  e do token; serve também para agentes rodando em servidores.
- **Local** (passo 2b): o cliente MCP inicia o processo na sua máquina e conversa com ele por stdio; o servidor
  só faz conexões de saída para a API `/api/v1` da instância, sem abrir portas. Use quando o cliente só aceita
  programas locais (por exemplo, o arquivo de configuração do Claude Desktop).

**1. Gere um token.** No menu do avatar, abra **Configurações → Tokens de acesso** (`/settings/tokens`), clique em **Gerar token**,
dê um nome, escolha o escopo e a validade e copie o valor `agd_pat_…`: ele é exibido uma única vez.

- **Somente leitura** (`read`): só consultas. Qualquer alteração é recusada com `sem_permissao`
  (`token_read_only`).
- **Leitura e escrita** (`write`): tudo o que você pode fazer na interface. O token nunca tem mais permissões
  que o dono (por exemplo, configurações restritas a administradores continuam restritas).
- **Validade**: 30 dias (padrão), 90 dias ou sem expiração. Revogar na mesma página corta o acesso na
  requisição seguinte. O token não abre a interface web nem gera outros tokens.

**2. Conecte o cliente MCP pela URL (remoto).** Nada a instalar:

```bash
claude mcp add --transport http agentic-dev https://sua-instancia.onrender.com/mcp --header "Authorization: Bearer agd_pat_..."
```

No Codex (`~/.codex/config.toml`), a mesma conexão remota usa o token por variável de ambiente, sem gravá-lo no arquivo:

```bash
export AGENTIC_MCP_TOKEN=agd_pat_...
codex mcp add agentic-dev --url https://sua-instancia.onrender.com/mcp --bearer-token-env-var AGENTIC_MCP_TOKEN
```

Em arquivos de configuração (`.mcp.json` do Claude Code; o Cursor usa o mesmo objeto, sem `type`):

```json
{
  "mcpServers": {
    "agentic-dev": {
      "type": "http",
      "url": "https://sua-instancia.onrender.com/mcp",
      "headers": { "Authorization": "Bearer agd_pat_..." }
    }
  }
}
```

- Só o token de acesso vale em `/mcp`: a sessão da interface (login com GitHub) é recusada com 401
  `WWW-Authenticate: Bearer`. Escopo, validade e revogação funcionam como no modo local.
- Cada chamada é independente (sem sessão), então reinícios da instância não exigem reconectar. No plano
  gratuito da Render, a primeira chamada depois que o serviço dorme leva cerca de 1 minuto.
- Fora da v1: OAuth, que é o que os conectores do claude.ai e do ChatGPT exigem; use um cliente que aceite
  cabeçalhos (Claude Code, Cursor, VS Code, agentes próprios).

| Variável (servidor) | Uso |
| --- | --- |
| `AGENTIC_MCP_HTTP_ENABLED` | `false` desliga o `/mcp` (responde 404); padrão `true`. |
| `AGENTIC_MCP_ALLOWED_HOSTS` | Opcional, JSON: hosts aceitos em `/mcp`, ex. `["sua-instancia.onrender.com"]`. Vazio aceita qualquer host. |

**2b. Ou rode o servidor localmente (stdio).** Sem clonar o repositório (precisa de
[`uv`](https://docs.astral.sh/uv/)):

```bash
claude mcp add agentic-dev \
  -e AGENTIC_MCP_URL=https://sua-instancia.onrender.com \
  -e AGENTIC_MCP_TOKEN=agd_pat_... \
  -- uvx --from "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server" agentic-mcp
```

O mesmo servidor local no Codex (forma recomendada para os agentes do Runner, que copiam a entrada `agentic-dev`
da sua configuração; ver [runner/README.md](runner/README.md#codex)):

```bash
codex mcp add agentic-dev \
  --env AGENTIC_MCP_URL=https://sua-instancia.onrender.com \
  --env AGENTIC_MCP_TOKEN=agd_pat_... \
  -- uvx --from "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server" agentic-mcp
```

Claude Desktop (`claude_desktop_config.json`) e Cursor (`.cursor/mcp.json`) usam o mesmo formato:

```json
{
  "mcpServers": {
    "agentic-dev": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/mikansc/agentic-dev#subdirectory=mcp-server", "agentic-mcp"],
      "env": { "AGENTIC_MCP_URL": "https://sua-instancia.onrender.com", "AGENTIC_MCP_TOKEN": "agd_pat_..." }
    }
  }
}
```

| Variável | Uso |
| --- | --- |
| `AGENTIC_MCP_URL` | URL da instância, sem `/api/v1` (local: `http://localhost:8000`). |
| `AGENTIC_MCP_TOKEN` | O token `agd_pat_…`. |
| `AGENTIC_MCP_TIMEOUT` | Opcional: segundos por chamada à API (padrão 15). |

Sem `AGENTIC_MCP_URL` ou `AGENTIC_MCP_TOKEN`, o servidor inicia mesmo assim e toda operação responde
`nao_autenticado` dizendo o que configurar.

**Operações (88).** Distribuição por módulo: `read.py` (20), `boards.py` (3), `discover.py` (17),
`epics.py` (13), `kanban.py` (14), `config.py` (13), `notes.py` (6) e `templates.py` (2). Leitura: `get_current_user`, `list_projects`, `get_project`, `list_project_repositories` (vínculos ativos, paginados), `list_epics` (ativos ou
arquivados), `get_epic`, `get_epic_report`, `list_epic_cards` (com requisitos, decisões e PR de cada card),
`get_kanban_board`, `get_card`, `list_card_runs`, `get_card_chain`, `get_card_logs`, `get_card_handoff`,
`list_agents` (com filtros opcionais `scope`, `q`, `tag_ids`, `tag_mode` e `untagged`; combinações `untagged=true` + `tag_ids` são recusadas localmente), `list_agent_tags` (catálogo global de tags com `agent_count`, `global_agent_count` e `project_count`), `get_agent` (inclui `tags`), `list_models` (ID, título, identificador, `harness`, `instructor_mode` e os níveis de esforço aceitos em
`available_efforts` do catálogo de modelos),
`get_pipeline`, `get_global_settings`, `list_boards` (colunas com `role`, `auto_merge`, `auto_archive` e `open_pr`), `set_board_column_roles` (define a coluna inicial, a final, as opções da final e `open_pr_column`), `list_agent_actions` (catálogo de ações do MCP, com grupos, ações e bloqueadas), `list_repo_templates` (templates de repositório com
`parameters`, `project_defaults` e os caminhos dos arquivos, sem o conteúdo). As execuções devolvidas por `list_card_runs` e
`get_card_chain` (cada passo em `latest_run`) expõem `outcome` (`success`, `error` ou `null`) e
`outcome_reason` (o motivo do veredito de erro; `null` quando não há); execuções puladas e as anteriores à
migração `0039` têm `outcome = null`. Elas também trazem `fallback`: resumo compacto da tentativa de fallback
(`status`, `reason_code`, `reason_summary`, `model`, `title`, `harness`, `effort`, `error`, `primary_model`,
`primary_harness`, `primary_effort`, `primary_error`, `primary_logs_available` e `primary_logs_truncated`), sem
`primary_usage`, `primary_usage_record_id` nem os logs do principal, e `null` quando o fallback não foi acionado;
os logs da tentativa principal ficam só na interface. `list_agents` e `get_agent` devolvem `fallback_model_id`, `fallback_model` e
`fallback_effort` de cada agente. Discover: `list_ideas` (com o estágio `awaiting`, várias situações em `status`, busca `q` e os totais `total` e `project_total`),
`get_idea` (com o contexto e a `context_revision`), `create_idea` (só registra), `update_idea_text` (só o texto), `update_idea_title` (título de ideia aguardando ou em refinamento, com `expected_title`), `add_idea_files`,
`get_idea_file`, `delete_idea_file`, `add_idea_link`, `delete_idea_link`, `start_idea_refinement` (exige
`confirm=true`), `send_idea_message`, `answer_idea_questions`, `cancel_idea_turn`, `close_idea`,
`confirm_idea`, `discard_idea`. Épicos: `create_epic`, `archive_epic`, `start_technical_refinement`,
`send_technical_message`, `answer_technical_questions`, `close_technical_refinement`, `submit_technical_review`,
`approve_epic` (com o quadro dos cards, UUID ou prefixo; padrão, o quadro padrão), `retry_epic_preparation` e
`generate_epic_cards_for_changes`. Kanban: `create_card` (avulso ou num épico ativo, em qualquer quadro, com
`agentic_execution` opcional), `update_card`, `delete_card`, `move_card` (com `board_id`, muda de quadro com nova
chave e a flag desligada; sem ele, muda de coluna), `run_card` (executa a cadeia da coluna agora, com a flag
ligada ou desligada, desde que o card não tenha execução ativa), `set_card_agentic_execution` (liga ou desliga
a Execução Agêntica), `retry_card`, `cancel_card`,
`archive_card`, `run_card_agent`, `restart_card_agent`, `stop_card_agent` (executar, reexecutar ou parar um
agente específico da cadeia do card), `update_card_handoff`. As
operações de Kanban aceitam `board_id` (UUID ou prefixo, ex.: `SPEC`; omitido, o quadro padrão) e `card_id`
como UUID ou chave legível (`SPEC-7`, com `project_id`). Notas: `list_notes` (ativas por padrão; aceita
`archived` ou `all`, com filtros por projeto e paginação), `get_note`, `create_note`, `update_note`,
`archive_note` e `reopen_note`. Configuração: `create_project` (nome, `repositories` com ao menos um item —
`repo_url`, `alias`, `default_branch`, `worktree_setup_command` e `adr_dir` —, `write_adrs` opcional com padrão
`true` e descrição opcional),
`create_project_from_template` (repositório privado a partir de um template de `list_repo_templates`; omitido,
o template embutido `em branco`; aceita `write_adrs` apenas para projeto novo e `project_id`/`alias` opcionais para
vincular a um projeto existente), `update_project` (`name`, `description` e `write_adrs`),
`list_project_repositories` (em Leitura), `add_project_repository` (inclui ou reativa o mesmo slug),
`update_project_repository` (rótulo, branch base, setup e diretório de ADRs; URL imutável; string vazia limpa
campos opcionais) e `unlink_project_repository` (desvinculação lógica; devolve `conflito` com `last_repository`,
`repository_unlink_blocked` e os bloqueios, ou `repository_unlinked`),
`create_agent` e `update_agent` (modelo de harness de CLI, `harness="claude"`, `harness="agy"` ou `harness="codex"`, por `model_id`, de
`list_models`; `tag_ids` vincula tags do catálogo global sem alterar a versão do agente — em `update_agent`, omitido mantém as atuais e `[]` limpa todas; `actions`, a lista de operações do MCP que o agente pode chamar, validada contra `list_agent_actions` (nome desconhecido ou bloqueado é recusado com `validacao`); em `update_agent`, omitir mantém o atual e `clear_model=true` volta ao padrão; modelo de fallback por
`fallback_model_id` e esforço dele por `fallback_effort`, um dos `available_efforts` do modelo de fallback; em
`update_agent`, `clear_fallback_model=true` e `clear_fallback_effort=true` os removem e combinar cada flag com o
próprio campo é recusado com `validacao` antes de chamar a API; as demais regras do fallback vêm da API, como na
interface web), `delete_agent`, `create_agent_tag`, `update_agent_tag` (exige ao menos `name` ou `color`), `delete_agent_tag` (exclui diretamente quando sem uso; em uso sem `confirm=true` retorna `conflito` `tag_in_use` com `agent_count`, `global_agent_count` e `project_count`), `set_pipeline` (escopos `discover`, `technical` e
`card_generation`, além das colunas), `set_column_auto_advance`. O que cada agente lê e produz de handoff é
definido no `context_manifest` do cadastro do agente (`create_agent`/`update_agent`, lido em
`list_agents`/`get_agent`); o handoff de cada card fica em `get_card_handoff` e `update_card_handoff` (por `agent_id`).
As operações de entregas e fases foram removidas com a
feature 029.

As regras são as da interface (decisões aprovadas antes de aprovar o épico, PRD editável só em planejamento,
runner offline, unicidade de repositório e rótulo, bloqueios de desvinculação…), e as recusas chegam ao
assistente como `<categoria>: <mensagem>` (`nao_encontrado`, `validacao`, `conflito`, `sem_permissao`,
`nao_autenticado`, `indisponivel`); entre os códigos de conflito estão `duplicate_repository`,
`duplicate_alias`, `last_repository`, `repository_unlink_blocked` (com `blockers`) e `repository_unlinked`, e
sem acesso a algum repositório o despacho/criação recusa com `sem_permissao` (`repo_access_denied` com
`repositories`). Listas são paginadas (`limit`,
`offset`, `next_offset`) e textos longos vêm cortados em 20.000 caracteres. `archive_epic`, `delete_agent`,
`delete_card` e `discard_idea` exigem `confirm=true`. Nenhuma resposta traz o token do runner.

#### Códigos de erro multi-repositório (`backend/app/services/errors.py`)

| Código | HTTP | Classe |
| --- | --- | --- |
| `already_cloned` | 409 | `AlreadyClonedError` |
| `clone_active_jobs` | 409 | `CloneActiveJobsError` |
| `clone_delete_failed` | 502 | `CloneDeleteFailedError` |
| `clone_delete_in_progress` | 409 | `CloneDeleteInProgressError` |
| `clone_delete_timeout` | 504 | `CloneDeleteTimeoutError` |
| `clone_git_pending` | 409 | `CloneGitPendingError` |
| `clone_in_progress` | 409 | `CloneInProgressError` |
| `clone_not_found` | 409 | `CloneNotFoundError` |
| `duplicate_alias` | 409 | `DuplicateAliasError` |
| `duplicate_repository` | 409 | `DuplicateRepositoryError` |
| `issue_repository_mismatch` | 422 | `IssueRepositoryMismatchError` |
| `last_repository` | 409 | `LastRepositoryError` |
| `no_affected_repositories` | 409 | `NoAffectedRepositoriesError` |
| `repo_access_denied` | 403 | `RepoAccessDeniedError` |
| `repo_already_exists` | 409 | `RepoAlreadyExistsError` |
| `repository_required` | 422 | `RepositoryRequiredError` |
| `repository_unlink_blocked` | 409 | `RepositoryUnlinkBlockedError` |
| `repository_unlinked` | 409 | `RepositoryUnlinkedError` |

Indicadores operacionais multi-repositório estão disponíveis em `GET /api/v1/operations/multi-repo?days=N`
(aberto a usuários autenticados, `days` entre 1 e 365).

**Fora da v1**: excluir épico ou projeto, desarquivar épico (o arquivamento é permanente), gerar ou revogar
o token do runner e editar a lista de administradores — use a interface web.

API dos tokens: `GET /api/v1/tokens`, `POST /api/v1/tokens` e `DELETE /api/v1/tokens/{id}` (só com a sessão
da interface). Decisão registrada em
[`specs/010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md`](specs/010-agentic-dev-mcp-server/adr-0007-personal-access-tokens.md);
o endpoint remoto, em
[`specs/011-remote-mcp-endpoint/adr-0008-remote-mcp-endpoint.md`](specs/011-remote-mcp-endpoint/adr-0008-remote-mcp-endpoint.md)
(contrato: [`contracts/mcp-http.md`](specs/011-remote-mcp-endpoint/contracts/mcp-http.md)).
Desenvolvimento do servidor: [`mcp-server/README.md`](mcp-server/README.md).

## Deploy

Hospedagem gratuita no Render + Neon (sem servidor para administrar): veja
[`deploy/README.md`](deploy/README.md).

### Atualizando para o catálogo de modelos

A migração `0019` importa cada valor distinto do campo Modelo dos agentes para o catálogo, sem validar nenhum deles.
Até aqui os comandos padrão ignoravam esses valores; com o runner atualizado, eles passam a ir para o Claude em
`--model`, e um identificador antigo ou errado faz a execução falhar (a falha aparece nos logs). Nada na interface
avisa disso, então siga esta ordem:

1. **Implante o backend.** A migração roda sozinha no deploy; em ambiente local, rode `alembic upgrade head`.
2. **Revise a página Modelos** (`/settings/models`, menu do avatar → **Configurações**) logo depois de implantar. Cada
   entrada importada tem o identificador também como título. Corrija os identificadores errados; a alteração vale
   para todos os agentes vinculados. Excluir uma entrada em uso devolve esses agentes ao modelo padrão (quem a usa
   como fallback fica sem fallback). Editar e
   excluir exigem `settings.manage`.
3. **Atualize o runner** e reinicie-o. O protocolo continua na versão 7, então o runner antigo não é recusado: ele
   segue rodando sem `--model`, sem nenhum aviso, e o modelo dos agentes continua sem efeito.

Com o runner novo, agentes com modelo passam a usá-lo de fato, o que pode mudar custo e qualidade. Agentes sem modelo,
agentes com `command` próprio e templates de `AGENTIC_AGENT_COMMAND` sem `{model_flags}` não mudam. Detalhes na
[nota de release](docs/releases/cadastro-de-modelos.md).

### Atualizando para ações e skills dos agentes

A migração `0063` roda sozinha no deploy (em ambiente local, `alembic upgrade head`) e preenche as ações e as skills dos
agentes de colunas com o uso dos últimos 90 dias. **A atualização do runner é obrigatória:** jobs de card só são
despachados para runners no protocolo 20 (pacote `agentic-runner` 0.14.0); com runner antigo o card fica em `queued`
com o aviso "Runner desatualizado" e roda quando houver um runner atualizado. Discover e épicos seguem aceitando o
protocolo 14. Revise os agentes depois de implantar: quem usava uma ação rara fora da janela precisa marcá-la de novo.
Detalhes na [nota de release](docs/releases/acoes-e-skills-dos-agentes.md).

### Atualizando para o manifesto de contexto

A migração `0068` gera o manifesto de contexto de cada agente a partir da configuração atual de colunas e handoff,
copia os agentes usados com configurações diferentes (sufixo `— <quadro> / <coluna>`, mesmo escopo) e converte todo o
histórico de handoffs, inclusive de cards arquivados. **Ela aborta o deploy se houver card em execução**: drene os
cards, atualize os Runners para o protocolo 23 e ensaie em uma cópia da base antes. Passo a passo no
[runbook da virada](docs/runbooks/virada-manifesto-de-contexto.md).

### Atualizando para saídas estruturadas multi-provedor

A migração `0030` estende Perfis de Provedor (7 provedores, mantendo `Anthropic` nos existentes), Modelos (`harness = "litellm"` e `instructor_mode`) e Configurações (`structured_output_model_id`), sem desconectar runners ativos: o protocolo WebSocket permanece na versão `v9` (sem close `4426`). A normalização via `Instructor`/`LiteLLM` em Discover, Refinamento Técnico e Geração de Cards vale assim que o backend sobe, e a retomada `--resume` somente leitura no Handoff com preservação de `commit_hash` entra em vigor conforme cada máquina atualiza o `agentic-runner`. Detalhes na [nota de release](docs/releases/saidas-estruturadas-instructor.md).

## Protocolo do Runner

O runner abre a conexão (`/ws/runners`) e envia `RUNNER_REGISTER` com o token e `protocol_version: 8`; nenhuma
porta é aberta localmente. Runners de versões anteriores são recusados com close `4426` e a orientação "Runner
desatualizado: atualize o agentic-runner e execute `agentic-runner setup`…" — atualize o runner junto com o backend.
A versão 8 torna o runner **da máquina**: ele se autentica com um token pessoal de escopo `runner` (tokens `read`/`write`
não conectam), informa em `repos` os repositórios (`owner/repo`) da pasta raiz e atualiza a lista com `RUNNER_REPOS`;
`RUNNER_REGISTERED`/`RUNNER_CONFIG` perdem o `project_id` e trazem o `max_parallel` da máquina, e os dispatches passam a
levar `project_id` e `repo_url`. Revogar ou expirar o token fecha a conexão com `1008` ("Token revogado").
`RUNNER_DRAINING` (runner → nuvem, sem campos e sem mudar a versão) avisa que o `agentic-runner stop` espera os jobs da
máquina: até a sessão acabar, ela não recebe jobs novos. Na versão 3, um `JOB_DISPATCH` de reinício traz só os passos a partir do agente
reiniciado (com o `step_index` original) e `previous_output`, a resposta do agente anterior que inicia a cadeia. A versão 4
acrescenta os turnos de Discover: `DISCOVER_DISPATCH` (nuvem → runner) e `DISCOVER_FINISHED` (runner → nuvem), `LOG_STREAM`
com `idea_id` e `JOB_CANCEL` com `task_id` opcional (ADR-0012). `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` levam o campo
opcional `usage` (tokens, custo estimado e consumo por modelo; ADR-0013). Com vários quadros (ADR-0016), `JOB_DISPATCH`
traz em `column` a chave da coluna no quadro do card e os campos opcionais `column_name` e `board_name`. A versão 5 traz o
handoff entre colunas (ADR-0017): `JOB_DISPATCH` ganha `produce_handoff` e `handoff`, e o último `AGENT_RUN_FINISHED` de
uma coluna produtora leva o bloco `<handoff>` extraído e validado. A versão 6 roda os jobs em worktrees isoladas
(ADR-0018): `RUNNER_REGISTERED` traz `max_parallel`, `RUNNER_CONFIG` o reenvia quando muda, `WORKTREE_SYNC` (na conexão)
e `WORKTREE_RELEASE` removem as worktrees encerradas e `JOB_DISPATCH` ganha `setup_command`. A versão 7 (ADR-0019) troca
as fases pelos épicos: saem `STAGE_DISPATCH`/`STAGE_FINISHED`; entram `EPIC_DISPATCH` (ações `prepare`, `update_adrs`,
`generate_cards`, `finalize_pr` e `check_pr`) e `EPIC_FINISHED`; `JOB_DISPATCH` ganha `epic` e a ação
`merge_pull_request`, com `base_branch` na feature branch do épico; `JOB_FINISHED` ganha `error_code`, `pr_url` e
`pr_merged`; `DISCOVER_DISPATCH` ganha `conversation_kind` e `context` (conversa técnica). A versão 18 (épico a3d8de89, D8) acrescenta a `DISCOVER_DISPATCH` o campo opcional `idea_context`, com os arquivos e links de uma ideia de produto, que o runner coloca no prompt de toda sessão nova, e eleva o limite das mensagens da nuvem para 8 MiB; uma ideia com contexto só roda em runner v18 (`runner_outdated`). A versão 19 (épico 3d19367b, D6) acrescenta as referências do handoff (`handoff.refs` e `handoff_chars` em `AGENT_RUN_FINISHED`, `handoff_system_refs` em `JOB_FINISHED`) e eleva o mínimo de registro para 19 (close `4426`). A versão 20 (épico 1cc2aba3, D5, D8) acrescenta ao `StepSpec` dos jobs de card `restricted`, `actions` e `denied_actions`, e jobs de card só vão para runners no protocolo 20 ou superior (o mínimo de registro continua 19, sem close `4426`); com runner antigo o card fica na fila com o aviso de runner desatualizado. A versão 21 (épico 3d2480e6, D3) é aditiva e acrescenta `write_adrs`, `adr_comment`, `adr_comment_id` e `pr_url` (em `comment_adrs`) a `EPIC_DISPATCH`, `adr_comment_status`, `adr_comment_error`, `adr_comment_id` e `adr_comment_url` a `EPIC_FINISHED` e a ação `comment_adrs` a `EpicAction` para publicar/atualizar o comentário único de ADRs no PR de feature quando `write_adrs` está desligado; o mínimo continua 19 e projetos com `write_adrs = true` não precisam atualizar o runner. A versão 22 (épico 3d2a411e, D2, D6) acrescenta fallback automático a `DISCOVER_DISPATCH` (`step.fallback`, com `agent_env` enviado apenas a runners `>= 22`) e `fallback`/`primary_attempt` opcionais em `DISCOVER_FINISHED` (runners `v19`/`v20`/`v21` continuam rodando turnos saudáveis e gravam `outdated_runner` em falha elegível), além dos endpoints REST dedicados `GET /api/v1/ideas/{idea_id}/turn-fallbacks`, `GET /api/v1/ideas/{idea_id}/turns/{turn_id}/fallback-logs`, `GET /api/v1/projects/{project_id}/epics/{epic_id}/card-generation-run` e `GET /api/v1/projects/{project_id}/epics/{epic_id}/runs/{run_id}/fallback-logs` (sem alterar `GET /ideas/{id}`, `GET /epics/{id}`, o Relatório do épico nem o MCP). Mensagens: `JOB_DISPATCH`,
`JOB_CANCEL`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH`, `WORKTREE_SYNC`, `WORKTREE_RELEASE` (nuvem → runner); `HEARTBEAT`,
`LOG_STREAM`, `AGENT_RUN_STARTED`, `AGENT_RUN_FINISHED`, `JOB_FINISHED`, `EPIC_FINISHED`, `DISCOVER_FINISHED` (runner →
nuvem). A versão 9 (épico 3a00a718, D5) traz o clone pelas propriedades do projeto: `CLONE_REQUEST` (nuvem → runner, sem
credenciais), `CLONE_PROGRESS`, `CLONE_RESULT` e `REPO_STATS` (runner → nuvem); runners v8 recebem a orientação de
atualizar e são fechados com `4426`
([`specs/033-clone-from-project-settings/contracts/runner-protocol.md`](specs/033-clone-from-project-settings/contracts/runner-protocol.md)). A versão 14 traz o veredito do agente: `AGENT_RUN_FINISHED` passa a levar `outcome` (`success`/`error`) e `outcome_reason`, e o mínimo aceito (`MIN_RUNNER_PROTOCOL_VERSION`) sobe de 9 para 14 — runners abaixo disso são recusados no registro com close `4426` e a mensagem "Runner desatualizado: o servidor exige o protocolo 14. Atualize o agentic-runner e execute `agentic-runner setup`…". Atualize o runner junto com o backend (pacote `agentic-runner` 0.7.0). Detalhes em
[`specs/029-epics-replace-deliveries/contracts/runner-protocol.md`](specs/029-epics-replace-deliveries/contracts/runner-protocol.md),
[`specs/028-runner-worktree-jobs/contracts/runner-protocol.md`](specs/028-runner-worktree-jobs/contracts/runner-protocol.md) e em
[`specs/002-agent-catalog/contracts/ws-protocol.md`](specs/002-agent-catalog/contracts/ws-protocol.md). Sem mensagens por 30s o runner é considerado desconectado e
os cards em execução ficam `runner_disconnected` (retentáveis). A versão 23 (épico 04edd5a0, D5) entrega o contexto por passo: o
backend renderiza o contexto (`JOB_DISPATCH.context_text` no primeiro passo, `STEP_CONTEXT` nos seguintes), grava o handoff ao
concluir cada agente (`AGENT_RUN_FINISHED` com `agent_run_id`, `handoff` e `handoff_system_refs`) e, se o handoff for inválido,
encerra o job com `JOB_CANCEL(reason=HANDOFF_INVALID)`; o Runner espera até 10 minutos pelo contexto de cada passo e reenvia o
`AGENT_RUN_FINISHED` sem resposta após reconectar. `JOB_DISPATCH` e `STEP_CONTEXT` também carregam `platform_notices`
(`[{kind: merge_conflict, text}]`), que o Runner injeta na parte de instruções do prompt, fora do texto de contexto registrado.
Jobs de card exigem o protocolo 23. Navegadores assinam `/ws/clients?project_id=…`.

## Testes

```bash
cd backend && uv run pytest && uv run mypy app      # SQLite por padrão
AGENTIC_TEST_DATABASE_URL=postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_test uv run pytest
cd runner && uv run pytest && uv run mypy agentic_runner
cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests
cd frontend && npm test && npm run typecheck
```

O pytest do backend roda em paralelo (pytest-xdist, `-n auto`) com no máximo 4 workers, porque cada worker é um
processo do app com cerca de 450 MB. Para usar outro número, rode `PYTEST_XDIST_AUTO_NUM_WORKERS=8 uv run pytest` ou
`uv run pytest -n 2`; `-n 0` roda tudo num processo só.
