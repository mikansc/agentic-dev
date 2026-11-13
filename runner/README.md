# agentic-runner

Runner local do Agentic Dev: roda em segundo plano na sua máquina, abre uma conexão de saída
(`/ws/runners`) com o backend e executa os jobs dos agentes nos clones da pasta raiz (`<raiz>/<repo>`).
Nenhuma porta é aberta localmente. O daemon funciona em macOS e Linux; no Windows os comandos informam que
não há suporte.

## Instalação

```bash
cd runner && uv sync
```

Pré-requisitos: [`gh`](https://cli.github.com/) autenticado (`gh auth login`) com push e merge nos
repositórios, e o Claude Code (`claude`) no PATH.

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
`AGENTIC_AGENT_COMMAND` (template do comando dos agentes), `AGENTIC_RUNNER_PERMISSIONS` (arquivo de
permissões) e `AGENTIC_RUNNER_DATA_DIR` (pasta das worktrees, padrão: a pasta do runner).

## `status`

```bash
uv run agentic-runner status
```

Rodando: mostra PID, conexão (`conectando`, `online`, `reconectando`), último heartbeat, pasta raiz,
jobs ativos e o limite da máquina, servidor, prefixo do token e o caminho do log; sai com código 0.

Parado (nunca iniciado, ou o processo morreu): mostra `parado`, o caminho do log e as últimas linhas de
erro dele, e sai com código **3**.

## Pasta do runner

Todos os comandos aceitam `--home <pasta>` ou a variável `AGENTIC_RUNNER_HOME` (padrão
`~/.agentic-runner`). Nela ficam:

| Arquivo | Conteúdo |
| --- | --- |
| `config.toml` | URL, token, pasta raiz e nome (permissão 600) |
| `runner.pid` | PID do runner; o `flock` nele marca a instância viva |
| `state.json` | PID, início, versão, conexão, último heartbeat, pasta raiz, jobs ativos e limite |
| `runner.log` | log com data e hora, rotacionado a cada 5 MB (3 arquivos antigos); o token aparece só pelo prefixo |
| `worktrees/` | worktrees dos jobs e do Discover |
| `permissions.toml` | permissões extras dos agentes (opcional) |

## Testes

```bash
uv run pytest && uv run mypy agentic_runner
```
