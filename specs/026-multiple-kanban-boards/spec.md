# Feature Specification: Múltiplos quadros Kanban e Propriedades do projeto

**Feature Branch**: `026-multiple-kanban-boards`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "Quero ter a possibilidade de cadastrar mais de um quadro Kanban para um projeto. A ideia é que, pra cada quadro, eu consiga configurar agentes diferentes por coluna. Por exemplo, posso ter, em um projeto, um quadro Kanban para movimentação manual de cards e outro para fluxo executado por speckit. Quero que seja possível cadastrar quadros, alterar o título, adicionar/remover colunas (backlog não pode ser removida). Quero migrar a parte de pipelines para dentro de Propriedades do projeto [...] No item Kanban do dashboard [...] deve-se adicionar um seletor de quadro [...] Para as entregas que forem para estágio de Execução, os cards serão cadastrados sempre no board principal. Devemos adicionar um modal de aviso nesta etapa [...]" (decisões detalhadas na sessão de descoberta, consolidadas abaixo).

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Visualizar e alternar quadros no Kanban (Priority: P1)

Como membro de um projeto, quero escolher qual quadro Kanban vejo no dashboard. Assim acompanho fluxos diferentes (ex.: manual e speckit) do mesmo projeto, e posso compartilhar o link de um quadro específico.

**Why this priority**: É onde o valor de ter vários quadros aparece no dia a dia. Sem isso, os quadros extras existem, mas ninguém os enxerga.

**Independent Test**: Num projeto com dois quadros, abrir o Kanban, confirmar que o padrão aparece, trocar para o outro pelo seletor, copiar a URL, abri-la em outra aba e ver o mesmo quadro. Clicar em Voltar no navegador e voltar ao quadro anterior.

**Acceptance Scenarios**:

1. **Given** um projeto com quadros "Kanban - agentic-dev" (padrão, prefixo AD) e "Speckit" (prefixo SPEC), **When** o usuário abre o Kanban sem indicar um quadro na URL, **Then** vê o quadro padrão, e o seletor mostra o nome dele.
2. **Given** o Kanban aberto no padrão, **When** o usuário escolhe "Speckit" no seletor, **Then** o quadro exibido muda, a URL passa a indicar `?board=SPEC` e uma nova entrada é criada no histórico do navegador.
3. **Given** o Kanban em "Speckit", **When** o usuário escolhe o quadro padrão no seletor, **Then** a indicação de quadro sai da URL.
4. **Given** uma URL com `?board=XYZ`, sendo que XYZ não existe (ou foi excluído) no projeto, **When** o usuário a abre, **Then** vê o quadro padrão, a indicação some da URL sem criar entrada no histórico e aparece o aviso discreto "Quadro não encontrado; exibindo o padrão".
5. **Given** o Kanban exibindo "Speckit", **When** o usuário cria um card avulso por "Novo card", **Then** o card nasce no Backlog de "Speckit" com a chave SPEC-N.
6. **Given** o Kanban em "Speckit", **When** o usuário troca de projeto pelo seletor de projetos, **Then** o novo projeto abre no seu quadro padrão.
7. **Given** qualquer quadro, **When** o usuário vê um card, **Then** a chave do card (ex.: SPEC-7) aparece como um chip discreto no card e no cabeçalho do detalhe do card.

---

### User Story 2 - Cadastrar e editar quadros com colunas e agentes próprios (Priority: P1)

Como tech lead, quero criar quadros, dar nome, prefixo e descrição a cada um e configurar as colunas, com agentes e auto-avanço próprios por coluna. A tela segue o mesmo padrão visual de Fases da entrega.

**Why this priority**: É o pedido central. Sem cadastro e edição não existe um segundo quadro.

**Independent Test**: Em Propriedades > Quadros Kanban, criar o quadro "Speckit" com o prefixo SPEC, renomear uma coluna, adicionar uma coluna com um agente, reordená-la, ligar o auto-avanço, recarregar a página e conferir que tudo persistiu. Depois, mover um card nesse quadro e confirmar que os agentes configurados rodam.

