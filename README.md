# Agentic Dev

Gerenciador de processos de desenvolvimento agêntico: projetos vinculados ao GitHub, entregas multifásicas
com fases configuráveis por projeto (padrão: Discovery → Estudos Técnicos → Decisões Técnicas → Lista de
Tarefas → Execução), pipelines configuráveis de
agentes por fase/coluna e um Kanban reativo cujas colunas disparam agentes num **Local Runner** conectado por
WebSocket reverso.

| Diretório   | Stack                                                        |
| ----------- | ------------------------------------------------------------ |
| `backend/`  | FastAPI, SQLAlchemy 2.0 async, Alembic, PostgreSQL 16        |
| `runner/`   | CLI Python (Typer + websockets + rich)                       |
| `frontend/` | React 19 + TypeScript + Styled Components + `@dnd-kit`       |
| `mcp-server/` | Servidor MCP (SDK `mcp` + `httpx`): local por stdio e servido pelo backend em `/mcp`, ver [Servidor MCP](#servidor-mcp) |

Especificações: [`specs/001-core-platform/`](specs/001-core-platform/),
[`specs/002-agent-catalog/`](specs/002-agent-catalog/) (catálogo de agentes e execuções sem escrita),
[`specs/003-write-agent-permissions/`](specs/003-write-agent-permissions/) e
[`specs/004-archive-delete-deliveries/`](specs/004-archive-delete-deliveries/) (arquivo e exclusão de entregas) e
[`specs/007-editable-delivery-phases/`](specs/007-editable-delivery-phases/) (fases editáveis e arquivo permanente) e
[`specs/010-agentic-dev-mcp-server/`](specs/010-agentic-dev-mcp-server/) (servidor MCP e tokens de acesso).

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

Crie um projeto na UI, copie o token exibido (aba **Runner**) e, no clone local do repositório:

```bash
cd runner && uv sync
uv run agentic-runner start --token <TOKEN> --server-url ws://localhost:8000 --repo /caminho/do/clone
```

## Fases da entrega

Cada projeto tem sua própria lista de fases, editada em **Propriedades → Pipelines → Fases da entrega**: adicionar,
renomear e remover fases, salvando a lista inteira de uma vez.

- **Lista de Tarefas** (gera os cards) e **Execução** (Kanban) são fixas no fim: podem ser renomeadas, mas não
  removidas nem movidas. Fases novas entram antes delas; as existentes mantêm a ordem.
- De 2 a 12 fases, nomes de 1 a 60 caracteres, sem repetir (ignorando maiúsculas).
- **Bloqueio**: só dá para editar sem entregas ativas. Arquive ou exclua as entregas para liberar. Configurar
  os agentes de cada fase continua livre.
- Remover uma fase apaga só o pipeline dela; os agentes continuam no catálogo e o histórico das entregas
  arquivadas é preservado.
- Se outra pessoa salvar enquanto você edita, a tela avisa e oferece recarregar, sem perder o rascunho.

## Discover: da ideia à Entrega

A aba **Discover** do projeto transforma uma ideia numa Entrega por meio de uma conversa de refinamento
(grilling) com um agente rodando no runner local.

- Descreva a ideia e clique em **Iniciar refinamento**. O chat abre com "Pensando…" enquanto o agente
  trabalha, e **Interromper** cancela o turno.
- Quando precisa de uma decisão sua, o agente envia **perguntas estruturadas**: 2 a 4 opções, a recomendada
  marcada, seleção única ou múltipla e um campo "Outro". Enquanto houver perguntas pendentes, o campo de
  texto livre fica bloqueado.
- A conversa fica salva e pode ser retomada pela lista de ideias, mesmo de outra máquina: o runner retoma a
  sessão do agente (`--resume`) e, se ela não existir mais localmente, reenvia o histórico salvo.
- **Fechar ideia** pede ao agente um PRD (Problema, Objetivos, Usuários, Escopo, Requisitos, Critérios de
  aceite, Decisões e Questões em aberto). Você revisa e edita título, objetivo e PRD, ou volta ao chat. Ao
  confirmar, nasce uma Entrega com o PRD como rascunho da primeira fase, e a ideia fica **Fechada**, com o
  chat somente leitura e links nos dois sentidos. Ideias também podem ser **Descartadas**.
- O agente é o vinculado em **Pipelines → Discover**. Cada projeto recebe um agente "Discover" padrão, que
  pode ser editado. Ele precisa ser somente leitura e não pode ter comando próprio.
- O agente lê o código numa git worktree dedicada (`<data-dir>/worktrees/<projeto>/discover`, com
  `--data-dir` padrão `~/.agentic-runner`). Essa worktree fica em checkout destacado do branch padrão e é
  atualizada antes de cada turno. Assim, os turnos não esperam nem interferem nos cards em execução.
- Sem runner online, os envios ficam bloqueados (não há fila). Pelo MCP, use `create_idea`,
  `send_idea_message`, `answer_idea_questions`, `close_idea` e `confirm_idea`, consultando `get_idea` até
  `active_turn` ficar nulo.

## Quadros Kanban

Um projeto pode ter vários quadros Kanban, cada um com suas colunas e os agentes de cada coluna — por exemplo,
um quadro de movimentação manual e outro para um fluxo executado por speckit. Eles ficam em
**Propriedades → Quadros Kanban**:

- **Novo quadro**: nome (único no projeto), prefixo e descrição. O prefixo (2 a 10 letras, sugerido a partir do
  nome e imutável) forma a chave legível dos cards, como `SPEC-7`, numerada por quadro e nunca reaproveitada.
  O quadro nasce com as 6 colunas padrão, sem agentes, e com o avanço automático das configurações globais.
- **Edição do quadro** (`/projects/<id>/settings/boards/<PREFIXO>`): título e descrição salvos ao sair do campo,
  **Tornar padrão** e **Excluir quadro** (só um quadro não padrão e sem cards ativos; os arquivados vão junto).
  As colunas usam os mesmos cards das fases: renomear, descrever, reordenar, adicionar (até 12), escolher os
  agentes e ligar o avanço automático, tudo salvo na hora. **Backlog** e a coluna final (**Production**) são
  fixas; a coluna final arquiva o card ao concluir. Uma coluna com cards ativos não pode ser removida.
- **Kanban**: o seletor no topo troca o quadro exibido, guardado na URL (`?board=SPEC`; sem a query, o quadro
  padrão). Um prefixo desconhecido cai no padrão com um aviso.
- **Entregas** usam sempre o quadro padrão: ao concluir a Lista de Tarefas, a interface confirma em qual quadro
  os cards serão criados. Cards vinculados a uma entrega só existem no quadro padrão.

Decisão registrada em
[`specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md`](specs/026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md).

## Cards avulsos

Além dos cards gerados pela Lista de Tarefas, dá para criar cards direto no Kanban com **+ Novo card**:
título, descrição e, no quadro padrão, opcionalmente uma entrega ativa (padrão **Nenhuma**, o card avulso). O card
nasce no fim do Backlog do quadro exibido e percorre as colunas com os mesmos agentes, branch e avanço automático dos cards de entrega.

- No Kanban, cards vinculados mostram um ícone com o nome da entrega no tooltip; avulsos não têm ícone.
- Enquanto está no Backlog, sem agente executando ou em fila, qualquer card pode ser **editado** (título,
  descrição, vincular, trocar ou remover a entrega) e **excluído**. A exclusão é definitiva e apaga também as
  execuções e os logs.
- Arquivar ou excluir uma entrega afeta só os cards vinculados a ela naquele momento.
- Avulsos já implantados saem do quadro e podem ser consultados pela API (`GET …/board?standalone=true&include_archived=true`)
  ou pelo MCP (`get_kanban_board`).

Decisão registrada em
[`specs/014-standalone-cards/adr-0010-standalone-cards.md`](specs/014-standalone-cards/adr-0010-standalone-cards.md).

## Agentes e pipelines

Os agentes são cadastrados uma vez por projeto na aba **Agentes** (nome, descrição, modelo, prompt, skills) e
selecionados nos pipelines de cada fase (**Propriedades → Pipelines**) e de cada coluna de cada quadro
(**Propriedades → Quadros Kanban**). Em cada passo dá para ligar
"usar resposta do passo anterior", que passa a resposta final do agente anterior para o próximo.

Cada execução devolve ao app a **resposta final** do agente, as skills chamadas e eventuais avisos (detalhe do
card → **Respostas**, ou "Respostas dos agentes desta fase" na entrega).

**Escrita no repositório:** por padrão um agente **não pode gravar** no repositório. O runner bloqueia as
ferramentas de edição do agente e, ao final, desfaz qualquer arquivo criado, alterado ou apagado (inclusive
commits e trocas de branch), preservando alterações que você já tinha antes. Ligue **Pode gravar no
repositório** só para agentes que implementam código (ex.: coluna Doing). Caminhos ignorados pelo
`.gitignore` ficam fora dessa proteção. A proteção vale para a worktree do job (veja
[Execução em paralelo e worktrees](#execução-em-paralelo-e-worktrees)), nunca para o seu clone.

Por padrão cada agente é executado com
`claude -p --output-format stream-json --verbose {tool_flags} -- <prompt>`; troque com `--agent-command`
(placeholders `{prompt}`, `{model}`, `{name}` e `{tool_flags}`, já com escape de shell) ou defina um comando
fixo no agente (seção **Avançado**, ex.: `make test`) — nesse caso a saída inteira é a resposta, sem
nenhuma flag de permissão. O que `{tool_flags}` concede em cada tipo de agente:

| Agente | Permissões |
|--------|------------|
| Sem escrita | Bloqueia `Edit`, `Write` e `NotebookEdit` (o guard desfaz o resto). |
| Com escrita | Aceita edições dentro do repositório (`--permission-mode acceptEdits`) e libera qualquer comando shell (`--allowedTools Bash`), inclusive `git push` e `* publish`. |

Agentes com escrita rodam com `--setting-sources project,local`, ou seja, ignoram hooks, permissões e
plugins das suas configurações de usuário do Claude Code (`~/.claude`). As do projeto continuam valendo.
Toda ação negada aparece na execução como aviso; num agente **com** escrita ela também faz o passo
falhar, para que a fase ou o card não avance sem o trabalho feito. Se você depende das suas configurações
pessoais, use um `--agent-command` sem `{tool_flags}` e cuide das permissões nele. A coluna
**Review** garante um Pull Request via `gh` antes dos agentes.

### Reiniciar ou parar um agente do card

O detalhe do card mostra os agentes da coluna atual, na ordem da cadeia, com o status da execução mais
recente de cada um. Cada agente tem no máximo um ícone:

- **Parar agente** (■) no agente em execução: interrompe o agente e o restante da cadeia; o card fica
  `cancelled` e os agentes seguintes, "Não executado".
- **Reiniciar agente** (↺) num agente parado, com falha ou concluído, desde que todos os anteriores tenham
  concluído com sucesso: cria uma nova execução que começa nele, recebe a resposta do agente anterior
  (se o passo usa "resposta do passo anterior"), segue com os próximos e aplica as ações e o avanço
  automático da coluna, como no fluxo normal. Os agentes anteriores não rodam de novo, o histórico anterior
  fica intacto e a configuração usada é a **atual** do catálogo (dá para parar, ajustar o prompt e reiniciar).

Sem runner online, o reinício fica na fila e retoma a partir do agente escolhido quando o runner conectar;
se a cadeia da coluna mudou enquanto esperava, o card vai para `failed` explicando o motivo. "Tentar
novamente" continua rodando a cadeia inteira. Pelo MCP: `get_card_chain`, `restart_card_agent` e
`stop_card_agent`, com as mesmas regras. Requer runner com protocolo 3 ou superior (veja [Protocolo do Runner](#protocolo-do-runner)).
Decisão registrada em
[`specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md`](specs/016-agent-run-retry-stop/adr-0011-agent-step-restart.md).

### Handoff entre colunas

Em **Propriedades → Quadros Kanban**, cada coluna pode **produzir** e/ou **consumir** handoff (tudo vem
desligado). Numa coluna produtora, o último agente recebe a instrução de terminar com um bloco
`<handoff>{"summary", "decisions", "pending", "risks"}</handoff>`. Se o bloco faltar ou for inválido, a coluna
falha; se a cadeia terminar com sucesso, uma nova versão do handoff é gravada no card. Uma coluna consumidora
entrega ao seu **primeiro** agente a versão mais recente da última outra coluna que produziu; sem nenhuma, o
card fica `failed` ("Handoff indisponível") e nenhum job é enviado. A aba **Handoff** do card mostra as versões
e permite editar ou criar uma (gera uma versão humana, só com o card parado). Ao ligar o consumo na Review, a
tela oferece o agente **PR writer**, que reescreve o corpo do PR a partir do handoff. Pelo MCP:
`get_card_handoff` e `update_card_handoff`. Requer runner com protocolo 5. Decisão registrada em
[`specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`](specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md).

### Execução em paralelo e worktrees

O clone passado em `--repo` serve **só de origem**: nenhum job troca o branch dele nem grava arquivos nele. Cada
card roda numa git worktree própria em `<data-dir>/worktrees/<projeto>/cards/<card>` (no branch do card,
reaproveitada em todas as colunas de qualquer quadro), e cada entrega roda as fases em
`<data-dir>/worktrees/<projeto>/deliveries/<entrega>`, em detached HEAD de `origin/<branch padrão>`, atualizada
antes de cada fase sem descartar os arquivos gerados. O caminho aparece na primeira linha do log do job. Se o
branch do card estiver em checkout no seu clone, o runner desanexa o clone (detached HEAD) quando ele está
limpo e avisa no log; com mudanças pendentes, o job falha explicando o que fazer.

Em **Propriedades → Geral → Execução no runner**:

- **Jobs em paralelo por runner** (1 a 8, padrão 2): quantos cards e fases cada runner executa ao mesmo
  tempo. Mudar o valor vale na hora, sem reiniciar o runner. Turnos do Discover não ocupam vaga.
- **Comando de setup da cópia de trabalho** (opcional): roda dentro de cada worktree nova, antes dos agentes,
  com a saída no log (ex.: `npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .`). Recebe `AGENTIC_WORKTREE` e
  `AGENTIC_ORIGIN_REPO`, tem limite de 30 minutos e roda de novo quando o comando muda. Se falhar, o job falha
  sem rodar agentes e o setup é refeito na próxima tentativa.

Sem vaga, cards (de todos os quadros) e fases ficam **Aguardando vaga (Nº)**, numa fila única do projeto por
ordem de chegada, e começam sozinhos quando uma vaga libera. O card que avança por auto-avanço usa a vaga que
acabou de liberar. **Aguardando runner** continua significando que não há runner online. As worktrees são
removidas quando o card é arquivado ou excluído e quando a entrega é arquivada ou excluída (o branch local
fica); cancelar um job mantém a worktree para o *Tentar novamente*. Ao conectar, o runner remove as que
sobraram enquanto estava desligado. Requer runner com protocolo 6 (`cd runner && uv sync`). Decisão registrada
em [`specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`](specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md).

## Consumo do Claude

A aba **Consumo** das **Propriedades** do projeto (`/projects/<id>/settings/usage`) mostra os tokens e o custo
estimado das execuções do Claude feitas pelo runner naquele projeto: passos de agente em cards e fases de
entrega, e turnos do Discover. O consumo é sempre do projeto aberto, sem filtro de projeto. Os filtros
(período, agente, origem e status) ficam na URL e as datas seguem o fuso do navegador. Links antigos para
`/usage` redirecionam para essa aba (do projeto do link ou do último usado). A aba traz:

- **Cartões**: custo estimado, tokens (input, output, cache read e cache write), número de runs e custo médio por run.
- **Gráfico**: custo ou tokens por dia (por semana ou mês em períodos maiores), empilhado pelos 5 agentes que mais gastaram.
- **Tabela por agente**: "Agente · Projeto", com o custo médio de cada versão do agente.
- **Quebra por modelo**: o modelo que de fato rodou.

O detalhe do card mostra o consumo de cada run e o total do card.

O custo é o `total_cost_usd` que o próprio Claude Code calcula com **preços de API**. Em assinatura Pro/Max
ele não é o valor cobrado, por isso aparece sempre como **custo estimado**. Uma run interrompida antes do
fim registra os tokens consumidos até ali, sem custo ("consumo parcial"). Agentes com comando customizado, ou
runners anteriores a esta versão, aparecem como "sem dados de uso". Só execuções a partir desta versão entram
na conta. Excluir um projeto apaga o consumo dele; excluir um agente mantém o consumo, com o nome que o agente
tinha. Decisão registrada em
[`specs/020-claude-usage-dashboard/adr-0013-usage-records.md`](specs/020-claude-usage-dashboard/adr-0013-usage-records.md).

## Navegação e URLs

A navbar traz o seletor de projeto (os 5 últimos acessados e **Visualizar todos**, com busca por nome),
o botão **Novo projeto** e o status do runner, que leva à configuração dele. A sidebar lista as seções
do projeto e pode ser recolhida; **Propriedades** abre uma sidebar própria (Voltar ao dashboard, Geral, Consumo,
Pipelines e Quadros Kanban). Cada página tem endereço próprio:

| Endereço | Página |
|----------|--------|
| `/projects/<id>/board` · `?board=<PREFIXO>` | Kanban do quadro padrão, ou do quadro indicado |
| `/projects/<id>/deliveries` · `/deliveries/archive` | Entregas: abas Ativas e Arquivo |
| `/projects/<id>/agents` | Agentes |
| `/projects/<id>/runner` | Configuração do runner |
| `/projects/<id>/settings` · `/settings/usage` | Propriedades: Geral (nome e descrição editáveis; repositório somente leitura) e Consumo do Claude |
| `/projects/<id>/settings/pipelines` · `/pipelines/discover` | Propriedades: Pipelines, abas Fases da entrega e Discover |
| `/projects/<id>/settings/boards` · `/boards/<PREFIXO>` | Propriedades: Quadros Kanban e a edição de um quadro |

As configurações da conta ficam numa área própria, aberta por **Configurações** no menu do avatar. Ela tem
sidebar própria, cujo primeiro item, **Voltar ao dashboard**, volta ao Kanban do projeto selecionado. A navbar
continua mostrando o último projeto usado, com o status do runner e da conexão em tempo real; trocar de
projeto ali não sai das configurações.

| Endereço | Página |
|----------|--------|
| `/settings/globals` | Configurações globais: nome da instância e avanço automático padrão de novos projetos (`/settings` abre esta) |
| `/settings/tokens` | Tokens de acesso pessoais (servidor MCP) |
| `/settings/users` | Usuários e auditoria (administradores) |

`/` abre o projeto usado por último. Os projetos recentes e o estado da sidebar ficam no navegador, por
usuário. Quando o backend serve o frontend (`AGENTIC_STATIC_DIR`), qualquer endereço de página devolve o
`index.html`, então recarregar ou abrir um link direto funciona; arquivos e rotas da API que não existem
continuam respondendo 404.

## Arquivo e exclusão de entregas

- **Arquivar**: qualquer usuário, no cabeçalho da entrega, informando um motivo. A entrega sai da aba
  **Ativas** e do quadro, vai para a aba **Arquivo** e fica somente leitura. Não é possível arquivar
  enquanto houver agentes em execução ou cards aguardando runner.
- **Arquivar é permanente**: nenhum usuário, nem administrador, pode desarquivar
  (`POST …/unarchive` responde `409 delivery_archive_permanent`). Desarquivamentos antigos continuam no histórico.
- **Relatório**: abrir uma entrega no Arquivo mostra uma página única com o motivo, as etapas, o
  resumo das execuções, o resultado da última execução de cada agente e as tarefas. Use **Imprimir**
  para gerar um PDF pelo navegador.
- **Registro de auditoria**: ao arquivar, o relatório completo é gravado na mesma transação em
  `deliveries.report_snapshot` (JSON com `schema_version`, `generated_at`, `backfilled` e `report`). O relatório
  de uma entrega arquivada vem desse registro, então mudanças posteriores em fases, agentes ou projeto não o
  alteram. O registro nunca é reescrito e só some com a exclusão da entrega. Entregas arquivadas antes dessa
  funcionalidade recebem o registro ao subir o servidor, marcado com `backfilled: true`.
- **Excluir**: só administradores. Pede o título como confirmação e apaga a entrega com etapas,
  tarefas, execuções, logs e o registro de auditoria. Só fica um registro de quem excluiu e quando
  (`delivery_deletions`).

Quem é administrador vem do cadastro de usuários (próxima seção). A UI consulta `GET /api/v1/me` e mostra as
ações conforme as permissões (`delivery.delete`, `settings.manage`, `users.manage`).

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
- Ao criar um projeto, o repositório é escolhido numa lista dos repositórios que você acessa nas instalações
  do App. Ao abrir um projeto cujo repositório você não acessa, aparece um aviso (o projeto continua usável).

Variáveis obrigatórias (o backend não sobe sem elas):

| Variável | Uso |
|----------|-----|
| `AGENTIC_PUBLIC_URL` | Endereço público da instância; em dev, `http://localhost:5173` (o Vite repassa `/api` e `/ws` ao backend). |
| `AGENTIC_ROOT_ADMIN_EMAIL` | Email do primeiro administrador. |
| `AGENTIC_GITHUB_CLIENT_ID`, `AGENTIC_GITHUB_CLIENT_SECRET`, `AGENTIC_GITHUB_APP_SLUG` | O GitHub App do login. |
| `AGENTIC_TOKEN_ENCRYPTION_KEY` | Chave Fernet que cifra os tokens do GitHub guardados. |

Como criar os Apps (um de produção, outro de desenvolvimento local) e validar tudo:
[`specs/012-github-login/quickstart.md`](specs/012-github-login/quickstart.md).

## Configurações globais

**Configurações globais** fica em `/settings/globals` (menu do avatar → **Configurações**). Todos veem os valores;
só quem tem `settings.manage` (administradores) altera, descarta ou restaura os padrões.

- **Nome da instância** (1 a 60 caracteres): aparece na marca da navbar e no fim do título das abas.
  Enquanto nenhum nome for salvo, vale `AGENTIC_APP_NAME` (padrão `Agentic Dev Control Plane`); o nome
  salvo prevalece sobre a variável. Para manter o nome curto antigo, use `AGENTIC_APP_NAME="Agentic Dev"`.
- **Avanço automático padrão** (Backlog, To Do, Doing, Review e Staging): copiado para as colunas de cada
  quadro criado depois, inclusive o quadro inicial de novos projetos. Quadros existentes não mudam.
- **Restaurar padrões**: pede confirmação, volta o nome a seguir `AGENTIC_APP_NAME` e desliga todas as colunas.

API: `GET /api/v1/settings`, `PUT /api/v1/settings` e `POST /api/v1/settings/reset` (as duas últimas
respondem `403` sem `settings.manage`). Decisão registrada em
[`specs/009-global-app-settings/adr-0006-global-app-settings.md`](specs/009-global-app-settings/adr-0006-global-app-settings.md).

## Servidor MCP

O `agentic-mcp` deixa assistentes de IA compatíveis com MCP (Claude Code, Claude Desktop, Cursor…) consultarem e
conduzirem o Agentic Dev em nome de um usuário. Há duas formas de conectar, com as mesmas 36 operações:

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

**Operações (42).** Leitura: `get_current_user`, `list_projects`, `get_project`, `list_deliveries` (ativas ou
arquivadas), `get_delivery`, `get_delivery_report`, `list_phase_runs`, `get_kanban_board`,
`list_delivery_cards`, `get_card`, `list_card_runs`, `get_card_chain`, `get_card_logs`, `list_agents`, `get_agent`,
`get_pipeline`, `get_phases`, `get_global_settings`, `list_boards`. Entregas: `create_delivery`, `update_phase_content`,
`approve_phase`, `advance_delivery`, `run_phase_pipeline`, `archive_delivery`. Kanban: `create_card` (avulso
ou numa entrega ativa), `update_card`, `delete_card`, `move_card`, `retry_card`, `cancel_card`, `archive_card`, `restart_card_agent`, `stop_card_agent` (reexecutar ou parar
um agente específico da cadeia do card). As operações de Kanban aceitam `board_id` (UUID ou prefixo, ex.:
`SPEC`; omitido, o quadro padrão) e `card_id` como UUID ou chave legível (`SPEC-7`, com `project_id`).
Configuração: `create_project`, `update_project`,
`create_agent`, `update_agent`, `delete_agent`, `set_pipeline`, `set_column_auto_advance`, `update_phases`.

As regras são as da interface (aprovar antes de avançar, fases bloqueadas com entregas ativas, runner
offline…), e as recusas chegam ao assistente como `<categoria>: <mensagem>` (`nao_encontrado`, `validacao`,
`conflito`, `sem_permissao`, `nao_autenticado`, `indisponivel`). Listas são paginadas (`limit`, `offset`,
`next_offset`) e textos longos vêm cortados em 20.000 caracteres. `archive_delivery`, `delete_agent` e
`delete_card` exigem `confirm=true`. Nenhuma resposta traz o token do runner.

**Fora da v1**: excluir entrega ou projeto, desarquivar entrega (o arquivamento é permanente), gerar ou revogar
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

## Protocolo do Runner

O runner abre a conexão (`/ws/runners`) e envia `RUNNER_REGISTER` com o token e `protocol_version: 6`; nenhuma
porta é aberta localmente. Runners de versões anteriores são recusados ("Runner outdated") — atualize o runner
junto com o backend. Na versão 3, um `JOB_DISPATCH` de reinício traz só os passos a partir do agente
reiniciado (com o `step_index` original) e `previous_output`, a resposta do agente anterior que inicia a cadeia. A versão 4
acrescenta os turnos de Discover: `DISCOVER_DISPATCH` (nuvem → runner) e `DISCOVER_FINISHED` (runner → nuvem), `LOG_STREAM`
com `idea_id` e `JOB_CANCEL` com `task_id` opcional (ADR-0012). Mensagens: `JOB_DISPATCH`, `JOB_CANCEL`, `STAGE_DISPATCH`,
`DISCOVER_DISPATCH` (nuvem → runner); `HEARTBEAT`, `LOG_STREAM`, `AGENT_RUN_STARTED`, `AGENT_RUN_FINISHED`, `JOB_FINISHED`,
`STAGE_FINISHED`, `DISCOVER_FINISHED` (runner → nuvem). `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` levam o campo
opcional `usage` (tokens, custo estimado e consumo por modelo; ADR-0013): é aditivo, então a versão continua 4. Com vários
quadros (ADR-0016), `JOB_DISPATCH` traz em `column` a chave da coluna no quadro do card (ex.: `c_1a2b3c4d` em colunas
criadas pelo usuário) e os campos opcionais `column_name` e `board_name`, também aditivos. A versão 5 traz o handoff
entre colunas (ADR-0017): `JOB_DISPATCH` ganha `produce_handoff` e `handoff` (o handoff consumido), e o último
`AGENT_RUN_FINISHED` de uma coluna produtora leva o bloco `<handoff>` extraído e validado. A versão 6 roda os jobs em
worktrees isoladas (ADR-0018): `RUNNER_REGISTERED` traz `max_parallel`, `RUNNER_CONFIG` o reenvia quando muda,
`WORKTREE_SYNC` (na conexão) e `WORKTREE_RELEASE` removem as worktrees de cards e entregas encerrados, `JOB_DISPATCH`
ganha `setup_command` e `STAGE_DISPATCH` ganha `base_branch` e `setup_command`. Detalhes em
[`specs/028-runner-worktree-jobs/contracts/runner-protocol.md`](specs/028-runner-worktree-jobs/contracts/runner-protocol.md) e em
[`specs/002-agent-catalog/contracts/ws-protocol.md`](specs/002-agent-catalog/contracts/ws-protocol.md). Sem mensagens por 30s o runner é considerado desconectado e
os cards em execução ficam `runner_disconnected` (retentáveis). Navegadores assinam `/ws/clients?project_id=…`.

## Testes

```bash
cd backend && uv run pytest && uv run mypy app      # SQLite por padrão
AGENTIC_TEST_DATABASE_URL=postgresql+asyncpg://agentic:agentic@localhost:5432/agentic_test uv run pytest
cd runner && uv run pytest && uv run mypy agentic_runner
cd mcp-server && uv run pytest && uv run mypy agentic_mcp tests
cd frontend && npm test && npm run typecheck
```
