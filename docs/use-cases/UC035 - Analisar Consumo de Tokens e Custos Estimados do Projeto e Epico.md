# UC035 - Analisar Consumo de Tokens e Custos Estimados do Projeto e Épico

## 1. Visão Geral
- **ID:** UC035
- **Domínio:** Consumo de Tokens, Chamadas e Triagem
- **Objetivo:** Acompanhar o consumo de tokens (input, output, cache read e cache write) e o custo estimado em US$ das execuções do projeto (cards, geração de cards, turnos de Discover/Refinamento Técnico e normalizações estruturadas na plataforma) e por épico individual, com filtros persistidos na URL e preservação histórica após exclusões.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings/usage`, redirecionamento legado `/usage` → `LegacyUsageRedirect`, `EpicHeader` → consumo do épico), API REST (`GET /api/v1/usage/summary`, `GET /api/v1/usage/agents`, `GET /api/v1/projects/{project_id}/epics/{epic_id}/usage`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (membro ou administrador).
- **Atores Secundários:** Local Runner (envia `RunUsage` em `AGENT_RUN_FINISHED` e `DISCOVER_FINISHED`), Serviço `structured_output` (grava `UsageSource.BACKEND`).
- **Pré-condições de Permissão:** Qualquer usuário autenticado pode consultar o consumo do projeto e dos épicos.

## 3. Pré-condições
- Projeto (ou épico) existe.
- Pelo menos uma execução de agente (ou fallback estruturado de plataforma) ocorreu após a introdução do rastreamento de uso.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Painel exibe cartões de totais (`cost_usd`, tokens detalhados, `runs`, custo médio por execução, aviso para `no_data_runs`), série temporal empilhada pelos 5 agentes que mais gastaram (por dia, semana ou mês), tabela agregada por agente e versão (`"Agente · Projeto"` ou `"Agente · Global"` na visão consolidada multi-projeto), e quebra por modelo efetivo executado.
  - A tabela por agente/versão traz as colunas **Agente principal**, **Subagentes** e **Origem não identificada** (tokens por origem, `agents[].origin_split`). Quando o período tem chamadas sem a divisão, o painel mostra `Divisão por origem disponível desde <data>` (`origin_since`) ou `Divisão por origem: ainda sem dados.`.
  - Cabeçalho do épico (quando ativo) exibe tokens totais e custo estimado do épico (com aviso `"estimativa parcial"` quando há runs sem custo).
- **Em caso de falha:**
  - Filtros inválidos (datas invertidas ou timezone IANA desconhecida) retornam `422 validation_error`.

## 5. Fluxo Principal
1. O usuário acessa **Propriedades → Consumo** (`/projects/:id/settings/usage`).
2. O hook `useUsageFilters` lê/sincroniza os filtros na URL (período `from`/`to`, fuso horário do navegador `tz`, `agent`, `source` (`card`, `epic`, `discover`, `backend`), `status` e `epic_id`).
3. O frontend consulta `GET /api/v1/usage/agents?project_id=<id>`, a lista de épicos e `GET /api/v1/usage/summary` com os filtros selecionados.
4. O backend agrega os registros em `usage_records` e `usage_record_models`, calculando custo via `total_cost_usd` reportado pelo CLI (ou via `calculate_cost` pelos preços do catálogo de modelos quando aplicável a modelos externos/plataforma, sem cobrar tokens de cache).
5. `ProjectUsagePanel` renderiza `UsageCards`, gráfico lazy-loaded (`UsageChart` com Recharts empilhado pelos top 5 agentes), `UsageAgentTable` (detalhando custo médio por versão do agente) e `UsageModelTable` (por modelo realmente executado).
6. Ao abrir qualquer épico ativo (`EpicHeader`), o frontend consulta `GET /api/v1/projects/{project_id}/epics/{epic_id}/usage` somando Discover, geração de cards, cards vinculados e normalizações de plataforma daquele épico.

## 6. Fluxos Alternativos
- **FA01 - Redirecionamento de URL legada (`/usage`):**
  1. `LegacyUsageRedirect` redireciona links antigos para `/projects/:id/settings/usage` do projeto referido ou do último projeto acessado.
- **FA02 - Execuções interrompidas ou sem telemetria:**
  1. Execuções interrompidas antes do evento final registram tokens observados até o momento com `state = "partial"` e `cost_usd = null`.
  2. Execuções com comando customizado ou runners sem suporte gravam `state = "none"` (contabilizadas em `no_data_runs` e sinalizadas como `"sem dados de uso"`).
- **FA03 - Normalizações estruturadas da Plataforma (`UsageSource.BACKEND`):**
  1. Chamadas do fallback `Instructor`/`LiteLLM` em fluxos do projeto gravam `UsageRecord` com `source = "backend"`, estágio `structured_fallback`, associadas ao `project_id` e `epic_id`.
- **FA04 - Agentes globais na visão multi-projeto e filtrada por projeto:**
  1. Na visão sem filtro `project_id`, `/api/v1/usage/summary` e `/api/v1/usage/agents` consolidam cada agente global em uma única entrada (`is_global = true`, `project_id = null`, `project_name = null`), exibida como `"Nome · Global"` com tokens, custos e versões somados entre projetos.
  2. Quando `project_id` é informado, apenas as execuções daquele projeto são contabilizadas, mantendo `project_id` e `project_name` do projeto filtrado (`is_global = true`, rótulo `"Nome · Projeto"`).
  3. `UsageRecord.project_id` registra sempre o projeto da execução; se um agente global for excluído, seus registros históricos preservam a chave `deleted:<project_id>:<nome>` por projeto.

- **FA05 - Divisão por origem (agente principal × subagente):**
  1. Cada passo da chamada é gravado com a origem (`main` ou `subagent`) informada pelo Runner; a divisão por origem só existe para chamadas gravadas depois dessa captura, sem preenchimento retroativo.
  2. `main` e `subagent` somam os tokens das chamadas em que todos os passos têm origem; `unidentified` soma os **totais** das demais chamadas (não os passos), então a soma das colunas de origem pode diferir de `Tokens`. O painel exibe essa ressalva em nota.
  3. Chamada cortada no teto de 500 passos recebe o selo `parcial` e não tem origem identificada (`origin_reported = false`).
  4. Chamadas da Plataforma (`source = backend`) e sem dados de uso não entram em nenhuma coluna de origem; agente só com esse tipo de chamada fica com `origin_split = null` e células vazias.
  5. `origin_since` é a data da primeira chamada com a divisão; ignora período e filtros (só o projeto restringe) e o aviso só aparece quando há chamadas não identificadas no recorte.
- **FA06 - Tamanho das partes do prompt (sem tela):**
  1. As tentativas de execuções de **card** gravam, em `usage_record_prompt_parts`, só o tamanho em caracteres das seis partes do prompt (`agent`, `card`, `epic`, `instructions`, `handoff`, `chained`), sem conteúdo. Nenhuma API ou tela lê esses dados; o consumidor é a análise de remedição em linha de comando (`python -m app.analysis.remeasure`, somente leitura).

- **FA07 - Atalho para editar o agente em Consumo por agente e Métricas por coluna e passo:**
  1. Em **Consumo por agente** (`UsageAgentTable`), o nome do agente é um link inline para `?agent=<uuid>` em `/projects/:projectId/settings/agents`, montado por `agentEditPath(projectId, agentId)` (`frontend/src/routes/paths.ts`) e renderizado por `AgentEditLink` (`frontend/src/components/agents/AgentEditLink.tsx`); o link fica ao lado do botão de expandir versões, nunca dentro dele, e o sufixo `· Projeto`/`· Global` segue como texto.
  2. Em **Métricas por coluna e passo** (`HandoffMetricsPanel`), cada agente da coluna `Agentes` tem o nome como link, com versão e `(runs)` em texto, separados por vírgula; `Desconhecido` fica como texto.
  3. UUID ausente ou inválido (`null`, `column:<key>`, agente excluído ou chamada interna da plataforma) mantém o nome como texto, sem link; linhas de agentes excluídos nunca viram link, mesmo com id.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `404 not_found` | Épico ou projeto inexistente | Retorna erro de não encontrado. |
| `422 validation_error` | Intervalo de datas inválido (`from > to`) ou timezone `tz` inválida | Rejeita consulta com detalhes do campo inválido. |

## 8. Regras de Negócio
- **RN01:** O custo exibido é sempre rotulado como **custo estimado** (baseado em preços de API reportados pelo CLI ou cadastrados no catálogo de modelos, não refletindo faturamento fixo de assinaturas Pro/Max).
- **RN02:** Registros de consumo sobrevivem à exclusão de agentes (preservando `agent_name`), exclusão de épicos (`epic_id` vira `NULL`) e arquivamento; apenas a exclusão do projeto apaga seus registros de consumo.
- **RN03:** Sonda diagnóstica (`POST /settings/structured-output/test`) nunca grava consumo em `usage_records`.
- **RN04:** Um passo (card ou geração de cards) ou turno (Discover ou refinamento técnico) que acionou o modelo de fallback tem um `UsageRecord` por tentativa (`attempt_index` 1 para o principal e 2 para o fallback, únicos por `(agent_run_id, attempt_index)` ou `(discover_turn_id, attempt_index)`), cada um precificado pelo harness do próprio modelo; a tentativa principal falha entra em **Desperdício** com `run_status = "failed"`, enquanto a segunda recebe o status final do run/turno (`backend/app/models/usage.py`, `backend/alembic/versions/0065_discover_turn_fallback.py`, `backend/tests/test_card_fallback.py::test_fallback_keeps_single_run_and_records_usage_per_attempt_with_harness_pricing`).

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/usage/summary`, `GET /api/v1/usage/agents`, `GET /api/v1/projects/{project_id}/epics/{epic_id}/usage`.
- **Modelos / Tabelas Principais:** `usage_records` (inclui `origin_reported`, `main_*`, `subagent_*`), `usage_record_models`, `usage_record_steps` (`origin`), `usage_record_prompt_parts`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/usage.py`, `backend/app/api/v1/epics.py`, `backend/app/services/usage.py`, `backend/app/models/usage.py`, `backend/app/schemas/usage.py`, `frontend/src/components/usage/ProjectUsagePanel.tsx`, `frontend/src/components/usage/UsageCards.tsx`, `frontend/src/components/usage/UsageChart.tsx`, `frontend/src/components/usage/UsageAgentTable.tsx`, `frontend/src/components/usage/UsageModelTable.tsx`, `frontend/src/components/usage/labels.ts`, `backend/alembic/versions/0059_usage_step_origin.py`, `backend/alembic/versions/0060_usage_prompt_parts.py`, `backend/app/analysis/remeasure.py`, `specs/020-claude-usage-dashboard/contracts/usage-api.md`, `frontend/src/pages/LegacyUsageRedirect.tsx`, `backend/tests/test_card_fallback.py`.
- **Specs e ADRs Relacionados:** `specs/020-claude-usage-dashboard/spec.md`, `specs/020-claude-usage-dashboard/adr-0013-usage-records.md`, `specs/022-project-usage-in-settings/spec.md`, `docs/adr/293c413e-D1-coluna-epic-id-em-usagerecord-com-fk-set.md`, `docs/adr/293c413e-D2-registro-de-consumo-sobrevive-a-exclusao.md`, `docs/adr/4afdc702-D7-custo-calculado-pelo-backend-no-registro.md`, `docs/adr/49b8092f-D7-agregacao-de-agentes-globais-no-painel-d.md`, `docs/adr/f8e061c6-D3-origem-do-passo-capturada-pelo-runner-vi.md`, `docs/adr/f8e061c6-D4-persistencia-da-origem-coluna-por-passo.md`, `docs/adr/f8e061c6-D5-exibicao-da-divisao-por-origem-na-api-e.md`, `docs/adr/f8e061c6-D8-tamanho-das-partes-do-prompt-de-card-del.md`, `docs/adr/3d2a411e-D5-persistencia-em-discover-turns-e-unicida.md`.
