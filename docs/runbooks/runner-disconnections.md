# Runbook: desconexões do runner (`runner_disconnected`)

Como investigar um card que terminou em `runner_disconnected` e o que já se sabe sobre a causa no runner
`mika-local-macbook`.

## Sintoma

O card estava em execução (`RUNNING`) e passou para `runner_disconnected` com `last_error`:

- `Runner '<nome>' disconnected during the job` — o backend perdeu a sessão WebSocket com a máquina; ou
- `Server restarted during the job` — o backend reiniciou com o job em andamento
  (`backend/app/services/orchestrator.py:1356`).

Nos dois casos as `AgentRun` em execução terminam com `runner_disconnected` e os passos pendentes ficam
`skipped`. O card pode ser reexecutado, mas o trabalho do agente já feito é perdido.

## Causa raiz confirmada: deploy automático do backend

O backend roda no Render e **todo push na branch ligada ao serviço dispara um deploy**, que reinicia o
processo (`deploy/README.md:117`). Se havia um job em andamento, o card fica `runner_disconnected`
(`deploy/README.md:113`, `render.yaml`). Isso explica os episódios em que várias máquinas caíram no mesmo
instante e o `last_error` é `Server restarted during the job`: não é a máquina que caiu, é o servidor.

O plano gratuito do Render também dorme após 15 minutos sem requisições nem mensagens WebSocket
(`deploy/README.md:112`). Na prática o heartbeat do runner (10 s por padrão) mantém o serviço acordado, então
o sono só aparece se o runner também estiver offline — nesse caso, ao voltar, ele reconecta sozinho.

## Hipóteses avaliadas

| Hipótese | Evidência | Veredito |
| --- | --- | --- |
| Deploy/restart do backend | `deploy/README.md:113,117`; `recover_after_restart` marca `Server restarted during the job`; episódios simultâneos em máquinas diferentes | **Confirmada** para os casos com `Server restarted during the job` |
| Sono da máquina (macOS) | `caffeinate -i -s -m` impede o sono ocioso/de sistema/de disco, mas `-s` **não** vale na bateria e nada impede fechar a tampa (`runner/agentic_runner/sleep_inhibitor.py`); após acordar o socket costuma voltar com código 1006 | Provável em quedas isoladas com o Mac na bateria ou com a tampa fechada |
| Rede instável / Wi-Fi | queda isolada com código 1006 e reconexão em segundos, sem reinício do backend | Possível, mas de curta duração |
| Timeout de heartbeat (backend) | heartbeat a cada `heartbeat_timeout/3` (10 s) e corte após 30 s sem mensagem (`backend/app/core/config.py:41-42`); só ocorre se a máquina ficar > 30 s sem enviar nada | Improvável isoladamente; é consequência de sono/rede |
| Limite de recursos da máquina | jobs paralelos acima de `max_parallel` ou agente travado | Descartada como causa da desconexão: o job continua localmente e só o socket cai |
| Token revogado/expirado | backend fecha com 1008 e o runner registra erro de autenticação, sem reconectar | Descartada para os episódios de `runner_disconnected` |

## Instrumentação (o que consultar)

### No runner

- `runner.log`: a linha `Connection lost: ... (code=<código> reason=<motivo> running jobs=<ids>)` registra o
  código de fechamento e os jobs interrompidos.
- `state.json`: `last_disconnect` guarda `at`, `reason`, `close_code`, `close_reason` e `active_jobs` da última
  queda; `disconnects` conta as quedas desde o início do processo.

Códigos úteis:

| Código | Leitura provável |
| --- | --- |
| 1000/1001 | fechamento normal ou reinício do backend/deploy |
| 1006 | conexão perdida sem frame de fechamento: sono da máquina, Wi-Fi ou processo morto |
| 1008 | token recusado; não é uma queda transitória |
| 4426 | protocolo do runner antigo; atualizar o runner |

### No backend

O log do serviço registra, no fechamento de cada sessão:

```text
Runner <nome> disconnected: code=<código> reason=<motivo> active_jobs=<n> <ids>
Runner <nome> missed heartbeats; marking disconnected (active_jobs=<n> <ids>)
Recovered after restart: <n> card(s) marked runner_disconnected, <n> run(s) failed, <n> skipped
```

Correlacione o horário do `last_error` do card com os eventos de deploy/restart do Render. Vários cards de
máquinas diferentes no mesmo minuto apontam para o backend; uma queda isolada da `mika-local-macbook` aponta
para a máquina.

## Como reproduzir e confirmar

1. Com um job em andamento, faça um push na branch de deploy e acompanhe o log do backend: deve aparecer
   `Recovered after restart` e os cards em execução devem ficar `runner_disconnected`.
2. Feche a tampa do Mac (ou deixe-o dormir) durante um job e depois abra `runner.log`/`state.json`: o código
   esperado é 1006, sem evento de deploy no mesmo horário.
3. Confira se há outro runner servindo o mesmo projeto; o backend só derruba os jobs da sessão perdida.

## Mitigações deste card

- **Janela de tolerância (grace)**: quando a conexão cai, os jobs de card ficam reservados por
  `AGENTIC_RUNNER_RECONNECT_GRACE_SECONDS` (padrão 180 s). Se o runner reconectar dentro da janela e
  reivindicar os jobs (`active_jobs` no `RUNNER_REGISTER`, protocolo v15), o job continua sem falhar o card.
  Sem reivindicação dentro da janela, o card vai para `runner_disconnected` como antes.
- **Retomada automática**: ao reconectar, cards `runner_disconnected` do dono da máquina são reenfileirados
  automaticamente, com limite de `AGENTIC_RUNNER_AUTO_RESUME_MAX_ATTEMPTS` tentativas por card em
  `AGENTIC_RUNNER_AUTO_RESUME_WINDOW_HOURS` horas.
- **Sono do macOS**: o inibidor usa `caffeinate -i -s -m -w <pid>` e avisa no log quando a máquina está na
  bateria (onde `-s` não impede o sono). Fechar a tampa continua suspendendo o Mac; para jobs longos, mantenha
  a máquina na energia e com a tampa aberta ou um monitor externo conectado.

## Riscos residuais

- Um deploy do backend ainda interrompe os agentes em execução: a janela de tolerância evita derrubar o card,
  mas o processo do agente continua apenas na máquina e pode terminar depois, entregando o resultado na
  reconexão.
- Sono/rede por mais tempo que a janela de tolerância seguem derrubando o card; a retomada automática reexecuta,
  porém o trabalho parcial do agente é perdido.
- A janela e o limite de retomadas são configurações; valores muito altos mantêm cards "em execução" com a
  máquina offline e podem repetir trabalho longo.