**Acceptance Scenarios**:

1. **Given** a tela Quadros Kanban, **When** o usuário a abre, **Then** vê o botão "Novo quadro" e a lista de quadros com nome, descrição, prefixo e a tag "Padrão" no quadro padrão. O padrão vem primeiro e os demais seguem por data de criação.
2. **Given** o modal "Novo quadro", **When** o usuário digita o nome "Speckit flow", **Then** o campo de prefixo recebe uma sugestão (ex.: SF). O usuário pode alterá-la; letras viram maiúsculas automaticamente e caracteres que não são letras A–Z são rejeitados.
3. **Given** dados válidos no modal, **When** o usuário confirma, **Then** o quadro é criado com as 6 colunas padrão (Backlog, To Do, Doing, Review, Staging, Production), sem agentes. O auto-avanço inicial vem da configuração global e o usuário é levado à tela de edição do quadro.
4. **Given** um nome já usado por outro quadro do projeto, ou um prefixo já usado, **When** o usuário tenta criar, **Then** vê um erro no campo correspondente e nada é criado.
5. **Given** a tela de edição do quadro, **When** o usuário altera o título ou a descrição inline, **Then** a mudança é salva automaticamente e refletida na lista e no seletor do Kanban.
6. **Given** a tela de edição, **When** o usuário adiciona, renomeia, descreve ou reordena colunas, ou troca a cadeia de agentes ou o auto-avanço pelo card e modal da coluna, **Then** cada alteração é salva automaticamente, com o mesmo visual e comportamento dos cards de Fases da entrega.
7. **Given** a coluna Backlog, **When** o usuário a visualiza, **Then** ela pode ser renomeada e configurada, mas não pode ser removida nem movida e permanece sempre em primeiro.
8. **Given** a coluna final (Production nos quadros migrados e copiados), **When** o usuário a visualiza, **Then** ela pode ser renomeada e configurada, mas não pode ser removida nem movida e permanece sempre por último.
9. **Given** uma coluna livre sem cards ativos, **When** o usuário escolhe "Remover" e confirma, **Then** a coluna e seus agentes deixam o quadro.
10. **Given** uma coluna livre com 3 cards ativos, **When** o usuário tenta removê-la, **Then** a remoção é bloqueada com a mensagem de que há 3 cards ativos na coluna.
11. **Given** um quadro com 12 colunas, **When** o usuário tenta adicionar outra, **Then** a ação fica indisponível e o motivo é informado.
12. **Given** um card rodando numa coluna, **When** o usuário altera os agentes dessa coluna, **Then** a execução em curso segue com a cadeia antiga e a nova cadeia vale para as próximas execuções.

---

### User Story 3 - Propriedades do projeto com sidebar própria (Priority: P1)

Como membro do projeto, quero que "Propriedades" abra uma área própria, com sidebar no mesmo estilo de Configurações da conta, reunindo Geral, Consumo, Pipelines e Quadros Kanban. Assim a configuração do projeto fica num só lugar.

**Why this priority**: É o lugar onde a configuração de quadros (US2) vive, e também onde Pipelines passa a morar.

**Independent Test**: Clicar em "Propriedades" no dashboard, percorrer os quatro itens, confirmar que o conteúdo de cada um corresponde ao que existia antes e voltar ao dashboard pelo primeiro item.

**Acceptance Scenarios**:

1. **Given** o dashboard de um projeto, **When** o usuário olha a sidebar, **Then** o item "Pipelines" não aparece mais e "Propriedades" continua lá.
2. **Given** o dashboard, **When** o usuário clica em "Propriedades", **Then** a sidebar do dashboard dá lugar a uma sidebar própria com, nesta ordem: "Voltar ao dashboard", "Geral", "Consumo", "Pipelines", "Quadros Kanban". "Geral" vem selecionado.
3. **Given** a área de Propriedades, **When** o usuário abre "Geral" ou "Consumo", **Then** vê o mesmo conteúdo das antigas abas Geral e Consumo.
4. **Given** a área de Propriedades, **When** o usuário abre "Pipelines", **Then** vê as abas "Fases da entrega" e "Discover", sem a aba "Colunas do Kanban".
5. **Given** a área de Propriedades, **When** o usuário clica em "Voltar ao dashboard", **Then** volta ao dashboard do mesmo projeto com a sidebar do dashboard.

