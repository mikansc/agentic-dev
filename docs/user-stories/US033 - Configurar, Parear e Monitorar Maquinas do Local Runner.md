# US033 - Configurar, Parear e Monitorar Máquinas do Local Runner

## 1. Identificação e Enquadramento
- **ID:** US033
- **Épico / Domínio:** Local Runner, Clones Locais e Execução Isolada
- **Prioridade:** P1
- **Superfícies:** CLI (`agentic-runner setup|start|status|stop|version`), Interface Web (`/runner`), API REST (`GET /api/v1/runner/whoami`, `GET /api/v1/runners/me`, `PATCH /api/v1/runners/{runner_id}`, `POST /api/v1/runners/{runner_id}/rescan`), WebSocket (`/ws/runners`, `/ws/clients`)
- **Casos de Uso Relacionados:** [UC031](../use-cases/UC031%20-%20Configurar,%20Operar%20e%20Monitorar%20Daemon%20do%20Local%20Runner.md)

## 2. História de Usuário
> **Como** operador de Local Runner em minha estação de trabalho (macOS/Linux),
> **Quero** parear minha máquina por WebSocket reverso usando um token `runner` sem abrir portas locais, acompanhar seus harnesses/espaço em disco/projetos atendidos em `/runner`, ajustar dinamicamente o limite `max_parallel` e encerrar o daemon de forma limpa (`--wait` ou `--cancel`),
> **Para que** meus agentes rodem com código-fonte e credenciais git estritamente locais sem interromper jobs à força nem exigir configuração complexa de rede.

## 3. Contexto e Motivação
- A arquitetura "Cloud Control Plane + Local Runner" mantém código-fonte e ferramentas CLI exclusivamente na máquina do desenvolvedor via conexão reversa de saída (`PRODUCT.md`, `docs/adr/07dacfbb-*`, `docs/adr/2866c246-D7`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Configuração segura e início do daemon em segundo plano
- **Dado** um token válido com escopo `runner` gerado em `/settings/tokens` em macOS ou Linux,
- **Quando** o usuário executa `agentic-runner setup` e `agentic-runner start`,
- **Então** o CLI valida `/runner/whoami`, grava `~/.agentic-runner/config.toml` com permissão `600`, inicia daemon POSIX destacado protegido por `flock` em `runner.pid` (sem expor o token em argv/env/logs), detecta harnesses no `PATH`, varre `<raiz>` e conecta a `/ws/runners` enviando `RUNNER_REGISTER` (protocolo v16).

### CA02 - Monitoramento e ajuste dinâmico de paralelismo na página `/runner`
- **Dado** uma ou mais máquinas próprias registradas e visíveis apenas ao dono em `/runner`,
- **Quando** o usuário altera **Limite de jobs em paralelo nesta máquina** (`1..8` via `PATCH /runners/{id}`) ou aciona **Verificar agora** (`POST /runners/{id}/rescan`),
- **Então** o backend envia `RUNNER_CONFIG` (drenando fila com `drain_queue`) ou `RUNNER_RESCAN` em tempo real, atualizando harnesses, clones atendidos, espaço em disco e vagas ocupadas (`X de max_parallel`).

### CA03 - Prevenção de hibernação e parada graciosa
- **Dado** o Runner rodando ao menos 1 job de card, épico ou Discover, ou recebendo `agentic-runner stop`,
- **Quando** há job ativo durante a execução ou ao encerrar,
- **Então** `SleepInhibitor` (`caffeinate` no macOS / `systemd-inhibit` no Linux) mantém a máquina desperta enquanto houver job em curso, e `stop` oferece esperar conclusão (`--wait` enviando `SIGUSR1` → `RUNNER_DRAINING`) ou cancelar imediatamente (`--cancel`).

## 5. Regras e Restrições de Negócio
- **RN01:** Toda comunicação do Runner parte da máquina local para o backend (WebSocket reverso); nenhuma porta local é aberta.
- **RN02:** `/runner` e `/api/v1/runners*` exibem e operam exclusivamente máquinas do próprio usuário autenticado.
- **RN03:** O limite `max_parallel` (1–8, padrão 2) é compartilhado entre cards e jobs de preparação/geração de épicos; turnos de Discover não ocupam vaga.

## 6. Cenários de Borda e Segurança
- **CB01 - Token sem escopo `runner` (`403`), protocolo `< 14` (WS `4426`) ou legado `v14`–`v15`:** `setup` recusa gravar configuração inválida e backend fecha conexão `< 14` orientando atualização; runners `v14`–`v15` continuam aceitos em escopo unitário via camada de compatibilidade `project_id` ↔ `repository_id`, enquanto planejamento e geração multi-repositório exigem v16 (`runner_outdated`).
- **CB02 - Timeout de heartbeat (`30s` padrão):** `heartbeat_monitor` marca a máquina offline e passa jobs ativos para `runner_disconnected`.
- **CB03 - Tentativa de execução no Windows:** CLI reporta incompatibilidade de daemon POSIX explicitamente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** `setup`/`start`/`status`/`stop`, `config.toml` `600`, `RUNNER_REGISTER` v16 (compatibilidade mínima `>= 14`), `PATCH max_parallel`, `rescan`, `SleepInhibitor`, clones consolidados em `/runners/me` e isolamento por dono.
- **Referências no Código:** `runner/agentic_runner/cli.py`, `runner/agentic_runner/daemon.py`, `runner/agentic_runner/client.py`, `runner/agentic_runner/sleep_inhibitor.py`, `backend/app/api/v1/runners.py`, `backend/app/api/websocket.py`, `frontend/src/pages/RunnerPage.tsx`.
- **Specs e ADRs Associados:** `docs/adr/07dacfbb-D4-tabela-runners-por-maquina-do-usuario-re.md`, `docs/adr/07dacfbb-D6-vagas-por-maquina-e-fila-drenada-entre-p.md`, `docs/adr/07dacfbb-D7-daemon-posix-com-subprocesso-destacado-e.md`, `docs/adr/32e2969e-D1-modulo-isolado-sleep-inhibitor-py-com-co.md`, `docs/adr/2866c246-D7-visao-consolidada-por-maquina-em-runners.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`.
