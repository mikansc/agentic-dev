# ADR: Acoplamento do SleepInhibitor ao ciclo de self._tasks no Executor

## Contexto
O PRD determina que o inibidor de sleep seja adquirido apenas enquanto houver jobs ativos no `Executor` (`JOB_DISPATCH`, `EPIC_DISPATCH` e `DISCOVER_DISPATCH`), ficando de fora tarefas de manutenção (`WORKTREE_RELEASE`, `WORKTREE_SYNC`), `Cloner`, `CloneDeleter` e `SizeMeter`, e sem exigir novas opções na CLI ou em `config.toml`.

## Decisão
- Injetar `sleep_inhibitor: SleepInhibitor | None = None` em `Executor.__init__`, inicializando com `create_sleep_inhibitor()` quando `None`.
- Usar `self._tasks` como fonte única da verdade para a transição de ociosidade:
  - `submit()`: chama `acquire()` somente na transição `0 -> 1` após validação do tipo de mensagem.
  - `_job_done()`: chama `release()` somente na transição `>=1 -> 0` após remover o `job_id` de `self._tasks`.
  - `shutdown()`: chama `release()` em `finally` como garantia defensiva.

## Consequências
- **Positivas:** Ponto único de controle para os 3 tipos de job; cancelamentos, exceções e conclusões normais passam obrigatoriamente por `_job_done()`; tarefas de manutenção (`self._maintenance`) e demais serviços do `RunnerClient` ficam naturalmente isolados; zero alterações em `cli.py` e `daemon.py`.
- **Negativas:** Chamadas diretas a `run_card_job()`/`run_epic_job()`/`run_discover_job()` (usadas apenas em testes unitários antigos) não disparam `acquire()`/`release()` — o que também evita efeitos colaterais indesejados nesses testes.

## Alternativas
- **Hook via `Executor.on_jobs_change` em `daemon.py`:** Misturaria persistência de `state.json` com controle de energia e obrigaria o `daemon.py` a rastrear transições de contagem de jobs.
- **Manter refcount apenas dentro de `SleepInhibitor`:** Ainda exigiria chamar `acquire`/`release` em `submit`/`_job_done`, mas violaria o contrato explícito de `RF-04`/`RF-05` de chamar `acquire()` apenas na transição `0 -> >=1` e `release()` apenas ao voltar a `0`.