---

### User Story 4 - Aviso ao enviar uma entrega para Execução (Priority: P2)

Como tech lead, quero confirmar em qual quadro os cards da entrega serão criados antes de ir para Execução. Assim não me surpreendo quando o quadro padrão não é o que eu esperava.

**Why this priority**: Evita erro de expectativa num projeto com vários quadros. O fluxo funciona sem o aviso, mas fica menos seguro.

**Independent Test**: Com uma entrega aprovada na Lista de Tarefas, clicar para avançar, ver o modal com o nome do quadro padrão e a quantidade de cards. Cancelar e confirmar que a fase não mudou. Avançar de novo, confirmar e ver os cards no Backlog do quadro padrão.

**Acceptance Scenarios**:

1. **Given** uma entrega com a Lista de Tarefas aprovada (N tarefas), **When** o usuário clica para avançar para Execução, **Then** aparece um modal com "Os N cards serão criados no quadro '<nome do quadro padrão>'", com as ações Cancelar e Confirmar.
2. **Given** o modal aberto, **When** o usuário cancela, **Then** a entrega continua na Lista de Tarefas e nenhum card é criado.
3. **Given** o modal aberto, **When** o usuário confirma, **Then** a entrega vai para Execução e os N cards nascem no Backlog do quadro padrão, numerados com o prefixo dele.
4. **Given** uma entrega em Execução, **When** o usuário segue um atalho para o Kanban a partir das telas de entrega, **Then** abre o quadro padrão.

---

### User Story 5 - Trocar o quadro padrão e excluir quadros (Priority: P2)

Como tech lead, quero escolher qual quadro é o padrão e excluir quadros que não uso mais.

**Why this priority**: Faz parte do ciclo de vida dos quadros, mas não bloqueia o uso inicial.

**Independent Test**: Marcar "Tornar padrão" num segundo quadro, conferir a tag na lista e o quadro inicial no Kanban. Depois excluir o antigo quadro padrão, que agora é não-padrão e está sem cards ativos.

**Acceptance Scenarios**:

1. **Given** a edição de um quadro não-padrão, **When** o usuário marca o checkbox "Tornar padrão" e confirma o aviso, **Then** esse quadro passa a ser o único padrão. Os cards já existentes ficam onde estão, e as próximas idas à Execução e os próximos cards vinculados a entregas vão para ele.
2. **Given** a edição do quadro padrão, **When** o usuário vê o checkbox "Tornar padrão", **Then** ele aparece marcado e desabilitado.
3. **Given** um quadro não-padrão sem cards ativos, **When** o usuário escolhe "Excluir quadro" e confirma, **Then** o quadro, suas colunas, agentes, configurações e cards arquivados são apagados, e ele some da lista e do seletor.
4. **Given** um quadro não-padrão com cards ativos, **When** o usuário tenta excluí-lo, **Then** a exclusão é bloqueada com a quantidade de cards ativos.
5. **Given** o quadro padrão, **When** o usuário procura "Excluir quadro", **Then** a ação está indisponível, com a explicação de que é preciso tornar outro quadro padrão antes.

---

### User Story 6 - Operar quadros pelo MCP (Priority: P3)

Como usuário de um agente externo via MCP, quero listar os quadros e indicar em qual quadro leio, crio e configuro cards, além de referenciar cards pela chave legível.

**Why this priority**: Mantém a paridade do MCP. Sem isso, o MCP continua funcionando, mas só no quadro padrão.

**Independent Test**: Chamar `list_boards`, depois `get_kanban_board` com `board_id=SPEC`, `create_card` com `board_id=SPEC` e `get_card` com `card_id=SPEC-1` e `project_id`, e conferir os retornos.

