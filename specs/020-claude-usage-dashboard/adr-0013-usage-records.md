# ADR-0013: Registro de consumo do Claude por execução

**Status**: Aceito | **Data**: 2026-10-29 | **Feature**: 020-claude-usage-dashboard

## Contexto

O runner executa `claude -p --output-format stream-json` para cada passo de agente (cards e fases) e para cada turno do Discover. O evento `result` traz tokens, custo estimado e consumo por modelo, mas o runner descarta esses dados. A feature 020 precisa deles para um dashboard global de consumo, com quebras por agente, versão, modelo e dia (no fuso do usuário).

A constituição exige ADR para mudanças de esquema e de protocolo do runner.

## Decisão

1. **Protocolo**: `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` ganham o campo opcional `usage`. O runner o normaliza a partir do `result` (estado `complete`) ou, sem `result`, do `usage` dos eventos `assistant` com dedup por `message.id` (estado `partial`, sem custo). A versão do protocolo **continua 4**: a mudança é aditiva, um runner antigo resulta em "sem dados de uso" e um backend antigo ignora o campo (`extra="ignore"`).
2. **Esquema**: migração `0011_usage_records` cria as tabelas `usage_records` (1:1 com `agent_runs` **ou** `discover_turns`, `ON DELETE CASCADE`) e `usage_record_models` (consumo por modelo). Os campos usados na agregação ficam desnormalizados: projeto, origem, agente, nome e versão do agente, status e início. Não há backfill.
3. **Custo**: só o `total_cost_usd` do CLI. A plataforma não mantém tabela de preços. Os tokens por tipo e por modelo ficam guardados para permitir um recálculo futuro.
4. **Agregação**: `GET /usage/summary` busca linhas enxutas por período e agrega em Python com `zoneinfo`, no fuso enviado pelo navegador.

## Consequências

- Excluir um projeto apaga o histórico de consumo dele (decisão de produto Q12). Excluir um agente mantém o consumo, com nome e versão desnormalizados.
- Runs canceladas passam a reportar consumo parcial: o parser agora é criado por `_run_step` e sobrevive ao cancelamento.
- A agregação em Python acompanha bem o volume esperado (dezenas de milhares de execuções por ano). Se crescer muito, ela pode migrar para SQL ou para um rollup sem mudar o contrato da API.
- Princípio I intacto: os dados de consumo trafegam pela mesma conexão aberta pelo runner. Princípio V: os contratos novos têm testes pytest e Vitest.

## Alternativas rejeitadas

- **Colunas em `agent_runs` e `discover_turns`**: a agregação exigiria duas fontes e um `UNION`, e a quebra por modelo dependeria de JSON.
- **Ledger que sobrevive à exclusão do projeto**: contraria Q12.
- **Mensagem nova `RUN_USAGE` ou subir o protocolo para 5**: mais estado para ordenar, ou a recusa de runners que ainda funcionam.
- **OpenTelemetry do Claude Code**: exigiria um coletor e atributos por run, e não liga o consumo à run sem infraestrutura extra.
- **Tabela de preços própria**: manutenção contínua, e diverge do valor que o CLI informa.
