# Feature Specification: Dashboard de Consumo do Claude

**Feature Branch**: `020-claude-usage-dashboard`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "Dashboard de consumo do Claude (tokens e custo estimado) por período, global e por agente. Usar como entrada o PRD com todas as decisões de produto fechadas em specs/020-claude-usage-dashboard/prd.md."

> As decisões de produto estão fechadas em [prd.md](prd.md) (Q1–Q22). Esta spec as transforma em requisitos testáveis.

---

## Contexto atual

Cada agente de uma cadeia (coluna do Kanban ou fase de entrega) é executado pelo runner local e gera uma execução (run). Cada turno do chat de refinamento de ideias (Discover) também executa o agente de discover no runner. Ao terminar, a ferramenta do Claude informa quantos tokens foram consumidos e quanto isso custaria pelo preço de API. Hoje essa informação é descartada, então ninguém sabe:

- quanto a plataforma consumiu num período;
- quais projetos, agentes ou modelos concentram o gasto;
- se editar um agente o deixou mais barato ou mais caro.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ver o consumo total de um período (Priority: P1)

Um usuário abre a página **Consumo** e vê, para os últimos 30 dias, o custo estimado total, os tokens consumidos (input, output, cache read, cache write), o número de runs e o custo médio por run. Ele pode trocar o período para últimos 7 dias, mês atual ou um intervalo customizado, e filtrar por projeto.

**Why this priority**: É o objetivo de visibilidade, o motivo da feature. Sem os dados capturados e somados, nenhuma outra história existe.

**Independent Test**: Executar agentes em dois projetos, abrir a página Consumo e conferir que os totais batem com a soma das runs, inclusive ao filtrar por projeto e período.

**Acceptance Scenarios**:

1. **Given** runs concluídas nos últimos 30 dias, **When** o usuário abre a página Consumo, **Then** vê custo estimado total, tokens por tipo, número de runs e custo médio por run desse período.
2. **Given** runs em dois projetos, **When** o usuário filtra pelo projeto A, **Then** todos os números consideram só as runs do projeto A.
3. **Given** runs em datas diferentes, **When** o usuário escolhe um intervalo customizado, **Then** só as runs iniciadas nesse intervalo (no fuso do navegador) entram nos números.
4. **Given** qualquer valor monetário na página, **When** o usuário o vê, **Then** ele está rotulado como "custo estimado (preço de API)" e um tooltip explica que, em assinatura Pro/Max, não é o valor cobrado.
5. **Given** nenhuma run no período, **When** o usuário abre a página, **Then** vê uma mensagem de estado vazio, sem gráficos vazios.

---

### User Story 2 - Encontrar os agentes mais caros (Priority: P1)

O usuário vê uma tabela com uma linha por agente ("Agente · Projeto"), ordenada por custo, com tokens, número de runs, custo médio por run, duração média e turnos médios. Ao expandir uma linha, vê o custo médio por versão do agente. Um gráfico mostra o custo por dia, empilhado pelos 5 agentes mais caros do período e "outros", com alternância para tokens. Uma quebra mostra custo e tokens por modelo realmente usado.

**Why this priority**: É o objetivo de otimização (Q1). Junto com a US1, forma o MVP.

**Independent Test**: Executar dois agentes com custos diferentes, editar um deles (nova versão) e executá-lo de novo; conferir a ordem da tabela, o custo médio por versão e a quebra por modelo.

**Acceptance Scenarios**:

1. **Given** runs de vários agentes, **When** o usuário vê a tabela por agente, **Then** as linhas estão ordenadas por custo decrescente e rotuladas "Agente · Projeto".
2. **Given** dois agentes com o mesmo nome em projetos diferentes, **When** o usuário vê a tabela, **Then** eles aparecem como linhas distintas.
3. **Given** um agente com runs nas versões 1 e 2, **When** o usuário expande a linha, **Then** vê o custo médio por run de cada versão.
4. **Given** mais de 5 agentes com consumo no período, **When** o usuário vê o gráfico, **Then** cada dia mostra os 5 agentes de maior custo do período e uma faixa "outros" com o restante.
5. **Given** o gráfico em modo custo, **When** o usuário alterna para tokens, **Then** o mesmo gráfico passa a mostrar tokens.
6. **Given** um período maior que 90 dias, **When** o gráfico é exibido, **Then** as barras são agregadas por semana ou mês em vez de por dia.
7. **Given** runs que usaram modelos diferentes, **When** o usuário vê a quebra por modelo, **Then** cada modelo mostra seu custo e tokens; uma run com dois modelos contribui para ambos com a sua parte.
8. **Given** um projeto selecionado, **When** o usuário abre o filtro de agente, **Then** só aparecem agentes daquele projeto.

