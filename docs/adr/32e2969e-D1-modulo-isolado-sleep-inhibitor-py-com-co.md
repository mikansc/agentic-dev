# ADR: Módulo síncrono de inibição de sleep selecionado por plataforma

## Contexto
O `agentic-runner` executa jobs de forma assíncrona no `Executor`, mas os pontos de entrada e saída do ciclo de vida de cada job (`Executor.submit` e o callback `Executor._job_done` registrado via `Task.add_done_callback`) são métodos síncronos. Precisamos impedir que macOS e Linux entrem em sleep por inatividade enquanto houver jobs ativos, com isolamento para testes unitários via mock de `subprocess` e `sys.platform` e conformidade com `mypy --strict`.

## Decisão
Criar `runner/agentic_runner/sleep_inhibitor.py` expondo:
- `SleepInhibitor` (`typing.Protocol`) com `acquire() -> None` e `release() -> None`;
- Implementações concretas baseadas em `subprocess.Popen` para macOS (`caffeinate -i -w <pid>`) e Linux (`systemd-inhibit --what=sleep:idle --who=agentic-runner --why="Jobs em execução" tail --pid=<pid> -f /dev/null`), vinculadas a `os.getpid()`;
- `NoopSleepInhibitor` como fallback;
- Factory `create_sleep_inhibitor()` baseada em `sys.platform`.

## Consequências
- **Positivas:** Integração determinística e livre de race conditions nos callbacks síncronos do `Executor`; interface estrutural (`Protocol`) facilita dublês de teste sem herança rígida; mock trivial de `subprocess.Popen` e `sys.platform`.
- **Negativas:** Spawn e encerramento do subprocesso ocorrem de forma síncrona na thread do event loop, exigindo timeout curto em `release()` (tratado em D2).

## Alternativas
- **API assíncrona com `asyncio.create_subprocess_exec`:** Exigiria `asyncio.create_task` dentro de `submit`/`_job_done` e locks assíncronos para serializar `acquire`/`release`, adicionando complexidade e janelas de corrida sem ganho prático para um processo auxiliar leve.
- **Bindings nativos por SO (IOKit via ctypes no macOS / D-Bus via biblioteca Python no Linux):** Adicionariam dependências nativas, complexidade de manutenção e perderiam a garantia de liberação automática pelo kernel/PID exigida em `RNF-01`.