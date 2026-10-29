# Research: Dashboard de Consumo do Claude

**Feature**: 020-claude-usage-dashboard | **Date**: 2026-10-29

Fatos levantados no código de `main` (merge da 019). Cada item: Decisão / Racional / Alternativas.

---

## R1. De onde vem o consumo no stream do Claude Code

**Fatos**: o comando padrão (`DEFAULT_AGENT_COMMAND` e `DISCOVER_AGENT_COMMAND`, `runner/agentic_runner/executor.py`) é `claude -p --output-format stream-json --verbose`. O evento final `type: "result"` traz:

- `usage`: `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`;
- `total_cost_usd`;
- `modelUsage`: um mapa `modelo → {inputTokens, outputTokens, cacheReadInputTokens, cacheCreationInputTokens, costUSD, …}`;
- `duration_ms` e `num_turns`.

Os eventos `type: "assistant"` trazem `message.id` e `message.usage`. Um mesmo `message.id` se repete em vários eventos (um por bloco de conteúdo), sempre com o mesmo `usage`.

**Decisão**: o `AgentOutputParser` ganha um acumulador de consumo.

- Durante a run, guarda o último `usage` visto **por `message.id`** (dedup) e o `message.model`.
- No `result`, substitui tudo pelos números finais: `usage`, `total_cost_usd`, `modelUsage`, `duration_ms`, `num_turns`. O estado vira `complete`.
- Sem `result` e com algum `usage` acumulado, o estado é `partial`: os tokens são a soma por mensagem, a quebra por modelo vem de `message.model` e o custo é nulo.
- No modo `raw` (comando customizado), ou em JSON sem nenhum `usage`, não há consumo, e o payload segue sem `usage` (o backend registra `none`).

**Racional**: o `result` é a fonte de verdade (FR-004). Somar `assistant` sem dedup contaria o mesmo turno várias vezes.

**Alternativas**: somar todo evento `assistant` (superconta); estimar custo parcial com tabela de preços (rejeitado no PRD Q3/Q7).

## R2. Consumo de runs canceladas

**Fato**: `_run_agent` cria o parser internamente. Num `CancelledError`, o parser se perde: `_run_step` fica com `parser = None` e o `AGENT_RUN_FINISHED` com `status=cancelled` sai sem dados.

**Decisão**: `_run_step` (e `_discover_attempt`) cria o `AgentOutputParser` e o passa para `_run_agent`. Assim, o `finally` que emite o resultado sempre tem acesso ao consumo acumulado, também em cancelamento e falha.

**Alternativas**: anexar o parser à exceção de cancelamento (frágil: `CancelledError` não é nossa).

## R3. Protocolo do runner: precisa subir versão?

**Fato**: `_Msg` tem `extra="ignore"` (`backend/app/schemas/ws_messages.py:26`). `RUNNER_PROTOCOL_VERSION = 4`.

**Decisão**: **não subir** a versão do protocolo. `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` ganham o campo opcional `usage: RunUsage | null`.

- Runner antigo com backend novo: sem `usage`, a run fica `none` ("sem dados de uso", FR-005).
- Runner novo com backend antigo: o campo é ignorado.

**Racional**: a mudança é aditiva e as duas combinações degradam bem. Subir a versão recusaria runners que ainda funcionam.

**Alternativas**: subir para 5 (recusa runners sem necessidade); mensagem nova `RUN_USAGE` (mais estado e mais ordem de eventos para tratar).

## R4. Onde guardar: colunas em `agent_runs` ou tabela própria

**Fatos**:

- `agent_runs` guarda runs de card e fase (`card_xor_delivery`).
- Turnos do Discover ficam em `discover_turns` e não criam `AgentRun` (`backend/app/models/discover.py:3`), mas têm `agent_id` e `agent_snapshot`.
- Os testes do backend rodam em SQLite (`batch_alter_table` nas migrações).

**Decisão**: tabela nova **`usage_records`**, 1:1 com a execução, mais a tabela filha **`usage_record_models`** (consumo por modelo).

- `usage_records` tem FK `agent_run_id` **ou** `discover_turn_id` (XOR, `ON DELETE CASCADE`) e campos desnormalizados para a agregação: `project_id`, `source` (card/stage/discover), `agent_id`, `agent_name`, `agent_version`, `run_status`, `occurred_at` (início da execução).
- Os campos de consumo são `state`, os quatro tipos de token, `cost_usd`, `duration_ms` e `num_turns`.

**Racional**:

- Uma tabela agrega as três origens numa consulta só.
- A cascata mantém a decisão Q12 (excluir projeto apaga o consumo).
- A quebra por modelo em tabela permite somar sem consultar JSON (portável entre SQLite e Postgres).
- Desnormalizar nome e versão do agente evita ler `agent_snapshot` (JSON) na agregação, e os agentes excluídos (Q11) saem prontos.

**Alternativas**:

- Colunas em `agent_runs` e em `discover_turns`: duas consultas e um `UNION`.
- `model_usage` em JSON na run: agregação por modelo em Python ou com SQL específico de Postgres.
- Ledger que sobrevive à exclusão do projeto: rejeitado em Q12.

## R5. Agregação por dia no fuso do navegador

**Decisão**:

- O endpoint recebe `tz` (IANA, ex.: `America/Sao_Paulo`) e o intervalo como datas locais (`from`, `to`, inclusivos).
- O serviço converte o intervalo para UTC, busca **linhas enxutas** de `usage_records` (com índice em `occurred_at`) e agrega em Python com `zoneinfo`: totais, série, agentes, versões e modelos, numa passada.
- Granularidade: dia até 90 dias; semana (segunda-feira) de 91 a 366 dias; mês acima disso.