**Acceptance Scenarios**:

1. **Given** um projeto com dois quadros, **When** o agente chama `list_boards`, **Then** recebe, para cada quadro, o id, o prefixo, o nome, a descrição e se é o padrão.
2. **Given** `get_kanban_board`, `create_card`, `set_column_auto_advance` ou `set_pipeline` no escopo de coluna, **When** a chamada não traz `board_id`, **Then** age no quadro padrão. **When** traz um id ou um prefixo válido, **Then** age nesse quadro.
3. **Given** `create_card` com `delivery_id` e um `board_id` de um quadro não-padrão, **When** a chamada é feita, **Then** volta um erro de validação explicando que cards vinculados a entregas só existem no quadro padrão.
4. **Given** uma tool que recebe `card_id`, **When** recebe uma chave como SPEC-7 junto com `project_id`, **Then** resolve o card. **When** recebe a chave sem `project_id`, **Then** volta um erro de validação.
5. **Given** `move_card`, **When** recebe a chave de uma coluna que não existe no quadro do card, **Then** volta um erro de validação.
6. **Given** `advance_delivery` para Execução, **When** a chamada é concluída, **Then** a resposta informa o nome e o id do quadro em que os cards foram criados, sem pedir confirmação.
7. **Given** qualquer resposta que traga cards, **When** é retornada, **Then** inclui a chave legível de cada card.

---

### Edge Cases

- **Migração**: cada projeto existente ganha o quadro padrão "Kanban - <nome do projeto>", com as 6 colunas atuais, seus agentes, o auto-avanço e todos os cards, inclusive os arquivados. Os cards recebem números por ordem de criação. Os históricos de execução e logs continuam associados à coluna e ao quadro corretos.
- **Prefixo derivado do nome do projeto** na migração e em projetos novos: usa as iniciais ou letras do nome em maiúsculas (ex.: agentic-dev → AD). Se colidir ou ficar com menos de 2 letras, completa para chegar a um prefixo válido e único. Um nome sem nenhuma letra A–Z usa um prefixo genérico válido (ex.: KB).
- **Sequência de cards**: excluir o card SPEC-7 não libera o número 7; o próximo card continua a sequência.
- **Coluna removida com cards arquivados**: os arquivados continuam consultáveis com a referência à coluna antiga. O nome exibido para essa coluna é o último nome conhecido ou, na falta dele, a chave.
- **Auto-avanço**: um card concluído com sucesso numa coluna com auto-avanço vai para a próxima coluna por posição no seu quadro. Na coluna final, uma execução com sucesso arquiva o card; uma coluna final sem agentes arquiva o card ao recebê-lo, como acontece hoje com Production.
- **Reordenação durante a execução**: se uma coluna é reordenada enquanto um card roda, o auto-avanço usa a ordem vigente no momento da conclusão.
- **Troca de padrão com entregas em Execução**: os cards já criados ficam no quadro antigo. Os atalhos de Execução das telas de entrega passam a abrir o novo padrão.
- **Quadro excluído aberto em outra aba**: a próxima ação nele falha com "quadro não encontrado". O Kanban com `?board=` desse quadro cai no padrão com o aviso.
- **Quadro de outro projeto**: `?board=` resolve só dentro do projeto atual. Um prefixo de outro projeto é tratado como inexistente.
- **Nome ou prefixo em edição simultânea**: vale a última gravação. Unicidade violada retorna erro no campo, sem sobrescrever o outro quadro.
- **Configuração global de auto-avanço**: chaves que não existem no novo quadro são ignoradas. As colunas copiadas usam as chaves padrão, então o mapa se aplica a elas.

## Requirements *(mandatory)*

### Functional Requirements

**Quadros**

