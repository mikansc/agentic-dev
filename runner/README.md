# agentic-runner

Runner local do Agentic Dev: roda em segundo plano na sua máquina, abre uma conexão de saída
(`/ws/runners`) com o backend e executa os jobs dos agentes nos clones da pasta raiz (`<raiz>/<repo>`).
Nenhuma porta é aberta localmente. O daemon funciona em macOS e Linux; no Windows os comandos informam que
não há suporte.

O botão **Clonar** das propriedades do projeto pede ao runner que clone o projeto em `<raiz>/<repo>`, com o
`git` e o `gh` da própria máquina (nenhuma credencial vem do servidor). O clone é feito numa pasta oculta
`<raiz>/.agentic-clone-<repo>-<pedido>`, renomeada ao concluir, e não ocupa vaga do limite de jobs. Se
`<raiz>/<repo>` já é o clone, nada é feito; se é outra coisa, o pedido falha sem mexer na pasta.

## Instalação

```bash
cd runner && uv sync
```

Pré-requisitos: [`gh`](https://cli.github.com/) autenticado (`gh auth login`) com push e merge nos
repositórios e, no `PATH`, o CLI do harness usado pelos modelos dos agentes (ver [Harnesses CLI](#harnesses-cli)).
O `setup` não pergunta nada sobre harness.

## Harnesses CLI

O runner executa os agentes pelo CLI do harness escolhido no modelo do catálogo e não guarda credenciais
dele: cada CLI usa o login local da máquina.

| Harness | Executável | Autenticação | Observações |
| --- | --- | --- | --- |
| `claude` (Claude Code) | `claude` | login local do Claude Code; pode receber `ANTHROPIC_BASE_URL` e `ANTHROPIC_AUTH_TOKEN` do modelo/agente | padrão dos agentes sem modelo; único harness ao qual o `--agent-command` se aplica |
| `agy` (Antigravity) | `agy` | login local do Antigravity; não recebe credenciais do servidor | roda com `--sandbox` (somente leitura) ou `--mode accept-edits` (escrita) |
| `codex` (OpenAI Codex) | `codex` | login local do Codex (`codex login`); não recebe credenciais do servidor | roda `codex exec --json` com sandbox `read-only` ou `workspace-write`; ver [Codex](#codex) |

- Os harnesses disponíveis são detectados no `PATH` ao conectar/reconectar e de novo a cada
  **Verificar agora**; a tela de Runners mostra a lista por máquina. Instalar ou remover um CLI não exige
  rodar o `setup` de novo.
- O harness de cada passo vem do modelo do agente. Agentes sem modelo continuam no `claude`
  (retrocompatibilidade), e um passo com `command` próprio executa esse comando sem exigir o binário do
  harness. Modelos exclusivos da plataforma (`litellm`) rodam no backend, não no runner.
- Se o binário do harness não estiver no `PATH` na hora de executar, o job falha logo no início com a
  mensagem `Harness '<id>' não encontrado nesta máquina (executável '<binário>' ausente no PATH)`, sem
  iniciar o processo e sem derrubar o runner.
- As permissões de leitura/escrita da política de comandos são traduzidas para os controles nativos de cada
  CLI; em qualquer execução somente leitura, o runner continua revertendo ao final o que o agente tiver
  alterado no repositório.
- Em coluna que consome handoff, todo agente da cadeia recebe o handoff completo no prompt, com a seção **Referências**
  quando há referências, seja qual for o passo de partida (cadeia inteira, reinício, Play); o corte geral de
  100 000 caracteres vale para a seção.
- Os turnos de Discover e a recuperação de handoff retomam a sessão do próprio CLI (`--resume`). Ao trocar
  o harness no meio de uma conversa, a sessão anterior é descartada e o turno começa com o histórico.

Comando personalizado na inicialização (`--agent-command` / `AGENTIC_AGENT_COMMAND`) vale **somente** para o
`claude`: passos de outros harnesses usam o adaptador do próprio CLI, sem o template do Claude.

### Claude Code

Os agentes do `claude` rodam com `--setting-sources project,local`, ou seja, sem hooks, permissões e plugins das suas
configurações de usuário. Com essa opção o Claude Code também deixa de fora os servidores MCP do **escopo de
usuário**, que é onde o `agentic-dev` costuma estar (`claude mcp add ... -s user`; o passo a passo, com o token, está na
seção do MCP do [README da raiz](../README.md)). Por isso, a cada execução o runner copia **somente** a entrada
`mcpServers["agentic-dev"]` do escopo de usuário do seu `~/.claude.json` (ou de `$CLAUDE_CONFIG_DIR/.claude.json`) para
`<pasta do runner>/claude-mcp.json`, com permissão `0600`, e a passa ao agente por `--mcp-config`. Os valores de
cabeçalho e de `env` dessa entrada são mascarados nos logs.

- Cadastre o `agentic-dev` no escopo de **usuário**. Uma entrada de escopo local vale só para a pasta onde foi criada,
  e os agentes rodam nas worktrees do runner.
- Sem a entrada, o agente roda sem as ferramentas da plataforma; se ele tiver ações selecionadas, o log da execução
  avisa.
- Com um token expirado ou revogado, o servidor não conecta e o agente também fica sem as ferramentas: troque o token
  da entrada (`claude mcp remove agentic-dev -s user` e `claude mcp add ... -s user`).

### Codex

Para usar modelos com `harness="codex"`, faça uma vez na máquina do Runner (o `setup` não pergunta nada sobre isso):

1. **Instale o Codex** (CLI da OpenAI) com `codex` no `PATH`, na versão 0.78.0 ou superior; em versão mais antiga o
   job com escrita falha com um aviso pedindo a atualização, porque a política de comandos depende das regras de
   execução do Codex.
2. **Faça login** com `codex login`. O Runner não guarda nem copia a credencial: ele só aponta para o seu `auth.json`.
3. **Conecte o Codex à plataforma** cadastrando o servidor MCP com o nome `agentic-dev`, de preferência no modo local
   (stdio), por exemplo `codex mcp add agentic-dev --env AGENTIC_MCP_URL=... --env AGENTIC_MCP_TOKEN=... -- uvx ... agentic-mcp`.
   O passo a passo, com o token, está na seção do MCP do [README da raiz](../README.md). Sem essa entrada o agente
   roda, mas sem as ferramentas da plataforma.
4. Use **Verificar agora** na tela de Runners para o `codex` aparecer entre os harnesses da máquina.

**`CODEX_HOME` do Runner.** Para que as suas preferências pessoais não mudem o comportamento dos agentes, cada
execução usa um `CODEX_HOME` próprio, `<pasta do runner>/codex-home`, em vez do `~/.codex` (ou do `$CODEX_HOME`)
que você usa no dia a dia. A cada execução ele é sincronizado e contém apenas:

- `auth.json`: um link simbólico para o seu login;
- `config.toml`: somente a seção `[mcp_servers.agentic-dev]`, copiada da sua configuração pessoal;
- `rules/agentic-dev.rules`: regras `forbidden` da política de comandos, nos agentes com escrita;
- `sessions/`: as sessões das execuções, criadas pelo próprio Codex.

Perfis, instruções, outros servidores MCP, modelo, `approval_policy`, `sandbox_mode` e regras pessoais **são
ignorados**. As configurações de cada execução (aprovação `never`, sandbox, esforço e bloqueios fixos do MCP) vão por
`-c`, sem editar o arquivo. Se você usar o `codex` no terminal, ele continua com o seu `~/.codex`, sem mudança.

## Veredito do agente

Assim como o bloco `<handoff>`, o agente pode terminar a resposta final com um **veredito** num bloco
`<agent_status>{"status":"success"}</agent_status>` ou `<agent_status>{"status":"error","reason":"…"}</agent_status>`.
O runner faz o parsing (em qualquer harness), valida o bloco e o reporta ao backend:

- Vale o **último** bloco válido; sem bloco, a execução é tratada como `success`.
- O veredito de erro **tem precedência sobre o `<handoff>`**: não há retomada de handoff nem "Invalid handoff".
- Um bloco inválido (JSON quebrado ou status desconhecido) é ignorado com o aviso `agent_status_invalid`.
- O `AGENT_RUN_FINISHED` passa a levar `outcome` (`success`/`error`) e `outcome_reason`; o motivo é truncado em
  500 caracteres e tokens com cara de segredo são removidos.

## `setup`

```bash
uv run agentic-runner setup
```

Pergunta, em português:

1. **URL do servidor** (`http(s)://` ou `ws(s)://`, padrão `http://localhost:8000`).
2. **Token de runner**, digitado sem eco. Gere-o na tela de tokens do Agentic Dev com o escopo **runner**
   (um por máquina).
3. **Pasta raiz** com os clones dos projetos; precisa existir.
4. **Nome da máquina**, mostrado na interface (padrão: o hostname).

Antes de gravar, o token é validado em `GET /api/v1/runner/whoami`. Se o servidor o recusa, o `setup`
diz o motivo e não grava nada:

| Motivo | O que fazer |
| --- | --- |
| token inválido | confira se copiou o token inteiro |
| token revogado ou expirado | gere um novo token de runner |
| sem o escopo runner | gere um token com o escopo runner (tokens `read`/`write` não servem) |
| usuário desativado | peça a um administrador para reativar o usuário |
| backend inacessível | confira a URL e se o backend está no ar |

Com o token aceito, a configuração vai para `~/.agentic-runner/config.toml`, gravada de forma atômica
com permissão `600` (pasta `700`). Rodar o `setup` de novo mostra os valores atuais; o token aparece só
pelo prefixo (`agd_pat_abc123…`) e Enter mantém cada valor. Ao final, o `setup` oferece iniciar o runner,
ou reiniciá-lo se ele já estiver rodando.

## `start`

```bash
uv run agentic-runner start
# Runner iniciado (PID 12345). Logs em /Users/voce/.agentic-runner/runner.log
```

Inicia o runner em segundo plano e devolve o terminal; o processo continua depois que o terminal fecha.
Sem configuração, orienta a rodar o `setup` e não inicia nada. Se já houver um runner rodando com a mesma
pasta, informa o PID dele e não cria outra instância. `--verbose` liga o log em nível DEBUG.

O processo em segundo plano (`python -m agentic_runner run --home <pasta>`) lê o token do `config.toml`:
ele não aparece na linha de comando, na lista de processos nem no ambiente. Os agentes também não recebem
a configuração do runner no ambiente.

As opções `--token`, `--server-url` e `--root` (e as variáveis `AGENTIC_RUNNER_TOKEN` e
`AGENTIC_SERVER_URL`) foram removidas: rode o `setup`. Continuam valendo, definidas antes do `start`,
`AGENTIC_AGENT_COMMAND` (template do comando dos agentes do harness `claude`; placeholders no README da raiz, incluindo `{system_prompt_flags}`), `AGENTIC_RUNNER_PERMISSIONS` (arquivo de
permissões) e `AGENTIC_RUNNER_DATA_DIR` (pasta das worktrees, padrão: a pasta do runner).

## `status`

```bash
uv run agentic-runner status
```

Rodando: mostra PID, conexão (`conectando`, `online`, `reconectando`), último heartbeat, quantidade de
desconexões e a última (horário, código/motivo de fechamento e jobs ativos interrompidos), pasta raiz,
jobs ativos e o limite da máquina, servidor, prefixo do token e o caminho do log; sai com código 0.

Parado (nunca iniciado, ou o processo morreu): mostra `parado`, o caminho do log e as últimas linhas de
erro dele, e sai com código **3**.

## `stop`

```bash
uv run agentic-runner stop            # pergunta, se houver jobs em andamento
uv run agentic-runner stop --wait     # espera os jobs terminarem
uv run agentic-runner stop --cancel   # cancela os jobs agora
```

Para o runner sem deixar processos de agente órfãos. Sem jobs em andamento, só para o runner. Com jobs,
lista cada um (card e coluna, ação do épico ou turno de Discover, e desde quando) e pergunta se espera
terminarem ou cancela agora. `--wait` e `--cancel` pulam a pergunta (não valem juntos); sem terminal
interativo (script, CI), o padrão é cancelar.

- **Esperar** (`SIGUSR1` no runner): o runner avisa o backend (`RUNNER_DRAINING`), que deixa de enviar jobs
  novos a esta máquina; um card novo vai para outra máquina sua ou fica em `queued`. Os jobs em andamento
  terminam normalmente e o runner sai. `Ctrl+C` interrompe só a espera do comando: o runner continua sem
  receber jobs e para sozinho no fim.
- **Cancelar** (`SIGTERM`): cada job segue o caminho do cancelamento pelo board. O grupo de processos do
  agente recebe `SIGTERM` (e `SIGKILL` 5 s depois, se preciso) e o job termina como `cancelled`, não como
  falha.

Nos dois casos, o resultado dos jobs chega ao backend antes de a conexão fechar, e as worktrees ficam no
disco: o backend as libera (`WORKTREE_RELEASE`/`WORKTREE_SYNC`) e o `prune` do próximo início limpa o que
sobrar. O `stop` espera até 30 s pela saída do runner (ao esperar, contados depois que os jobs terminam) e
então remove o `runner.pid`. Se o runner não sair a tempo, o comando informa a falha, mantém o `runner.pid` e
sai com código 1, sem `SIGKILL` automático: confira o log e, se preciso, rode `agentic-runner stop --force`,
que envia `SIGKILL` ao runner e aos agentes (os jobs aparecem como runner desconectado).

O `setup`, ao reiniciar o runner com a nova configuração, cancela os jobs em andamento como no `--cancel`.

## `version`

```bash
uv run agentic-runner version
# 0.7.0
```

Mostra a versão instalada do runner, a mesma que aparece no `status` e no registro da máquina. A versão vem
do metadado do pacote instalado, com `runner/pyproject.toml` como reserva (ver
[Versionamento e release](#versionamento-e-release)).

O runner fala o protocolo 26; o servidor exige no mínimo o protocolo 26, então runners abaixo disso são
recusados no registro (close `4426`, com a mensagem "Runner desatualizado: o servidor exige o protocolo 26…").
Atualize com `uv sync` e rode `agentic-runner setup`.

**Ordem de implantação:** publique e atualize o Runner 26 em todas as máquinas antes de implantar o backend que
sobe o mínimo para 26. Se o backend subir primeiro, todo Runner anterior é recusado até a atualização; o
rollback é voltar o backend para o mínimo anterior.

O protocolo 19 acrescenta as referências do handoff: `handoff.refs` e `handoff_chars` em `AGENT_RUN_FINISHED`,
`handoff_system_refs` em `JOB_FINISHED` e o `reason` opcional dos avisos de execução (campos opcionais).

O protocolo 20 acrescenta ao `StepSpec` dos jobs de card `restricted`, `actions` e `denied_actions`: as ações do Agentic
Dev selecionadas para o agente e as que o harness deve negar. O servidor só envia jobs de card a runners no protocolo 20
ou superior; com um Runner 19, o card fica na fila com o aviso de runner desatualizado, e Discover e jobs de épico seguem
rodando. Atualize o runner antes de implantar o backend desta versão.

O protocolo 21 acrescenta a publicação do comentário único de ADRs no PR de feature quando `write_adrs` do épico está
desligado: `write_adrs`, `adr_comment`, `adr_comment_id` e `pr_url` (em `comment_adrs`) em `EPIC_DISPATCH`, `adr_comment_status`,
`adr_comment_error`, `adr_comment_id` e `adr_comment_url` em `EPIC_FINISHED`, e a ação `comment_adrs` em
`EpicAction` (**Publicar de novo**). A mudança é aditiva (o mínimo continua 19): projetos com `write_adrs = true` não
precisam atualizar o runner; em projetos com `write_adrs = false`, um runner v19/v20 ainda cria a branch e o PR sem
arquivos de ADR e o backend registra `adr_comment_status = "failed"` orientando a atualizar para o protocolo 21.

O protocolo 23 troca o encadeamento no fim do job por um contexto por passo. O servidor renderiza o contexto (o handoff
da coluna anterior ou o do agente anterior) e o envia pronto: em `JOB_DISPATCH.context_text` para o primeiro passo e em
`STEP_CONTEXT` para os seguintes. Cada passo traz `agent_run_id` e `produces`. Ao concluir um passo, o runner envia
`AGENT_RUN_FINISHED` (com `agent_run_id`, `handoff` e `handoff_system_refs`) e espera o `STEP_CONTEXT` do próximo por até
10 minutos; depois de uma reconexão, reenvia o `AGENT_RUN_FINISHED` que ficou sem resposta. `chained_input`,
`handoff_chars`, `previous_output`, `chain_previous` e `handoff_system_refs` em `JOB_FINISHED` saíram do protocolo. Um
`JOB_CANCEL` com `reason = "HANDOFF_INVALID"` encerra o job quando o servidor rejeita o handoff. O servidor só envia jobs
de card a runners no protocolo 23 ou superior; atualize o runner antes de implantar o backend desta versão.

O protocolo 25 acrescenta `card_key` ao `JOB_DISPATCH` de card: o runner mostra `Card: <CHAVE>` (e ` · Issue: #<N>` quando há issue vinculada) no prompt de todos os agentes. O campo é opcional (foi aditivo até o protocolo 26 subir o mínimo).

O protocolo 26 (breaking; sobe o mínimo para 26) adota prompts neutros sem descrição de PR escrita pelo runner (`[<card_key>] <title>` como título e corpo) e a opção configurável `open_pr` por coluna. Runners abaixo do protocolo 26 são recusados no registro com close `4426`; atualize o runner antes de implantar o backend.

A partir do protocolo 17, um passo de card cujo agente tem modelo de fallback tenta esse
modelo uma única vez, na mesma vaga e no mesmo job, quando o principal falha por cota, indisponibilidade,
falta de acesso ao modelo ou credencial inválida. Runners 14 a 16 rodam o card normalmente, mas o passo
falha pedindo a atualização do runner se o principal falhar por um desses motivos.

A partir do protocolo 18, o runner aceita mensagens da nuvem de até 8 MiB (o padrão da biblioteca é 1 MiB) e insere o
`idea_context` do `DISCOVER_DISPATCH` (os arquivos e os links da ideia) no prompt de toda sessão nova do Discover, antes
do histórico da conversa; uma sessão retomada não o recebe de novo. Runners 14 a 17 seguem rodando ideias sem contexto, mas
um turno de ideia com contexto é recusado com `runner_outdated` até a atualização. Um prompt de até 100.000 bytes vai ao
agente como argumento de linha de comando e em `AGENTIC_PROMPT`; acima disso (o limite do sistema é 128 KiB por argumento
no Linux e 1 MiB de argumentos e ambiente no macOS), o `claude` o recebe por stdin, com o argumento do prompt omitido e
`AGENTIC_PROMPT` vazio (um comando próprio lê o prompt do stdin). O `agy` não lê o prompt do stdin: o passo ou turno falha
antes de iniciar o agente, pedindo o harness `claude` ou um contexto menor.

## Pasta do runner

Todos os comandos aceitam `--home <pasta>` ou a variável `AGENTIC_RUNNER_HOME` (padrão
`~/.agentic-runner`). Nela ficam:

| Arquivo | Conteúdo |
| --- | --- |
| `config.toml` | URL, token, pasta raiz e nome (permissão 600) |
| `runner.pid` | PID do runner; o `flock` nele marca a instância viva |
| `state.json` | PID, início, versão, conexão, último heartbeat, pasta raiz, jobs ativos (com a lista que o `stop` mostra), limite, modo de parada, contagem de desconexões (`disconnects`) e a última queda (`last_disconnect`: horário, motivo, código/motivo de fechamento e jobs ativos) |
| `runner.log` | log com data e hora, rotacionado a cada 5 MB (3 arquivos antigos); o token aparece só pelo prefixo |
| `worktrees/` | worktrees dos jobs e do Discover em `<data_dir>/worktrees/<repository_id>/` (protocolo v16) |
| `clones/` | marcadores JSON dos clones em andamento; ao iniciar, o runner remove só as pastas temporárias que esses marcadores apontam |
| `permissions.toml` | permissões extras dos agentes (opcional) |

## Clones: verificação, tamanho e exclusão

### Falhas no clone

O clone usa o `git` e o `gh` da máquina e, quando falha, classifica o erro com orientação: autenticação ou
permissão (`gh auth login` ou chave SSH), repositório inexistente, falta de espaço em disco, rede, destino
ocupado ou outro. Só a falha de rede ganha uma nova tentativa automática, após 2 s; as demais param na
primeira. A pasta temporária do clone é removida sem tocar no destino nem em pastas que o clone não criou.

### Verificação sob demanda

Não há varredura periódica da pasta raiz. O runner a lê ao conectar/reconectar, depois de um clone ou de uma
exclusão e quando a interface pede **Verificar agora** (`RUNNER_RESCAN`). Esse pedido também reavalia os
harnesses do `PATH` e mede os projetos informados. Por isso, um clone feito à mão em `<raiz>/<repo>` só
aparece na interface depois de **Verificar agora** (ou de reiniciar o runner); um runner ocioso não faz I/O
de disco em segundo plano.

### Tamanho em disco

Depois de um clone e ao fim de cada job de card, ação de épico e turno de Discover, o runner mede em segundo
plano o tamanho do clone e das worktrees do projeto e envia `REPO_STATS` com `path` (a pasta real do clone,
que pode ser uma pasta renomeada encontrada pelo `origin`), `size_bytes`, `worktrees_size_bytes`, `dirty` e
`branch`. A medição não ocupa vaga do limite de jobs; se falhar, nada é enviado e a plataforma mantém o último
valor.

### Exclusão do clone

O botão **Excluir clone** (por repositório/máquina, protocolo 11 ou superior; protocolo atual v16 com chave
`repository_id` e compatibilidade v14/v15 via `project_id`) remove o clone (em `<raiz>/<repo>` ou na pasta
renomeada encontrada pelo `origin`) e `<data_dir>/worktrees/<repository_id>`. Nada é apagado na nuvem: o
repositório pode ser clonado de novo depois.

A exclusão é recusada quando:

- há job ativo do repositório (card, ação de épico ou turno de Discover) ou um clone dele em andamento — nesse
  caso nem o modo Forçar passa; espere os jobs terminarem. A checagem é pelo repositório **e** pelo caminho do
  clone: jobs e clones em andamento de outro projeto que compartilhe o mesmo clone físico também bloqueiam;
- o `CLONE_DELETE` chega com `repository_id` (ou `project_id` legado em v14/v15) e `repo_url`; o `repo_url`
  continua sendo a origem confiável do caminho (`origin` é conferido), mas o `repository_id` é usado para as
  worktrees, locks compartilhados por pasta física do clone e para listar os jobs;
- sem Forçar, há pendências git no clone ou nas worktrees: mudanças não commitadas, branches com commits não
  enviados ou stashes. O modo Forçar descarta esse conteúdo local de forma permanente (a interface pede o
  nome da pasta do repositório para confirmar).

Os caminhos são confinados a `<raiz>` e `<data_dir>/worktrees`: caminho que escape dessas pastas, link
simbólico para fora ou pasta que não seja um clone do git é recusado antes de qualquer remoção, e só as duas
pastas do projeto são apagadas. Ao terminar, o runner envia a lista de clones atualizada e cancela qualquer
medição de tamanho pendente daquele projeto.

### Clone sumiu ou ficou inválido

Se na hora de executar um job o clone estiver ausente, não for um clone do git ou apontar para outro
`origin`, o job falha com `clone_missing`; o runner envia `CLONE_MISSING` (motivo `missing`, `invalid_git`
ou `origin_mismatch`) e a lista de clones atualizada, e a plataforma volta a pedir o clone. O runner não
conserta nem clona sozinho nesse momento.

## Prevenção de sleep durante os jobs

Enquanto houver job ativo, o runner impede que a máquina entre em sleep por inatividade. O inibidor é
adquirido na transição de zero para um job ativo — o primeiro `JOB_DISPATCH`, `EPIC_DISPATCH` ou
`DISCOVER_DISPATCH` aceito — e liberado quando o último job termina, por conclusão, falha ou cancelamento.
O `shutdown` também libera o inibidor como garantia. Tarefas de manutenção (release/sync de worktree) e os
serviços de clone, remoção e medição de tamanho não mantêm o inibidor.

| Plataforma | Mecanismo | Observação |
| --- | --- | --- |
| macOS | `caffeinate -i -s -m -w <pid>` | impede sleep ocioso, de sistema e de disco enquanto o runner estiver vivo |
| Linux | `systemd-inhibit --what=sleep:idle … tail --pid=<pid> -f /dev/null` | mantém a inibição enquanto o runner estiver vivo |
| outras | sem inibição (`NoopSleepInhibitor`) | a máquina pode dormir; aviso único no log |

O processo auxiliar fica vinculado ao PID do runner: se o runner morrer sem chamar `release`, o
`caffeinate`/`tail` termina sozinho e o kernel libera a inibição. No `release`, o grupo de processos recebe
`SIGTERM`, o runner espera até 2 s e escala para `SIGKILL` se o processo não sair.

A inibição é *best effort*. Se a plataforma não for suportada, o comando não estiver instalado ou o processo
auxiliar morrer logo após ser criado, a inibição fica desabilitada pelo resto da sessão e um único `WARNING`
aparece em `runner.log` (`Sleep inhibition disabled for this session: …`). Reiniciar o runner reabilita a
tentativa. Não há flag de CLI nem campo em `config.toml` para controlar esse comportamento.

Limitações conhecidas:

- **macOS:** o `caffeinate -i -s -m` evita o sleep ocioso, de sistema e de disco, mas `-s` só vale na
  energia da tomada: na bateria o Mac ainda pode suspender, e o runner registra um `WARNING` quando detecta
  a bateria (`pmset -g batt`). Com a tampa do MacBook fechada e sem monitor externo o sistema dorme mesmo
  assim; mantenha a tampa aberta ou use um monitor externo para jobs longos.
- **Linux:** depende de `systemd` e do comando `systemd-inhibit` no `PATH`. Em distribuições ou contêineres
  sem systemd, cai no fallback sem inibição. O `systemd-inhibit` pode exigir autorização via polkit; sem
  permissão, o processo auxiliar sai, a inibição é desabilitada com aviso e a máquina pode dormir.
- A inibição cobre o sleep/suspend por inatividade; não impede desligamento, hibernação explícita nem o
  sleep do display. No Windows o runner não é suportado.

## Testes

```bash
uv run pytest && uv run mypy agentic_runner
```

## Versionamento e release

A versão do runner segue **SemVer (`MAJOR.MINOR.PATCH`)** com fonte única em `runner/pyproject.toml`
(`agentic_runner.__version__` lê os metadados do pacote instalado; ver regra em `.agents/rules/runner-semver.md`).

### Automático no merge para `main`

Toda alteração em `runner/**` que chega na `main` dispara o workflow
[`.github/workflows/auto-version-runner.yml`](../.github/workflows/auto-version-runner.yml):

- Se o PR já atualizou `runner/pyproject.toml` (via `uv version --bump ...`), a versão é mantida e apenas
  a tag `runner/vX.Y.Z` é criada.
- Caso contrário, o workflow infere o bump pelos commits (`BREAKING CHANGE` / `!:` → `major`, `feat` →
  `minor`, demais alterações → `patch`), atualiza `runner/pyproject.toml` e `runner/uv.lock`, faz o commit
  e cria a tag `runner/vX.Y.Z`.
- Em seguida ele aciona [`.github/workflows/release-runner.yml`](../.github/workflows/release-runner.yml) para
  rodar testes, `mypy`, `uv build` e publicar o GitHub Release.

### Manual (opcional)

```bash
cd runner
uv version --bump patch   # ou minor / major / 0.2.0 (atualiza pyproject.toml, uv.lock e o ambiente)
uv run pytest && uv run mypy agentic_runner
cd ..
git add runner/pyproject.toml runner/uv.lock
git commit -m "chore(runner): release v$(cd runner && uv version --short)"
git tag -a "runner/v$(cd runner && uv version --short)" -m "agentic-runner $(cd runner && uv version --short)"
git push origin HEAD --follow-tags
```

Para instalar uma tag específica direto do GitHub:

```bash
uv tool install "git+https://github.com/mikansc/agentic-dev.git@runner/v0.2.0#subdirectory=runner"
```
