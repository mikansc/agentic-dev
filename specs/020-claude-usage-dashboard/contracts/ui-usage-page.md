# Contract: Interface de Consumo

**Feature**: 020-claude-usage-dashboard

## Navegação

- Rota global `/usage` (dentro do `AppShell`, com `UsageLayout` no padrão de `SettingsLayout`).
- Item **"Consumo"** (ícone `lucide-react` `Gauge`) no `ProjectSidebar`, que leva a `/usage?project=<projeto atual>`.
- O sidebar de `/usage` mostra "Voltar" (para o projeto selecionado) e "Consumo".
- Título do documento: "Consumo".

## Estado na URL

`/usage?period=30d|7d|month|custom&from=YYYY-MM-DD&to=YYYY-MM-DD&project=<id>&agent=<key>&source=card|stage|discover&status=success,failed`

- O padrão é `period=30d`, sem os demais filtros. `from`/`to` só valem com `period=custom`.
- Trocar o projeto limpa `agent` se o agente não pertencer a ele.
- O fuso é `Intl.DateTimeFormat().resolvedOptions().timeZone`.

## Layout da página

1. **Barra de filtros**: período (atalhos + intervalo), projeto ("Todos os projetos" + lista), agente (de `GET /usage/agents`, rótulo "Agente · Projeto", "(excluído)" quando aplicável), origem, status.
2. **Aviso de cobertura**: "Dados disponíveis desde DD/MM/AAAA" (`data_since`). Quando houver `no_data_runs > 0`, um aviso discreto: "N execuções sem dados de uso (agentes com comando customizado ou runner desatualizado)".
3. **Cartões de topo** (4): Custo estimado · Tokens (total, com input/output/cache read/cache write abaixo) · Runs · Custo médio por run.
   - Todo valor monetário tem o rótulo "custo estimado (preço de API)" e um ícone de info com o tooltip: "Calculado pelo Claude Code com preços de API. Em assinatura Pro/Max não corresponde ao valor cobrado."
   - Formato: `US$ 12,84` (locale `pt-BR`, moeda USD); abaixo de US$ 0,01, mostra `< US$ 0,01`. Tokens com sufixo compacto (`9,87 mi`).
4. **Gráfico** (Recharts, carregado com `React.lazy`): barras empilhadas por `series_keys`, legenda "Agente · Projeto" e "Outros", alternância **Custo ⇄ Tokens**, tooltip com o valor de cada série e o total do bucket. O eixo X segue a granularidade (dia `DD/MM`, semana "sem. DD/MM", mês `MMM/AA`).
5. **Tabela por agente**: colunas Agente · Projeto, Custo, Tokens, Runs, Custo médio, Duração média, Turnos médios, Sem dados. Ordenada por custo desc. As linhas são expansíveis (botão com `aria-expanded`) e mostram uma subtabela de versões (Versão, Runs, Custo médio). Agente excluído aparece com a etiqueta "(excluído)".
6. **Quebra por modelo**: tabela Modelo, Custo, Tokens, com uma barra proporcional ao custo na própria célula (sem gráfico extra).

## Estados

| Estado | Exibição |
|---|---|
| Carregando | Skeleton nos cartões, no gráfico e nas tabelas |
| Sem consumo jamais (`data_since = null`) | Mensagem única: "Os dados de consumo começam a ser coletados a partir das próximas execuções de agentes." |
| Sem runs no período | Cartões zerados e mensagem "Nenhuma execução neste período", sem gráfico nem tabelas |
| Erro | Mensagem de erro com "Tentar de novo" |

## Card (US3)

Em `AgentRunList`, cada run com `usage` mostra:

- uma linha compacta: `US$ 0,42 · 9,8 mil tokens` (tooltip com input/output/cache read/cache write e modelos);
- a etiqueta "consumo parcial" (`state = partial`, sem custo) ou "sem dados de uso" (`state = none`).

No topo da lista, o **total do card** soma todas as runs, com a nota "inclui consumo parcial" quando houver alguma `partial`. Runs com `usage = null` não mostram nada.

## Testes (Vitest + Testing Library)

- Os filtros escrevem e leem a URL. Trocar o projeto limpa um agente que não pertence a ele.
- Os cartões formatam USD e tokens. O tooltip de estimativa está presente.
- Os estados vazios e de erro aparecem como descrito.
- As linhas da tabela expandem e mostram as versões. Agente excluído aparece com "(excluído)".
- A lista de runs do card mostra o consumo, as etiquetas e o total.
- O gráfico é testado só quanto a montagem e legenda (com o Recharts mockado).