**Racional**:

- É correto para qualquer fuso, inclusive com meia hora e horário de verão.
- Funciona igual em SQLite (testes) e Postgres.
- O volume esperado (dezenas de milhares de execuções por ano) é agregado bem abaixo dos 2 s do SC-004.

**Alternativas**: `date_trunc(... AT TIME ZONE)` no Postgres (não roda nos testes SQLite e espalha SQL por dialeto); tabela de rollup diário (fixa o fuso em UTC e acrescenta um job). Se o volume crescer, a agregação pode migrar para SQL sem mudar o contrato.

## R6. Identidade do agente na agregação

**Decisão**:

- Chave do agente: `agent_id` quando existe. Se o agente foi excluído (`agent_id` nulo), a chave é `deleted:<project_id>:<agent_name>`.
- O rótulo é `agent_name · project_name`, com `deleted=true` para a marca "(excluído)".
- Versões são agrupadas por `agent_version` (do snapshot no momento da execução).

**Racional**: cumpre Q11 e Q18. Dois agentes excluídos com o mesmo nome no mesmo projeto viram uma linha só, o que é aceitável e raro.

## R7. Contagens e média (FR-008, Q15, Q21)

**Decisão**: entram no registro só execuções finalizadas (`success`, `failed`, `cancelled`). Runs `pending`/`skipped` não geram `usage_records`.

| Número | Fórmula |
|---|---|
| `runs` | registros com `state ∈ {complete, partial}` |
| `cost_usd` | soma de `cost_usd` (só `complete` tem valor) |
| `avg_cost_per_run` | `cost_usd ÷ count(state = complete)`; nulo se zero |
| `no_data_runs` | registros com `state = none` |
| Tokens | soma por tipo sobre `complete` e `partial` |
| `data_since` | menor `occurred_at` com `state ≠ none` (global, ignora filtros) |

## R8. Biblioteca de gráficos

**Decisão**: **Recharts 3.x** (PRD Q13), num único componente `UsageChart` (barras empilhadas, `Tooltip`, `Legend`).

- As cores das 5 séries + "outros" vêm do tema do styled-components.
- O gráfico é carregado com `React.lazy` na rota `/usage`, para não pesar no bundle inicial.

**Racional**: biblioteca madura, declarativa em React, sem CSS global (compatível com o Princípio IV, que proíbe Tailwind mas não bibliotecas de gráficos).

**Alternativas**: SVG próprio (tooltip e responsividade feitos à mão); Chart.js (imperativo, canvas).

## R9. Navegação até a página global

**Fato**: o sidebar só tem dois modos, seções do projeto (`ProjectSidebar`) e configurações (`SettingsSidebar`). Não existe navegação global (`frontend/src/components/layout/Sidebar.tsx`).

**Decisão**:

- Rota global `/usage` com `UsageLayout` (mesmo padrão de `SettingsLayout`: mantém o status do projeto selecionado na navbar).
- Item **"Consumo"** no `ProjectSidebar`, que leva a `/usage?project=<id atual>`, já filtrado pelo projeto e com a opção "Todos os projetos" no filtro.
- Na rota `/usage`, o sidebar mostra "Voltar" e "Consumo" (padrão do `SettingsSidebar`).
- Os filtros ficam na query string (`period`, `from`, `to`, `project`, `agent`, `source`, `status`), para que um link copiado reproduza a mesma visão.

**Racional**: é o ponto de entrada que o usuário já usa. A página continua global (Q10) e o filtro vem pré-aplicado.

**Alternativas**: item no menu do usuário (pouco visível); aba por projeto (rejeitado em Q10).

## R10. Consumo no card (US3)

**Fato**: o detalhe do card lista runs via `GET /cards/{id}/runs` → `AgentRunRead` (`AgentRunList.tsx`). A lista já inclui runs de reexecuções e reinícios.

**Decisão**:

- `AgentRunRead` ganha `usage: RunUsageRead | null`, carregado do `usage_records` 1:1 (com os modelos).
- O total do card é calculado no frontend somando a lista. O custo total só é exibido se houver ao menos uma run `complete`; runs parciais marcam o total com "inclui consumo parcial".
- O broadcast de runs via WebSocket (`_broadcast_runs`) passa a levar o `usage`, para o card atualizar em tempo real.

**Alternativas**: endpoint `/cards/{id}/usage` (mais uma requisição para algo que já está na lista).

## R11. Discover: como um turno vira registro

**Fato**: um turno pode rodar o `claude` duas vezes, quando a sessão não é encontrada e o turno é refeito a partir do histórico (`session_reset`, R3 da 019).

**Decisão**: o runner soma o consumo das tentativas do turno.

- O estado é `complete` só se todas as tentativas forem `complete`. Se alguma for `partial`, o turno é `partial` com custo nulo.
- Se nenhuma tiver dados, não há `usage`.
- O `DISCOVER_FINISHED` leva o `usage` somado. O backend cria `usage_records` com `source=discover` e o `agent_id`/`agent_snapshot` do turno.

## R12. Fora do escopo técnico do v1

- **Ferramenta MCP de consumo**: o MCP espelha ações de produto. Uma `get_usage_summary` read-only fica como evolução (PRD §2).
- **Recálculo de custo com tabela de preços**: os tokens por tipo e por modelo ficam guardados para permitir isso depois (PRD Q3).