---

### User Story 3 - Ver o consumo no card (Priority: P2)

No detalhe de um card, cada run de agente mostra tokens e custo estimado, e o card mostra o total de todas as suas runs, inclusive reexecuções.

**Why this priority**: Dá contexto imediato no fluxo de trabalho, mas o dashboard já entrega o valor principal.

**Independent Test**: Executar a cadeia de um card, reiniciar um passo e conferir que cada run mostra seu consumo e que o total do card soma todas.

**Acceptance Scenarios**:

1. **Given** um card com runs concluídas, **When** o usuário abre o detalhe, **Then** cada run mostra tokens (com quebra) e custo estimado.
2. **Given** um card cuja cadeia foi reexecutada ou reiniciada a partir de um passo, **When** o usuário vê o total do card, **Then** ele soma todas as runs, antigas e novas.
3. **Given** uma run parcial ou sem dados, **When** ela aparece no card, **Then** traz a marca correspondente ("consumo parcial" ou "sem dados de uso").

---

### Edge Cases

- **Run cancelada ou interrompida antes do fim**: os tokens consumidos até o ponto da interrupção são registrados e a run fica marcada "consumo parcial", com custo desconhecido. Ela soma tokens e entra no número de runs, mas não entra no custo médio.
- **Agente com comando customizado que não informa consumo**: a run fica marcada "sem dados de uso", não soma tokens nem custo e não entra no cartão "Runs" nem no custo médio. Ela aparece na coluna "sem dados" da tabela por agente, e o dashboard mostra um aviso discreto quando há runs assim no período.
- **Agente excluído**: as runs dele continuam contando. Na tabela e no filtro, aparecem pelo nome que o agente tinha na run, com a marca "(excluído)".
- **Projeto excluído**: as runs do projeto e seu consumo deixam de existir e saem de todos os totais (aceito, Q12).
- **Runs anteriores à feature**: não têm consumo. A página informa "Dados disponíveis desde DD/MM/AAAA" com a data da primeira run com consumo registrado, ou explica que a coleta começa agora se ainda não houver nenhuma.
- **Runs puladas ou pendentes**: não entram em nenhum número.
- **Turno do Discover refeito a partir do histórico** (sessão não pôde ser retomada): o turno soma o consumo das duas execuções; se alguma não informou custo, o turno fica "consumo parcial".
- **Runner desatualizado** que não envia consumo: a execução continua normalmente e a run fica "sem dados de uso".
- **Run que atravessa a meia-noite**: conta no dia em que começou.

## Requirements *(mandatory)*

### Functional Requirements

**Captura**

- **FR-001**: O sistema MUST registrar, para cada run de agente (colunas do Kanban e fases de entrega) e para cada turno do chat de refinamento de ideias (Discover), os tokens de input, output, cache read e cache write, o custo estimado em USD informado pela ferramenta do Claude, os modelos usados com os tokens e o custo de cada um, a duração e o número de turnos.
- **FR-002**: O sistema MUST classificar o consumo de cada run como **completo** (informação final recebida), **parcial** (run interrompida; tokens acumulados até então, custo desconhecido) ou **sem dados** (nenhuma informação de consumo).
- **FR-003**: O sistema MUST registrar o modelo realmente usado na execução, não o modelo configurado no agente.
- **FR-004**: O sistema MUST NOT calcular custo por conta própria. O custo exibido é sempre o informado pela ferramenta do Claude, e runs parciais ficam com custo desconhecido.
- **FR-005**: A falta de informação de consumo MUST NOT fazer uma run falhar nem mudar seu status.

**Página Consumo**

