# ADR: Daemon próprio do runner (POSIX)

## Contexto
O runner roda em primeiro plano e ocupa um terminal. O PRD pede `start` em segundo plano, `stop`, `status` e PID file, em macOS e Linux, sem serviço do SO e sem expor o token na lista de processos.

## Decisão
O `start` inicia o comando interno `run` com `start_new_session=True`, a saída vai para `runner.log` e o processo não recebe argumentos sensíveis. O filho lê o token do `config.toml` (0600) e garante instância única com `flock` em `runner.pid`. Os arquivos ficam em `~/.agentic-runner`, e `--home`/`AGENTIC_RUNNER_HOME` mudam esse diretório.

## Consequências
- A instância única é detectada sem condição de corrida.
- Um PID file sem processo vivo é reconhecido pelo lock livre.
- Não há reinício após queda ou reboot.
- Windows fica sem suporte.

## Alternativas
- **Double fork manual:** frágil com asyncio.
- **`python-daemon`:** uma dependência a mais.
- **launchd/systemd:** fora do escopo da Entrega 1.