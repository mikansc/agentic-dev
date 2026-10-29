# PRD: Dashboard de Consumo do Claude

**Feature**: 020-claude-usage-dashboard | **Criado**: 2026-10-28 | **Status**: Decisões de produto fechadas (sessão de grilling)

Este documento fecha as decisões de produto. É a entrada para `speckit-specify`; esquema, contratos e protocolo ficam para `plan.md` e ADR.

---

## 1. Problema

Toda execução de agente da plataforma roda `claude -p --output-format stream-json` no runner local. O evento final `result` desse stream traz tokens (`usage`), custo estimado (`total_cost_usd`) e consumo por modelo (`modelUsage`), mas o runner descarta esses campos (`runner/agentic_runner/tools/agent_output.py`). Hoje não há como saber quanto a plataforma consome, nem quais agentes gastam mais.

## 2. Objetivos

1. **Visibilidade**: saber quanto foi consumido num período e onde (projeto, agente, modelo).
2. **Otimização**: identificar agentes caros por run e ver se uma edição do agente (nova versão) barateou ou encareceu a execução.

### Fora do v1 (evolução futura)

- Orçamento, limites de gasto e alertas.
- Exportação (CSV ou outra).
- Consumo exibido na entrega (por fase ou total).
- Consumo de sessões do Claude Code fora da plataforma (exigiria OpenTelemetry).
- Conversão para outras moedas.

## 3. O que conta como consumo

- **Entra**: toda execução do `claude` disparada pelo runner, ou seja, cada passo de agente de uma cadeia, tanto em colunas do Kanban (cards) quanto em pipelines de fase de entrega (cada passo é uma run, `agent_runs`), e cada turno do chat de refinamento de ideias (Discover, feature 019; `discover_turns`). Um filtro opcional de origem separa card, fase e discover.
- **Não entra**: uso fora da plataforma (Claude Code interativo, API direta).
- **Status considerados**: `success`, `failed` e `cancelled`. Runs `skipped` e `pending` ficam fora.

## 4. Dados capturados por run

| Dado | Origem | Observação |
|---|---|---|
| Tokens de input | `usage.input_tokens` | |
| Tokens de output | `usage.output_tokens` | |
| Tokens de cache read | `usage.cache_read_input_tokens` | |
| Tokens de cache write | `usage.cache_creation_input_tokens` | |
| Custo estimado (USD) | `total_cost_usd` | Calculado pelo CLI; a plataforma não mantém tabela de preços. |
| Modelo(s) usado(s) | `modelUsage` | O modelo **realmente** usado. O runner não passa `--model`, então o modelo configurado no agente pode não ser o que rodou. |
| Duração | `duration_ms` | Guardado; exibido só na tabela por agente. |
| Turnos | `num_turns` | Guardado; exibido só na tabela por agente. |
| Estado do consumo | derivado | `completo`, `parcial` ou `sem_dados` (ver §5). |

Os tokens ficam separados por tipo para permitir recálculo do custo no futuro.

## 5. Casos de borda

### 5.1 Run sem evento `result` (cancelada ou processo morto)

- O runner soma o `usage` de cada evento `assistant` durante a run.
- Se o `result` não chegar, a run é salva com esses tokens e marcada **consumo parcial**.
- O custo fica **nulo**: o CLI só calcula o custo no `result`, e a plataforma não estima custo por conta própria.

### 5.2 Agente com comando customizado

Um agente pode substituir o comando por algo que não emite `stream-json`. Nesse caso:

- A run é marcada **sem dados de uso**.
- Não soma tokens nem custo e não entra no cartão "Runs" nem no custo médio.
- Aparece na tabela por agente, numa coluna própria "sem dados" com a contagem.
- O dashboard mostra um aviso discreto quando há runs sem dados no período.

### 5.3 Agente excluído

A run sobrevive com `agent_id` nulo, e o `agent_snapshot` guarda nome e modelo. O dashboard agrupa essas runs pelo nome do snapshot com a marca **"(excluído)"**. Elas continuam somando nos totais e aparecem no filtro de agente.

### 5.4 Projeto excluído

As runs são apagadas em cascata, e o histórico de consumo do projeto some junto. **Decisão aceita**: o consumo vive em `agent_runs`, sem ledger separado. A interface de exclusão de projeto não precisa avisar no v1, mas o comportamento fica documentado.

### 5.5 Histórico anterior ao deploy

Sem backfill. O dashboard conta a partir do deploy e mostra **"Dados disponíveis desde DD/MM/AAAA"** (data da primeira run com consumo registrado).

## 6. Dashboard (`/usage`)

### 6.1 Acesso e navegação

- Página **global** (entre projetos), item "Consumo" no sidebar principal.
- Visível a **qualquer usuário logado**, sem permissão nova. É coerente com a plataforma, onde todo usuário vê todos os projetos.

### 6.2 Filtros

