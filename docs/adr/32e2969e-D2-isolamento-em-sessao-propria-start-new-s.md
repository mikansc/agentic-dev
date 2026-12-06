# ADR: Gerenciamento de grupo de processos e encerramento limpo do inibidor

## Contexto
O processo inibidor permanece vivo enquanto há jobs ativos e deve ser encerrado limpo no `release()` sem gerar processos zumbis ou órfãos. No Linux, `systemd-inhibit` inicia `tail --pid=<pid> -f /dev/null` como subprocesso filho. Além disso, `daemon.force_kill()` envia `SIGKILL` por grupo de processos aos filhos diretos do daemon, e quedas abruptas (`SIGKILL` direto no PID do runner) precisam liberar o inibidor automaticamente.

## Decisão
- Lançar o inibidor com `subprocess.Popen(cmd, stdin=DEVNULL, stdout=DEVNULL, stderr=DEVNULL, start_new_session=True)`.
- Tornar `acquire()` idempotente (ignora se `proc.poll() is None`) e `release()` seguro para chamadas repetidas.
- Em `release()`, enviar `SIGTERM` ao grupo de processos (`os.killpg(proc.pid, signal.SIGTERM)`, com fallback para `proc.terminate()`), aguardar até `2.0s` (`proc.wait(timeout=2.0)`) e, em caso de `subprocess.TimeoutExpired`, enviar `SIGKILL` ao grupo (`os.killpg(proc.pid, signal.SIGKILL)`, fallback `proc.kill()`) seguido de `proc.wait()`.

## Consequências
- **Positivas:** Encerra tanto `systemd-inhibit` quanto seu filho `tail` atomicamente no Linux; recolhe sempre o exit status evitando processos zumbis; alinha-se ao mecanismo de `force_kill` em `daemon.py`; mantém a auto-liberação por PID (`-w <pid>` / `tail --pid=<pid>`) em caso de crash do daemon.
- **Negativas:** Bloqueio máximo teórico de `2.0s` no event loop apenas se o binário nativo ignorar `SIGTERM`.

## Alternativas
- **`proc.terminate()` sem `start_new_session=True`:** Risco de deixar `tail` órfão no Linux e comportamento inconsistente com `daemon.force_kill`.
- **Despachar `wait()` em thread separada:** Complexidade extra de sincronização entre um `release()` em andamento e um `acquire()` subsequente sem benefício relevante para binários que respondem imediatamente a `SIGTERM`.