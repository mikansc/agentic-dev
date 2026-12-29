---
trigger: always_on
description: Convenções dos testes de backend (pytest) para manter a suíte rápida, leve e determinística.
---

# Testes de backend (`backend/`)

Aplicam-se a todo arquivo `test_*.py` e ao `conftest.py` em `backend/tests/`. O que está marcado com **(gate)** é
verificado por `backend/tests/test_conventions.py`: quebrar essas regras não faz falhar o teste que as quebrou, e sim
outros testes do mesmo worker, de forma intermitente.

## Banco de dados
- Cada worker do xdist usa um único engine do SQLAlchemy, que reaproveita o SQL já compilado, e cada teste recebe um
  arquivo SQLite novo no mesmo caminho. Prepare o banco com a fixture `client` ou com `reset_database(database_url)`.
- **(gate)** Não chame `db.configure` num teste: um engine novo descarta o SQL compilado e não isola nada a mais.
- **(gate)** Listener anexado a `db.engine` DEVE ser removido no fim do teste, com `event.remove` num `finally` ou numa
  fixture (ex.: `foreign_keys` em `test_discover_api.py`): o engine serve os próximos testes do worker.
- Para preparar ou ler estado que a API não alcança, use `run_db`; quando o trabalho falar com sockets conectados
  (dispatch para um runner, broadcast para navegadores), use `run_in_app`.

## Clientes e event loop
- **(gate)** Outro usuário ou outro navegador: `login_as(...)`, `anonymous_client` ou `other_client(client)`. Não crie
  `TestClient(client.app)`: fora de um `with`, cada request e socket desse cliente roda num event loop descartável,
  que fecha cortando o trabalho do app no meio ("Event loop is closed").
- Prefira a fixture `client` a um app próprio. Use `TestClient(create_app())` só quando o teste precisar de outras
  settings ou de um restart do servidor (cada lifespan custa ~12 ms).

## Trabalho em segundo plano
- Fechar o socket de um runner cancela o handler, mas o disconnect (runner offline, jobs liberados, flush dos logs)
  continua em segundo plano. Para observar o efeito, use um helper que espera por ele (`running_card`) ou `wait_for`
  sobre o estado esperado; não leia o estado logo depois de fechar o socket contando com o efeito.
- Não use `time.sleep` para esperar o app: sincronize as mensagens do runner com `sync_runner` (ida e volta de
  HEARTBEAT) e o estado produzido em segundo plano com `wait_for`.

## Paralelismo e medição
- O `-n auto` sobe no máximo `MAX_AUTO_WORKERS` (4) workers, de propósito: cada worker é um processo do app com
  ~600 MB, e a máquina de desenvolvimento roda várias suítes ao mesmo tempo. Para mais workers numa execução local,
  use `PYTEST_XDIST_AUTO_NUM_WORKERS=N`; não aumente o limite nem troque o `addopts` do `pyproject.toml`.
- Mudanças que alteram o custo da suíte (fixtures do `conftest.py`, paralelismo, configuração do pytest) DEVEM ser
  medidas antes e depois na suíte completa, com CPU (user + sys) e memória (footprint: residente + comprimida, coluna
  MEM do `top`), não só tempo de parede; os números vão no PR.

## Migrations
- **(gate)** Não escreva teste de migration do Alembic (upgrade, downgrade, `alembic check`, conteúdo de uma revisão): o
  Alembic já é testado por quem o mantém, e um teste por revisão só cresce o custo da suíte. Nenhum módulo em
  `backend/tests/` importa `alembic` nem leva `migration` no nome do arquivo; um novo quebra
  `test_no_test_module_tests_migrations` em `backend/tests/test_conventions.py`. Regras de dados que a aplicação
  aplica testam-se pela API ou pelos modelos (`Base.metadata.create_all`), não pelo script da revisão.

## Regressão
- **Verificação negativa:** todo teste adicionado ou alterado para travar uma correção de bug DEVE ser validado
  removendo-se localmente a correção e confirmando que o teste falha; registre a verificação na seção `## Verificação negativa` do corpo do PR desde a abertura (um item por teste: o que foi removido e que o teste falhou; `Não se aplica: <motivo>` quando não couber; a resposta em thread de review fica restrita aos testes adicionados durante a correção da revisão). O gate `PR evidence` (`.github/workflows/pr-evidence.yml`, `scripts/pr_evidence.py`) falha o PR que altera arquivos de teste sem a seção preenchida e roda de novo ao editar o corpo.
- **(gate)** `record_usage`/`record_usage_safely` em `backend/app` DEVEM receber em `run_status` o status persistido do run ou do turno (`run.status.value`, `usage_service.turn_run_status(turn)`), nunca `msg.status` (nem um alias dele): o `finish_*` pode rebaixar o que o runner reportou. Uma chamada nova com `msg.status` quebra `test_usage_is_recorded_with_the_persisted_status` em `backend/tests/test_conventions.py`.

## Datas locais e fusos
- Toda rota/parser com `from`/`to`/`tz` DEVE usar a conversão de dias locais de `backend/app/services/local_days.py` e ter teste de datas extremas devolvendo 422 (nunca 500).
- **(gate)** Rotas com query `from`/`to` DEVEM constar em `COVERED_ROUTES` de `backend/tests/test_extreme_dates.py`; uma rota nova fora da lista quebra `test_routes_with_period_query_have_extreme_date_coverage` em `backend/tests/test_conventions.py`.
- **(gate)** Linhas de comando com `--from`/`--to`/`--tz` (módulos de `backend/app` com `add_argument`) DEVEM constar em `COVERED_CLIS`/`CLI_MAINS` de `backend/tests/test_extreme_dates.py`, que exige saída 2, mensagem clara e nenhum traceback para datas extremas e fuso inválido; um módulo novo fora da lista quebra `test_command_lines_with_period_options_have_extreme_date_coverage` em `backend/tests/test_conventions.py`.

## Budget
- Referência (Apple M2, 4 workers): suíte completa em ~70 s; por teste, setup ~12 ms e corpo ~110 ms em média.
- Nenhum teste deve passar de ~1 s sem justificativa. Hoje passa disso só um de concorrência real (`test_concurrent_first_reads_create_the_row_once`, 8 criações de projeto em paralelo).
