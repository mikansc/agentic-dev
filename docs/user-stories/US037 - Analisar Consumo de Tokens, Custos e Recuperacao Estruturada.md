# US037 - Analisar Consumo de Tokens, Custos e Recuperação Estruturada

## 1. Identificação e Enquadramento
- **ID:** US037
- **Épico / Domínio:** Observabilidade de Consumo, Triagem e Servidor MCP
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/projects/:projectId/settings/usage`, `LegacyUsageRedirect` `/usage`, `EpicHeader`), API REST (`GET /api/v1/usage/summary`, `GET /api/v1/usage/agents`, `GET /api/v1/projects/{project_id}/epics/{epic_id}/usage`)
- **Casos de Uso Relacionados:** [UC035](../use-cases/UC035%20-%20Analisar%20Consumo%20de%20Tokens%20e%20Custos%20Estimados%20do%20Projeto%20e%20Epico.md)

## 2. História de Usuário
> **Como** membro ou líder técnico acompanhando custos de IA no projeto,
> **Quero** visualizar tokens detalhados (entrada, saída, leitura/escrita em cache) e custo estimado em US$ por período, agente/versão, modelo efetivo, fonte (incluindo fallback estruturado na plataforma) e épico, com filtros persistidos na URL,
> **Para que** eu acompanhe o orçamento de uso ao longo do tempo e identifique quanto cada épico ou mudança de prompt/agente impactou o consumo mesmo após arquivamentos ou exclusões.

## 3. Contexto e Motivação
- Orquestração autônoma pode escalar custos rapidamente (`specs/020-claude-usage-dashboard`, `specs/022-project-usage-in-settings`, `specs/034`, `docs/adr/293c413e-*`, `docs/adr/4afdc702-D7`).
- Integrar o consumo nas Propriedades do projeto e consolidar por épico (inclusive retroativamente do Discover e do `structured_fallback`) oferece visibilidade sem lacunas.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Painel de consumo em **Propriedades → Consumo** com URL compartilhável
- **Dado** um projeto com registros em `usage_records`,
- **Quando** o usuário abre `/projects/:id/settings/usage` e ajusta período (`from`/`to`), `tz`, `agent`, `source` (`card`, `epic`, `discover`, `backend`), `status` ou `epic_id`,
- **Então** os filtros sincronizam na URL via `useUsageFilters` e o painel exibe cartões de totais (`cost_usd` estimado, tokens, `runs`, média, alerta de `no_data_runs`), série temporal empilhada pelos top 5 agentes (`UsageChart`), tabela por agente/versão e tabela por modelo efetivamente executado.

### CA02 - Custo consolidado no Épico e visibilidade da recuperação estruturada
- **Dado** um épico ativo que teve turnos no Discover, geração de cards, cards vinculados e acionamentos de fallback estruturado (`UsageSource.BACKEND` / `structured_fallback`),
- **Quando** o usuário visualiza o cabeçalho do épico (`GET .../epics/{epic_id}/usage`),
- **Então** vê a soma de tokens e custo estimado (rotulado com `"estimativa parcial"` quando houver runs `partial` ou `none`), incluindo chamadas de normalização `Instructor`/`LiteLLM`.

### CA03 - Resiliência histórica após edição ou exclusão de agentes e épicos
- **Dado** agentes editados/excluídos ou épicos excluídos (`UC024`),
- **Quando** os relatórios de consumo do projeto são consultados,
- **Então** os registros preservam `agent_name`, versão no momento da execução e sobrevivem à exclusão do épico (`epic_id = NULL`), apagando-se apenas se o próprio projeto for excluído.

### CA04 - Tokens por origem e aviso de desde quando
- **Dado** um projeto com chamadas do Claude gravadas com a origem dos passos e outras anteriores, sem ela,
- **Quando** o usuário consulta a tabela por agente/versão,
- **Então** vê os tokens do **Agente principal**, dos **Subagentes** e da **Origem não identificada** por agente, o selo `parcial` nas chamadas cortadas no teto de passos e, se o período tem chamadas sem a divisão, o aviso `Divisão por origem disponível desde <data>` (ou `ainda sem dados`).

### CA05 - Partes do prompt gravadas, sem tela
- **Dado** uma execução de card,
- **Quando** a tentativa termina com dados de uso,
- **Então** o tamanho em caracteres das seis partes do prompt é gravado (sem conteúdo) para a análise de remedição; não há tela nem API para isso.

### CA06 - Atalho para editar o agente a partir do Consumo
- **Dado** o painel **Propriedades → Consumo** com **Consumo por agente** e **Métricas por coluna e passo**,
- **Quando** o usuário clica no nome de um agente existente,
- **Então** navega para `?agent=<uuid>` em Propriedades → Agentes (link real do navegador); agentes excluídos, chamadas internas da plataforma e agentes `Desconhecido` permanecem como texto, e o link do nome não conflita com o botão de expandir versões.

## 5. Regras e Restrições de Negócio
- **RN01:** Valores financeiros exibem claramente o rótulo de **custo estimado** (via CLI ou `calculate_cost` pelos preços do catálogo de modelos, sem cobrar tokens de cache).
- **RN02:** Execuções interrompidas gravam `state = "partial"` (tokens observados, custo nulo); comandos customizados gravam `state = "none"` (sinalizadas como `"sem dados de uso"`).
- **RN03:** Sondas diagnósticas de extração estruturada (`US010`) nunca gravam consumo em `usage_records`.
- **RN04:** Passos com fallback acionado registram o consumo de cada tentativa em `UsageRecord` separado (`attempt_index` 1 principal, 2 fallback), cada um com o preço do próprio harness, e a aba **Respostas** soma as duas tentativas no total do card sem contar duas vezes (`backend/tests/test_card_fallback.py`).

- **RN05:** A origem de um passo nunca é presumida: sem origem informada, a chamada inteira fica em "origem não identificada". A soma das colunas de origem pode diferir de `Tokens`, porque a coluna não identificada soma totais de chamadas (`backend/app/schemas/usage.py`, `OriginTotals`).
- **RN06:** A divisão por origem não é retroativa: chamadas anteriores à captura, da Plataforma e do `agy` ficam sem ela.

## 6. Cenários de Borda e Segurança
- **CB01 - Parâmetros inválidos (`422 validation_error`):** Datas invertidas (`from > to`) ou timezone `tz` inválida são rejeitadas claramente.
- **CB02 - Links legados `/usage`:** `LegacyUsageRedirect` redireciona automaticamente para `/projects/:id/settings/usage`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Painel completo com filtros em URL, gráfico top-5 + tabelas por versão e modelo, soma no cabeçalho do épico, registros `UsageSource.BACKEND` e sobrevivência pós-exclusão.
- **Referências no Código:** `backend/app/api/v1/usage.py`, `backend/app/services/usage.py`, `backend/app/models/usage.py`, `frontend/src/components/usage/ProjectUsagePanel.tsx`, `frontend/src/components/usage/UsageChart.tsx`, `frontend/src/components/usage/UsageAgentTable.tsx`, `frontend/src/components/usage/labels.ts`, `backend/app/schemas/usage.py`, `backend/app/analysis/remeasure.py`, `frontend/src/pages/LegacyUsageRedirect.tsx`, `backend/tests/test_card_fallback.py`, `frontend/src/components/runs/AgentRunList.tsx`.
- **Specs e ADRs Associados:** `specs/020-claude-usage-dashboard/adr-0013-usage-records.md`, `specs/022-project-usage-in-settings/spec.md`, `specs/034-structured-output-recovery/spec.md`, `docs/adr/293c413e-D2-registro-de-consumo-sobrevive-a-exclusao.md`, `docs/adr/4afdc702-D7-custo-calculado-pelo-backend-no-registro.md`, `docs/adr/f8e061c6-D5-exibicao-da-divisao-por-origem-na-api-e.md`, `docs/adr/f8e061c6-D8-tamanho-das-partes-do-prompt-de-card-del.md`.