- **FR-001**: O sistema MUST permitir que um projeto tenha um ou mais quadros Kanban, com exatamente um marcado como padrão a qualquer momento.
- **FR-002**: Cada quadro MUST ter nome obrigatório, com até 60 caracteres e único no projeto (sem diferenciar maiúsculas e minúsculas), e descrição opcional com até 160 caracteres.
- **FR-003**: Cada quadro MUST ter um prefixo legível, imutável após a criação, de 2 a 10 letras A–Z, armazenado em maiúsculas e único no projeto. O formulário de criação MUST sugerir um prefixo a partir do nome e converter a digitação para maiúsculas.
- **FR-004**: Um quadro novo MUST nascer com as 6 colunas padrão (Backlog, To Do, Doing, Review, Staging, Production), sem agentes. O auto-avanço de cada coluna vem da configuração global de auto-avanço para novos projetos.
- **FR-005**: Os usuários MUST poder marcar um quadro não-padrão como padrão, após confirmação. A marcação desmarca o padrão anterior e não move cards existentes.
- **FR-006**: Os usuários MUST poder excluir um quadro somente se ele não for o padrão e não tiver cards ativos, após confirmação. A exclusão MUST apagar colunas, agentes, configurações e cards arquivados do quadro.
- **FR-007**: A permissão para criar, editar, tornar padrão e excluir quadros e colunas MUST ser a mesma exigida hoje para editar pipelines.

**Colunas**

- **FR-008**: Cada quadro MUST ter suas próprias colunas, cada uma com chave imutável (única no quadro), nome (até 60 caracteres, único no quadro), descrição curta opcional (até 80 caracteres), posição, cadeia de agentes e auto-avanço.
- **FR-009**: Colunas criadas pelo usuário MUST receber uma chave gerada automaticamente no formato `c_<8 caracteres hexadecimais>`. As colunas padrão, migradas ou copiadas, MUST manter as chaves `backlog`, `todo`, `doing`, `review`, `staging` e `production`.
- **FR-010**: Todo quadro MUST ter duas colunas fixas: a inicial (Backlog), sempre primeira, e a final (Production nos quadros migrados e copiados), sempre última. As duas podem ser renomeadas e configuradas, mas não podem ser removidas nem movidas.
- **FR-011**: Os usuários MUST poder adicionar, renomear, descrever, reordenar (entre as colunas fixas) e configurar agentes e auto-avanço das colunas a qualquer momento, mesmo com cards no quadro.
- **FR-012**: O sistema MUST impedir a remoção de uma coluna livre que tenha cards ativos e informar quantos são. Cards arquivados MUST NOT bloquear a remoção e MUST manter a referência à coluna removida.
- **FR-013**: Um quadro MUST ter no máximo 12 colunas.
- **FR-014**: Alterações na cadeia de agentes de uma coluna MUST valer apenas para execuções iniciadas depois da alteração. Renomear uma coluna MUST refletir imediatamente.
- **FR-015**: Mover um card para uma coluna MUST disparar os agentes configurados para aquela coluna naquele quadro. O auto-avanço MUST levar o card à próxima coluna por posição no mesmo quadro.
- **FR-016**: A coluna final MUST manter o comportamento atual de Production: é o único lugar onde um card pode ser arquivado manualmente, uma execução bem-sucedida nela arquiva o card, e, sem agentes configurados, o card é arquivado ao entrar nela.

**Cards**

- **FR-017**: Todo card MUST pertencer a exatamente um quadro e MUST NOT ser movido para outro quadro.
- **FR-018**: Todo card MUST ter uma chave legível `PREFIXO-N`, em que N é um número sequencial por quadro, começa em 1, não tem zeros à esquerda e nunca é reutilizado.
- **FR-019**: A chave do card MUST aparecer como chip no card do Kanban e no cabeçalho do detalhe do card.
- **FR-020**: Cards vinculados a uma entrega MUST ser criados apenas no quadro que é o padrão no momento da criação. Quadros não-padrão só aceitam cards avulsos.

**Kanban do dashboard**