- **FR-006**: O sistema MUST oferecer uma página "Consumo" global, acessível pelo menu principal a qualquer usuário autenticado.
- **FR-007**: A página MUST oferecer os filtros: período (últimos 7 dias, últimos 30 dias [padrão], mês atual, intervalo customizado), projeto (padrão: todos), agente (restrito ao projeto selecionado), origem (card, fase de entrega, discover; padrão: todas) e status da run (success, failed, cancelled; padrão: todos). As datas MUST seguir o fuso do navegador.
- **FR-008**: A página MUST exibir quatro indicadores: custo estimado total; tokens totais com a quebra por tipo; número de runs (consumo completo ou parcial); custo médio por run (custo total ÷ runs com consumo completo).
- **FR-009**: Todo valor monetário MUST estar em USD e rotulado como estimativa, com uma explicação sobre a diferença para a cobrança por assinatura.
- **FR-010**: A página MUST exibir um gráfico temporal do custo, empilhado pelos 5 agentes de maior custo do período mais "outros", com alternância para tokens. A granularidade é diária até 90 dias e semanal ou mensal acima disso.
- **FR-011**: A página MUST exibir uma tabela por agente, com rótulo "Agente · Projeto" e ordem decrescente de custo, e as colunas custo estimado, tokens (com quebra), runs, custo médio por run, duração média, turnos médios e quantidade de runs sem dados.
- **FR-012**: Cada linha da tabela por agente MUST poder ser expandida para mostrar o custo médio por run de cada versão do agente.
- **FR-013**: A página MUST exibir custo e tokens por modelo realmente usado.
- **FR-014**: Runs de agentes excluídos MUST aparecer pelo nome registrado na run, com a marca "(excluído)", e continuar contando nos totais.
- **FR-015**: A página MUST informar a data da primeira run com consumo registrado ("Dados disponíveis desde …") e mostrar um estado vazio quando não houver runs no período.
- **FR-016**: A página MUST mostrar um aviso discreto quando houver runs "sem dados de uso" no período filtrado.

**Card**

- **FR-017**: O detalhe do card MUST mostrar, em cada run de agente, os tokens (com quebra), o custo estimado e a marca de consumo parcial ou sem dados, quando aplicável.
- **FR-018**: O detalhe do card MUST mostrar o total de consumo somando todas as runs do card, inclusive reexecuções e reinícios.

**Fora do escopo (v1)**

- **FR-019**: Orçamento, alertas, exportação de dados, conversão de moeda, consumo exibido na entrega e consumo de uso do Claude fora da plataforma MUST NOT fazer parte desta entrega.

### Key Entities

- **Run de agente** (existente): uma execução de um passo de agente para um card ou para uma fase de entrega. Ganha os dados de consumo: tokens por tipo, custo estimado, consumo por modelo, duração, turnos e estado do consumo (completo, parcial ou sem dados). Já se relaciona com projeto, card ou entrega, agente (pode ficar vazio se o agente for excluído) e a cópia do agente no momento da run (nome, versão).
- **Turno do Discover** (existente): uma execução do agente de discover para uma ideia. Ganha os mesmos dados de consumo de uma run; não aparece no card.
- **Consumo por modelo**: parte do consumo de uma run atribuída a um modelo (modelo, tokens por tipo, custo estimado). Uma run pode ter mais de um.
- **Agregado de consumo** (derivado, não persistido): soma de runs por período, projeto, agente, versão, modelo ou dia, usada pela página e pelo card.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: 100% das runs concluídas depois do lançamento por agentes que usam o comando padrão têm consumo completo registrado.
- **SC-002**: O custo estimado total exibido para um período bate, sem diferença, com a soma dos custos que a ferramenta do Claude informou nas runs desse período.
- **SC-003**: Um usuário consegue responder "qual agente mais gastou neste mês?" em menos de 30 segundos a partir da página inicial.
- **SC-004**: A página Consumo mostra os resultados em até 2 segundos para um período de 1 ano de dados.
- **SC-005**: Nenhuma run falha ou muda de status por causa da captura de consumo (zero regressões na execução de agentes).

## Assumptions

- O comando padrão dos agentes continua sendo a ferramenta do Claude em modo de saída estruturada, que informa tokens, custo e modelos ao fim de cada execução e o uso parcial durante ela.
- O custo informado pela ferramenta é o preço de API. Em assinatura Pro/Max ele não é o valor cobrado, e por isso é sempre apresentado como estimativa.
- Todo usuário autenticado já vê todos os projetos, então ver o consumo não exige permissão nova.
- Runs anteriores ao lançamento não têm consumo, e não haverá recuperação de histórico.
- O consumo é guardado junto da run e some quando o projeto é excluído.
- A atribuição de uma run a um dia usa o horário de início no fuso do navegador do usuário.
- A biblioteca de gráficos escolhida (PRD Q13) é uma decisão de plano, não de requisito.
- Mudanças no protocolo do runner e no esquema do banco serão registradas em ADR, como pede a constituição.
