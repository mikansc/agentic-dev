# UC031 - Configurar, Operar e Monitorar Daemon do Local Runner

## 1. Visão Geral
- **ID:** UC031
- **Domínio:** Local Runner, Clones e Execução Isolada
- **Objetivo:** Instalar, configurar e operar o daemon CLI `agentic-runner` na máquina do desenvolvedor (macOS/Linux), conectando-o via WebSocket reverso de saída (`/ws/runners`) com token pessoal de escopo `runner`, gerenciando limite dinâmico de paralelismo (`max_parallel`), prevenção de sleep e ciclo de vida (`setup`, `start`, `status`, `stop`, `version`).
- **Superfícies de Acesso:** CLI (`agentic-runner setup|start|status|stop|version`), Interface Web (`/runner`), API REST (`GET /api/v1/runner/whoami`, `GET /api/v1/runners/me`, `PATCH /api/v1/runners/{runner_id}`, `POST /api/v1/runners/{runner_id}/rescan`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (dono da máquina / token `runner`).
- **Atores Secundários:** Daemon `agentic-runner`, Backend Hub WebSocket, SO (macOS `caffeinate` / Linux `systemd-inhibit`).
- **Pré-condições de Permissão:** Conexão `/ws/runners` e `/runner/whoami` exigem Personal Access Token com escopo `runner` e usuário `active`. A página `/runner` e as rotas `/runners/*` exibem e alteram **exclusivamente** as máquinas pertencentes ao usuário autenticado (`403` ou `404` para máquinas de terceiros).

## 3. Pré-condições
- Sistema operacional macOS ou Linux (Windows não suportado para daemon).
- Token pessoal com escopo `runner` emitido em `/settings/tokens` (UC005).
- `gh` autenticado e ao menos um CLI de harness (`claude`, `agy`, `codex`) instalado no `PATH` (o `codex` também exige `codex login`; o `setup` não pergunta nada sobre harness), além de pasta raiz local existente para clones.

## 4. Pós-condições
- **Em caso de sucesso:**
  - `setup` grava `~/.agentic-runner/config.toml` atomicamente com permissão `600` (diretório `700`).
  - `start` inicia processo destacado em segundo plano protegido por lock `flock` em `runner.pid`, conecta ao `/ws/runners` enviando `RUNNER_REGISTER` (protocolo v12, repositórios locais em `repos` e harnesses detectados no `PATH`) e recebe `RUNNER_REGISTERED` com `max_parallel` e intervalo de heartbeat.
  - `PATCH /runners/{id}` altera `max_parallel` (1 a 8) em tempo real enviando `RUNNER_CONFIG` ao runner conectado e drenando a fila do usuário (`drain_queue`).
  - `stop` encerra de forma limpa esperando jobs (`--wait` + `RUNNER_DRAINING`) ou cancelando-os (`--cancel`), sem deixar processos órfãos.
- **Em caso de falha:**
  - `setup` não grava nada se `/runner/whoami` recusar o token; `status` retorna código de saída `3` quando parado, exibindo últimas linhas de erro de `runner.log`.

## 5. Fluxo Principal
1. O usuário executa `agentic-runner setup` (com `--home` ou `AGENTIC_RUNNER_HOME` opcionais), informando URL do servidor, token de escopo `runner` (sem eco), pasta raiz dos clones e nome da máquina (padrão hostname).
2. O CLI valida o token em `GET /api/v1/runner/whoami`; se aceito, salva `config.toml` (600) e oferece iniciar (ou reiniciar) o daemon.
3. O usuário executa `agentic-runner start` (opcional `--verbose`). O daemon destaca o processo filho `agentic_runner run --home ...` (sem expor o token na linha de comando ou variáveis de ambiente), lê `permissions.toml` (se existir, falhando com código 2 se inválido), varre `<raiz>` identificando clones git e detecta harnesses (`claude`, `agy`) no `PATH`.
4. O runner abre WebSocket reverso para `/ws/runners` e envia `RUNNER_REGISTER` (`protocol_version = 16`, `token`, `runner_name`, `version`, `repos`, `harnesses`, `system_info`).
5. O backend valida protocolo (`>= 14`) e token, cria/atualiza o registro em `runners` (associado a `owner_id`), responde `RUNNER_REGISTERED`, envia `WORKTREE_SYNC` para limpar worktrees encerradas e drena a fila pendente do usuário (`on_runner_online`).
6. Enquanto houver ao menos 1 job de card, épico ou discover ativo, o `Executor` ativa o `SleepInhibitor` (`caffeinate -i -w <pid>` no macOS; `systemd-inhibit` no Linux), liberando-o quando o último job termina.
7. Na interface `/runner`, o usuário acompanha status (`Online`/`Offline`), versão, último contato, jobs ativos (`X de max_parallel`), espaço total em disco sem dupla contagem de clones compartilhados, harnesses CLI detectados, clones físicos consolidados (`clones` e `removed_clones`) com os projetos e vínculos atendidos, e ajusta **Limite de jobs em paralelo nesta máquina** (`1..8` via `PATCH /runners/{id}`).
8. Para desligar, o usuário executa `agentic-runner stop`: sem jobs ativos, para imediatamente; com jobs ativos, lista-os e pergunta entre esperar (`--wait`, enviando `SIGUSR1` → `RUNNER_DRAINING` para bloquear novos dispatches até finalizar) ou cancelar agora (`--cancel`, enviando `SIGTERM`/5s/`SIGKILL` ao grupo de processos dos agentes).

## 6. Fluxos Alternativos
- **FA01 - Verificar agora na tela `/runner` (`POST /runners/{id}/rescan`):**
  1. Ao abrir `/runner` (1 vez por máquina online) ou ao clicar em **Verificar agora**, o backend envia `RUNNER_RESCAN`; o runner reexamina a pasta raiz, redetecta harnesses no `PATH`, mede os projetos e responde `RUNNER_REPOS` e `REPO_STATS`.
- **FA02 - Reconexão de mesma máquina com socket anterior ainda aberto:**
  1. Quando um novo registro substitui socket antigo da mesma máquina, o backend encerra jobs órfãos da sessão anterior (`on_runner_lost`) e drena a fila após o novo `RUNNER_REGISTERED`.
- **FA03 - Parada forçada (`agentic-runner stop --force`):**
  1. Caso o daemon não saia em 30s após sinal de parada (código de saída 1), `--force` envia `SIGKILL` ao runner e aos agentes (os jobs em voo ficam `runner_disconnected`).

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `401 token_invalid` / `token_revoked` / `token_expired` / `user_inactive` | Validação em `GET /runner/whoami` durante `setup` | Exibe motivo exato e encerra sem gravar `config.toml`. |
| `403 token_scope_not_runner` | Token `read` ou `write` usado no `setup` | Recusa explicando necessidade do escopo `runner`. |
| WS `4426` | Runner com `protocol_version < 14` | Backend fecha com `4426` orientando atualizar e reexecutar `setup`. |
| WS `1008` | Primeiro frame não é `RUNNER_REGISTER`, token inválido/revogado/expirado | Fecha socket e encerra/marca `auth_failed`. |
| `409 runner_offline` | Acionar `rescan` com máquina offline | Recusa informando que a máquina está offline. |
| Exit code `3` / `1` | `status` com runner parado / `start` no Windows ou `stop` com timeout | `status` sai com código `3` mostrando fim do log; Windows exibe incompatibilidade. |

## 8. Regras de Negócio
- **RN01:** Toda comunicação parte exclusivamente do Local Runner para o plano de controle (WebSocket reverso de saída); nenhuma porta local é aberta.
- **RN02:** O token pessoal do runner é armazenado exclusivamente em `config.toml` (permissão `600`) e nunca é repassado para processos filhos dos agentes, argumentos de CLI ou logs (mascarado pelo prefixo).
- **RN03:** O limite `max_parallel` (1 a 8, padrão 2) aplica-se globalmente à soma de jobs de card e jobs de preparação/geração de épico em execução na máquina; apenas turnos de Discover não ocupam vaga.
- **RN04:** Runners que ficam sem enviar mensagens ou heartbeats por mais que `heartbeat_timeout_seconds` (padrão 30s) são marcados offline pelo `heartbeat_monitor`, passando jobs ativos para `runner_disconnected`.
- **RN05:** O protocolo `v16` chaveia clones, worktrees, travas, medições e mensagens de escopo de repositório por `repository_id` (com camada de compatibilidade `project_id` ↔ `repository_id` para runners `v14`/`v15` em escopo unitário). Ações multi-repositório de planejamento ou geração falham com `runner_outdated` quando só houver runners `< v16`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** CLI `agentic-runner setup|start|status|stop|version`, `GET /api/v1/runner/whoami`, `GET /api/v1/runners/me`, `PATCH /api/v1/runners/{runner_id}`, `POST /api/v1/runners/{runner_id}/rescan`, WS `RUNNER_REGISTER`, `RUNNER_REGISTERED`, `RUNNER_CONFIG`, `RUNNER_REPOS`, `RUNNER_RESCAN`, `RUNNER_DRAINING`, `HEARTBEAT`.
- **Modelos / Tabelas Principais:** `runners`, `personal_access_tokens`.
- **Arquivos de Referência no Código:** `runner/agentic_runner/cli.py`, `runner/agentic_runner/daemon.py`, `runner/agentic_runner/client.py`, `runner/agentic_runner/config.py`, `runner/agentic_runner/sleep_inhibitor.py`, `backend/app/api/v1/runner.py`, `backend/app/api/v1/runners.py`, `backend/app/api/websocket.py`, `backend/app/services/runners.py`, `frontend/src/pages/RunnerPage.tsx`.
- **Specs e ADRs Relacionados:** `docs/adr/07dacfbb-D4-tabela-runners-por-maquina-do-usuario-re.md`, `docs/adr/07dacfbb-D5-protocolo-websocket-v8-multi-projeto.md`, `docs/adr/07dacfbb-D6-vagas-por-maquina-e-fila-drenada-entre-p.md`, `docs/adr/07dacfbb-D7-daemon-posix-com-subprocesso-destacado-e.md`, `docs/adr/32e2969e-D1-modulo-isolado-sleep-inhibitor-py-com-co.md`, `docs/adr/2866c246-D7-visao-consolidada-por-maquina-em-runners.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`.