- **FR-021**: O Kanban MUST exibir um seletor com os quadros do projeto, no mesmo layout atual do quadro.
- **FR-022**: O quadro exibido MUST ser determinado pela query `board=<PREFIXO>` da URL. Sem a query, MUST ser exibido o quadro padrão.
- **FR-023**: Uma query que não corresponda a um quadro do projeto MUST resultar na exibição do quadro padrão, na remoção da query sem nova entrada no histórico e num aviso discreto "Quadro não encontrado; exibindo o padrão".
- **FR-024**: Trocar o quadro no seletor MUST criar uma nova entrada no histórico do navegador. Escolher o quadro padrão MUST remover a query.
- **FR-025**: Trocar de projeto MUST descartar a query de quadro.
- **FR-026**: "Novo card" no Kanban MUST criar o card no Backlog do quadro exibido.

**Propriedades do projeto**

- **FR-027**: O item "Pipelines" MUST ser removido da sidebar do dashboard do projeto.
- **FR-028**: Clicar em "Propriedades" MUST abrir uma área com sidebar própria, no estilo da área de Configurações da conta, com os itens nesta ordem: "Voltar ao dashboard", "Geral", "Consumo", "Pipelines", "Quadros Kanban".
- **FR-029**: "Geral" e "Consumo" MUST exibir o conteúdo das antigas abas Geral e Consumo de Propriedades.
- **FR-030**: "Pipelines" MUST exibir as abas "Fases da entrega" e "Discover". A configuração de colunas do Kanban MUST deixar de existir ali e passar para a edição de cada quadro.
- **FR-031**: "Quadros Kanban" MUST listar os quadros do projeto com nome, descrição, prefixo e a tag "Padrão", com o padrão primeiro e os demais por data de criação, e oferecer o botão "Novo quadro".
- **FR-032**: A edição de um quadro MUST ter endereço próprio identificado pelo prefixo e oferecer: título e descrição editáveis inline com salvamento automático, o checkbox "Tornar padrão", a ação "Excluir quadro" e a gestão de colunas com o mesmo visual e comportamento (card, modal, arrastar para reordenar, salvamento automático) dos cards de Fases da entrega.
- **FR-033**: Os endereços antigos de Pipelines e das abas de Propriedades MUST NOT ser redirecionados.

**Ida à Execução**

- **FR-034**: Na interface, avançar uma entrega da Lista de Tarefas para Execução MUST exibir um modal de confirmação informando a quantidade de cards e o nome do quadro padrão em que eles serão criados. Cancelar MUST manter a entrega na fase atual sem criar cards.
- **FR-035**: Atalhos das telas de entrega para o Kanban MUST abrir o quadro padrão.

**MCP**

- **FR-036**: O MCP MUST oferecer `list_boards`, que retorna para cada quadro o id, o prefixo, o nome, a descrição e se é o padrão.
- **FR-037**: `get_kanban_board`, `create_card`, `set_column_auto_advance`, `get_pipeline` e `set_pipeline` (escopo de coluna) MUST aceitar `board_id` opcional, com o id ou o prefixo do quadro. Sem `board_id`, MUST agir no quadro padrão.
- **FR-038**: As tools que recebem `card_id` MUST aceitar o id do card ou sua chave legível. Com a chave, `project_id` MUST ser obrigatório.
- **FR-039**: `move_card` MUST aceitar as chaves das colunas do quadro do card e rejeitar chaves que não pertençam a ele.
- **FR-040**: `advance_delivery` para Execução MUST NOT exigir confirmação adicional, e a resposta MUST informar o nome e o id do quadro em que os cards foram criados.
- **FR-041**: Respostas do MCP que retornam cards MUST incluir a chave legível de cada card.
- **FR-042**: Criar, editar e excluir quadros e colunas MUST NOT estar disponível pelo MCP nesta entrega.

**Migração**

- **FR-043**: Todo projeto existente MUST receber, sem perda de dados, um quadro padrão chamado "Kanban - <nome do projeto>", com prefixo derivado do nome do projeto, as 6 colunas atuais (mesmas chaves), seus agentes, auto-avanço e todos os cards (ativos e arquivados), numerados por ordem de criação.
- **FR-044**: Todo projeto criado depois desta entrega MUST nascer com um quadro padrão nos mesmos moldes.
- **FR-045**: Históricos de execução, logs e relatórios de entregas existentes MUST continuar consultáveis e corretos após a migração.