| Filtro | Valores |
|---|---|
| Período | Últimos 7 dias, últimos 30 dias (**padrão**), mês atual, intervalo customizado |
| Projeto | Todos (padrão) ou um projeto |
| Agente | Todos (padrão) ou um agente; a lista depende do projeto selecionado |
| Status | Opcional: success / failed / cancelled (padrão: todos) |

- As datas usam o fuso horário do navegador.

### 6.3 Cartões de topo

1. **Custo estimado total** (USD), rotulado "custo estimado (preço de API)". Um tooltip explica que, em assinatura Pro/Max, o valor não é o que foi cobrado.
2. **Tokens totais**, com a quebra input / output / cache read / cache write.
3. **Runs**: só runs com consumo (`completo` ou `parcial`).
4. **Custo médio por run**: custo total ÷ runs com custo conhecido (`completo`). Runs parciais não puxam a média para baixo.

### 6.4 Gráfico temporal

- Biblioteca: **Recharts** (nova dependência do frontend).
- Barras de **custo por dia**, empilhadas pelos **5 agentes de maior custo** no período, mais uma barra "outros".
- Há uma alternância **custo ⇄ tokens**.
- Granularidade: diária. Acima de 90 dias, semanal ou mensal (automático, sem escolha manual).

### 6.5 Tabela por agente

- Uma linha por agente, rotulada **"Agente · Projeto"**, porque agentes de projetos diferentes podem ter o mesmo nome. A ordem padrão é por custo, decrescente.
- Colunas: custo estimado, tokens (com quebra), runs, custo médio por run, duração média, turnos médios e "sem dados".
- **Expandir** a linha mostra o custo médio **por versão** do agente.

### 6.6 Quebra por modelo

Tabela ou bloco com custo e tokens por modelo realmente usado (`modelUsage`). Uma run com mais de um modelo contribui para cada um com a sua parte.

### 6.7 Estados vazios

- Sem runs no período: uma mensagem simples, sem gráfico vazio.
- Antes da primeira run com consumo: explica que os dados começam a ser coletados a partir de agora.

## 7. Consumo no card

No detalhe do card:

- **Por run de agente**: tokens (com quebra) e custo estimado, com a marca "parcial" ou "sem dados" quando aplicável.
- **Total do card**: soma de todas as runs do card, inclusive reexecuções e reinícios de passo.

Entregas **não** mostram consumo no v1.

## 8. Moeda e rótulos

- Só **USD**, sem conversão.
- Todo valor monetário é apresentado como **estimativa**, nunca como "custo" puro.

## 9. Requisitos não funcionais (produto)

- Um runner desatualizado, que não envia consumo, não pode quebrar a execução: a run é salva sem dados de uso. Se o protocolo do runner mudar de versão, isso fica a cargo do plano/ADR.
- O dashboard deve responder bem com filtros de até 1 ano de dados.

## 10. Registro de decisões

| # | Decisão | Escolha |
|---|---|---|
| Q1 | Objetivo do v1 | Visibilidade + otimização; orçamento/alertas fora |
| Q2 | Escopo | Tudo que passa pelo runner (cards + fases) |
| Q3 | Fonte do custo | `total_cost_usd` do CLI, rotulado como estimativa |
| Q4 | Cartões de topo | Custo, tokens por tipo, runs, custo médio |
| Q5 | Dimensões | Período, projeto, agente; quebra por agente e modelo; consumo no card |
| Q6 | Período | Atalhos 7d/30d/mês/custom (padrão 30d), barras diárias, fuso do navegador |
| Q7 | Run sem `result` | Tokens parciais, custo nulo, marca "parcial" |
| Q8 | Histórico | Sem backfill; aviso "dados desde" |
| Q9 | Moeda | Só USD |
| Q10 | Acesso | Página global `/usage`, todos os usuários logados |
| Q11 | Agente excluído | Nome do snapshot + "(excluído)" |
| Q12 | Projeto excluído | Histórico some junto (aceito) |
| Q13 | Gráficos | Recharts |
| Q14 | Versões | Agrupar por agente; custo por versão ao expandir |
| Q15 | Contagem | Runs com consumo; média só com custo conhecido; skipped/pending fora |
| Q16 | Card | Por run + total do card |
| Q17 | Entrega | Não mostra consumo no v1 |
| Q18 | Nomes | "Agente · Projeto" |
| Q19 | Série | Custo/dia empilhado top 5 agentes + outros; alternância custo ⇄ tokens |
| Q20 | Comando customizado | Marca "sem dados de uso" |
| Q21 | Conciliação de contagem | "Runs" só com consumo; coluna "sem dados" separada |
| Q22 | Exportação | Fora do v1 |
| Q23 | Discover (feature 019) | Entra no v1: turnos guardam consumo e somam nos totais; filtro de origem |

## 11. Próximos passos

1. `speckit-specify` usando este PRD como entrada.
2. `speckit-plan`, com ADR para a mudança de esquema em `agent_runs` e no payload `AGENT_RUN_FINISHED` (e a versão do protocolo do runner, se aplicável).