### Key Entities

- **Quadro Kanban**: pertence a um projeto. Tem id, prefixo (imutável, único no projeto), nome (único no projeto), descrição, indicador de padrão, data de criação e o próximo número de card.
- **Coluna do quadro**: pertence a um quadro. Tem chave imutável (única no quadro), nome, descrição, posição, se é fixa inicial ou final, auto-avanço e cadeia ordenada de agentes. É identificada globalmente pelo par quadro + chave.
- **Card**: passa a pertencer a um quadro e a ter um número sequencial, que forma a chave `PREFIXO-N`. Continua com a coluna atual (chave dentro do quadro) e, opcionalmente, a entrega, que só é permitida no quadro padrão vigente na criação.
- **Passo de pipeline de coluna**: o agente associado a uma coluna passa a referenciar o quadro e a chave da coluna.
- **Registro de execução e log de card**: passam a registrar o quadro além da chave da coluna.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário consegue criar um segundo quadro e deixá-lo pronto para uso (uma coluna nova com um agente) em menos de 3 minutos, sem sair da área de Propriedades.
- **SC-002**: Trocar o quadro exibido no Kanban exige no máximo 2 interações, e um link compartilhado abre o mesmo quadro para outro usuário em 100% dos casos.
- **SC-003**: Após a migração, 100% dos projetos têm exatamente um quadro padrão. 100% dos cards, agentes de coluna, configurações de auto-avanço e históricos existentes estão presentes e associados ao quadro padrão, sem diferença de contagem antes e depois.
- **SC-004**: Mover um card num quadro não-padrão dispara somente os agentes daquele quadro e coluna, verificável em 100% dos casos de teste com colunas homônimas em quadros diferentes.
- **SC-005**: Nenhuma entrega vai para Execução pela interface sem que o usuário tenha visto o nome do quadro de destino.
- **SC-006**: Todo o conteúdo antes acessível em Pipelines e nas abas de Propriedades continua acessível na nova área de Propriedades em no máximo 2 cliques a partir do dashboard.
- **SC-007**: Agentes via MCP conseguem operar em qualquer quadro informando apenas o prefixo, e as chamadas sem `board_id` continuam com o mesmo resultado de antes desta entrega.

## Assumptions

- A permissão para gerenciar quadros e colunas é a mesma exigida hoje para editar pipelines. Nenhum novo papel é criado.
- O padrão visual e de interação da edição de colunas é o mesmo dos cards unificados de Fases da entrega (feature 024), incluindo salvamento automático e reordenação por arrastar.
- A sugestão de prefixo usa as iniciais das palavras do nome. Se resultar em menos de 2 letras, usa as primeiras letras do nome. Colisões são resolvidas por ajuste até ficar único.
- O próximo número de card de cada quadro é mantido pelo próprio quadro e nunca diminui.
- O nome do quadro padrão migrado segue o formato "Kanban - <nome do projeto>" e, depois, pode ser renomeado como qualquer quadro.
- A configuração global "auto-avanço em novos projetos" continua indexada pelas chaves das colunas padrão e passa a valer também para quadros novos.
- A branch criada pelo runner, os relatórios e os logs continuam usando os identificadores atuais. A chave legível do card é só de exibição e de referência no MCP.
- Fora de escopo: mover cards entre quadros, CRUD de quadros e colunas via MCP, redirecionamento de endereços antigos e uso da chave do card em branches, relatórios e logs.
- **Dependência de governança**: o Princípio II da constituição cita as 6 colunas fixas (`Backlog` … `Production`). Esta entrega exige emendá-lo para colunas configuráveis por quadro, mantendo Backlog e a coluna final fixas. A mudança de esquema exige um ADR, conforme a seção Governance.
