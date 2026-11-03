# Feature Specification: Épicos no lugar de Entregas

**Feature Branch**: `029-epics-replace-deliveries`

**Created**: 2026-11-02

**Status**: Draft

**Input**: User description: "Substituir o fluxo de Entregas (stepper com fases configuráveis) por Épicos: um contêiner leve com PRD, épico técnico (decisões técnicas ligadas a requisitos, aprovadas uma a uma), cards vinculados, progresso e relatório. O épico técnico nasce num chat técnico no modelo do Discover; a aprovação cria uma feature branch com as ADRs, os cards são gerados no Backlog, cada card mergeia na feature branch e o épico conclui quando o PR de feature é mergeado na main."

## Contexto e motivação

O fluxo de Entregas atual guia a ideia por um stepper de fases configuráveis (Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas, Execução), cada uma com aprovação e avanço manual. Na prática:

- tudo fica concentrado numa tela, o que faz o processo parecer simples demais e dispensável;
- o mesmo trabalho é acompanhado em dois lugares (a Entrega e o Kanban);
- há gates de aprovação demais, um por fase.

Com o Discover (ideia → PRD) e o Kanban (quadros, colunas com agentes, handoff), o que falta é um artefato que documente as **decisões de engenharia** ligadas aos **requisitos de produto** e que agrupe o trabalho de uma ideia do PRD até o merge na main. O Épico cumpre esse papel sem duplicar o Kanban.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Épico como contêiner do trabalho de uma ideia (Priority: P1)

Ao confirmar uma ideia no Discover, o usuário passa a ter um **Épico** (e não mais uma Entrega). A página do épico tem três abas: **Produto** (o PRD), **Técnico** (o épico técnico) e **Tarefas** (progresso dos cards vinculados e atalho para o Kanban filtrado pelo épico). A lista de épicos do projeto substitui a lista de Entregas, com abas Ativos e Arquivo. As Entregas existentes aparecem como épicos, com seu conteúdo e cards preservados.

**Why this priority**: É a base de tudo: sem o contêiner não há onde morar o épico técnico, a aprovação nem a rastreabilidade. Sozinha, já elimina o stepper confuso e o trabalho em dois lugares.

**Independent Test**: Confirmar uma ideia no Discover e verificar que um épico é criado com o PRD na aba Produto, a aba Técnico vazia aguardando o refinamento e a aba Tarefas sem cards. Abrir um projeto com Entregas antigas e verificar que elas aparecem como épicos com PRD, conteúdo técnico e cards preservados.

**Acceptance Scenarios**:

1. **Given** uma ideia com PRD em revisão no Discover, **When** o usuário confirma a ideia, **Then** é criado um épico com o PRD aprovado (registrando quem confirmou e quando), e o usuário é levado à página do épico na aba Produto.
2. **Given** um épico com cards vinculados, **When** o usuário abre a aba Tarefas, **Then** vê o total de cards, quantos estão em cada coluna e quantos foram concluídos, e um atalho que abre o Kanban filtrado pelos cards desse épico, sem reproduzir as colunas na própria página.
3. **Given** um projeto com Entregas criadas antes desta mudança, **When** a migração é aplicada, **Then** cada Entrega vira um épico: o conteúdo da fase Discovery vira o PRD, o conteúdo das fases Estudos Técnicos e Decisões Técnicas vira o texto do épico técnico (sem decisões estruturadas), os cards continuam vinculados e Entregas arquivadas continuam arquivadas com seu relatório.
4. **Given** um projeto qualquer, **When** o usuário navega pelo app, **Then** não há mais o termo "Entrega", nem a aba de configuração de fases, nem o stepper de fases; o termo usado é "Épico".
5. **Given** o servidor MCP, **When** um cliente lista as tools, **Then** existem tools de épico (criar, ler, listar, arquivar, ler relatório e as ações dos fluxos abaixo) e não existem mais as tools de entrega, fases e pipelines por fase.

---

### User Story 2 - Refinar o épico técnico num chat (Priority: P1)

Na aba Técnico, o usuário inicia o refinamento técnico. Abre-se um chat igual ao do Discover: o agente técnico, executado no runner local com leitura do código do repositório, lê o PRD, responde em texto ou com perguntas estruturadas sobre trade-offs. Quando o usuário fecha o refinamento, o agente gera o épico técnico: um resumo arquitetural e uma **lista de decisões técnicas**, cada uma com título, descrição, requisitos do PRD que atende, trade-offs considerados, impactos e, quando houver, a ADR completa correspondente.

**Why this priority**: É o artefato que justifica o épico existir: documentar decisões de engenharia ligadas a requisitos de produto.

**Independent Test**: Num épico com PRD, iniciar o refinamento técnico, responder a uma rodada de perguntas estruturadas, fechar e verificar que a aba Técnico mostra o resumo e a lista de decisões, cada uma ligada a pelo menos um requisito do PRD.

**Acceptance Scenarios**:

1. **Given** um épico com PRD aprovado e sem épico técnico, **When** o usuário clica em "Iniciar refinamento técnico", **Then** abre-se o chat técnico e o agente envia a primeira resposta tendo lido o PRD e o código do repositório.
2. **Given** o chat técnico em andamento, **When** o agente precisa de uma decisão, **Then** ele usa perguntas estruturadas no mesmo formato do Discover (opções com descrição, recomendada destacada, campo "Outro", seleção única ou múltipla).
3. **Given** o chat técnico com conversa, **When** o usuário clica em "Fechar refinamento", **Then** o agente gera o épico técnico e a aba Técnico passa a exibir o resumo arquitetural e a lista de decisões, todas com o seletor de aprovação em "Aprovado".
4. **Given** uma decisão gerada, **When** o usuário a lê, **Then** vê quais requisitos do PRD ela atende, os trade-offs, os impactos e, se houver, a ADR completa.
5. **Given** o agente está processando, **When** o usuário clica em "Interromper", **Then** o turno é cancelado como no Discover e a conversa pode continuar.

---

### User Story 3 - Aprovar decisão por decisão (Priority: P1)

A aba Técnico lista cada decisão com um seletor **Aprovado** (padrão) / **Revisar**. Marcar "Revisar" abre um campo de comentário opcional ao lado da decisão. No fim da lista há um único botão cujo rótulo depende das escolhas: com todas aprovadas, **"Aprovar épico"**; com alguma em revisão, **"Enviar N para revisão"**. Enviar para revisão reabre o mesmo chat técnico, com o histórico preservado e escopo reduzido às decisões marcadas e seus comentários; ao fechar a rodada, o agente reescreve essas decisões e a lista volta para aprovação. Se a revisão impactar uma decisão já aprovada, o agente pode alterá-la; ela volta com o selo **"alterada nesta rodada"** e a diferença em relação à versão anterior, mantendo "Aprovado" como padrão.

**Why this priority**: É o gate humano explícito que libera a execução, com granularidade por decisão e sem gates por fase.

**Independent Test**: Num épico técnico com três decisões, marcar uma como "Revisar" com comentário, enviar, responder à rodada, fechar e verificar que a decisão foi reescrita e as outras ficaram intactas; depois, com todas aprovadas, clicar em "Aprovar épico" e verificar o registro de quem aprovou e quando.

**Acceptance Scenarios**:

1. **Given** um épico técnico recém-gerado, **When** a aba Técnico é exibida, **Then** todas as decisões estão em "Aprovado" e o botão diz "Aprovar épico".
2. **Given** a lista de decisões, **When** o usuário marca duas como "Revisar", **Then** um campo de comentário opcional aparece ao lado de cada uma e o botão passa a dizer "Enviar 2 para revisão".
3. **Given** decisões marcadas para revisão, **When** o usuário clica em "Enviar N para revisão", **Then** o chat técnico reabre com o histórico anterior e o agente recebe apenas essas decisões e os comentários, conduzindo a rodada com perguntas estruturadas.
4. **Given** uma rodada de revisão em andamento, **When** o usuário fecha a rodada, **Then** as decisões revisadas são reescritas como nova versão, voltam para a lista em "Aprovado" e a versão anterior fica no histórico da decisão.
5. **Given** uma rodada em que o agente alterou uma decisão que não estava em revisão, **When** a lista volta, **Then** essa decisão exibe o selo "alterada nesta rodada" e a diferença em relação à versão anterior, com o seletor em "Aprovado".
6. **Given** todas as decisões em "Aprovado", **When** o usuário clica em "Aprovar épico", **Then** o sistema pede o quadro de destino dos cards (com o quadro padrão pré-selecionado), registra a aprovação com autor e data e inicia a preparação da execução (User Story 4).
7. **Given** um épico já aprovado, **When** o usuário marca uma decisão como "Revisar" e envia, **Then** a aprovação do épico fica invalidada até um novo "Aprovar épico"; cards existentes não são alterados.

---

### User Story 4 - Da aprovação aos cards, com rastreabilidade (Priority: P2)

Ao aprovar o épico, o sistema cria uma **feature branch** do épico no repositório contendo as ADRs das decisões aprovadas (somente as versões finais), abre um **PR de feature** dessa branch para a main e aciona um agente que gera os cards direto no Backlog do quadro escolhido. Cada card indica quais requisitos e decisões atende. O usuário ajusta os cards no Backlog com as ações já existentes (editar, excluir).

**Why this priority**: Conecta o planejamento à execução. Depende das histórias anteriores para ter o que gerar.

**Independent Test**: Aprovar um épico com duas decisões, escolher um quadro não padrão e verificar: a feature branch existe com duas ADRs, o PR de feature está aberto para a main, os cards aparecem no Backlog do quadro escolhido e cada card cita requisitos e decisões.

**Acceptance Scenarios**:

1. **Given** um épico aprovado, **When** a preparação termina, **Then** existe uma feature branch do épico com uma ADR por decisão que tenha ADR, no diretório de ADRs do repositório, e um PR de feature aberto para a main com link na página do épico.
2. **Given** a feature branch criada, **When** o agente de geração de cards termina, **Then** os cards estão no Backlog do quadro escolhido, vinculados ao épico, cada um citando os requisitos do PRD e as decisões técnicas que atende.
3. **Given** cards gerados, **When** o usuário abre um deles, **Then** consegue navegar para o épico e para as decisões citadas.
4. **Given** um épico reaprovado após uma revisão, **When** o usuário pede "Gerar cards para as mudanças", **Then** o agente gera cards apenas para o que mudou nas decisões, sem alterar os existentes; sem esse pedido, nenhum card novo é criado.
5. **Given** um épico reaprovado, **When** a aprovação é registrada, **Then** as ADRs na feature branch são atualizadas para as versões finais das decisões alteradas.

---

### User Story 5 - Execução na feature branch e conclusão pelo PR (Priority: P2)

Os cards de um épico executam a partir da feature branch, não da main. Cada card abre um PR para a feature branch e, ao chegar à coluna final do quadro, esse PR é mergeado automaticamente. Se houver conflito, o card volta ao agente para resolvê-lo. Quando todos os cards do épico terminam, o PR de feature fica pronto para revisão com o relatório do épico no corpo. O épico só é concluído quando esse PR é mergeado na main; depois pode ser arquivado manualmente.

**Why this priority**: Fecha o ciclo com a main como fonte da verdade e concentra a revisão humana pesada num único PR.

**Independent Test**: Num épico com dois cards, levar ambos até a coluna final e verificar que seus PRs foram mergeados na feature branch, que o PR de feature ficou pronto com o relatório e que, após o merge desse PR na main, o épico aparece como concluído.

**Acceptance Scenarios**:

1. **Given** um card de épico entrando numa coluna com agentes, **When** o runner prepara o espaço de trabalho, **Then** ele parte do estado atual da feature branch do épico.
2. **Given** um card de épico cujo agente produziu mudanças, **When** o trabalho do card é publicado, **Then** é aberto um PR do card para a feature branch, com link no card.
3. **Given** o PR de um card sem conflitos, **When** o card chega à coluna final, **Then** o PR é mergeado automaticamente na feature branch.
4. **Given** o PR de um card com conflito com a feature branch, **When** o card chega à coluna final, **Then** o merge não acontece, o card volta para a coluna do agente com a indicação de conflito e o agente é acionado para resolvê-lo.
5. **Given** todos os cards do épico concluídos, **When** o último PR de card é mergeado, **Then** o PR de feature é marcado como pronto para revisão com o relatório do épico no corpo.
6. **Given** o PR de feature pronto, **When** ele é mergeado na main, **Then** o épico passa a "Concluído"; se o PR for fechado sem merge, o épico continua ativo com essa indicação.
7. **Given** um épico concluído, **When** o usuário clica em "Arquivar", **Then** o épico vai para a aba Arquivo com seu relatório.

---

### Edge Cases

- Ideia confirmada num projeto sem runner online: o épico é criado normalmente; iniciar o refinamento técnico fica aguardando runner, como no Discover.
- Refinamento técnico fechado sem nenhuma decisão gerada: a aba Técnico mostra o resumo e informa que não há decisões; "Aprovar épico" continua disponível (o épico pode não exigir decisões novas).
- Usuário altera o seletor e sai da página antes de enviar: as escolhas e comentários não enviados são mantidos como rascunho do usuário até o envio.
- Rodada de revisão interrompida ou abandonada: as decisões mantêm a versão anterior e continuam marcadas como "Revisar" até uma nova rodada ser fechada.
- Duas pessoas editando o seletor ao mesmo tempo: o envio usa o estado mais recente e quem enviar uma versão desatualizada é avisado para recarregar.
- Falha ao criar a feature branch ou abrir o PR de feature (sem permissão no repositório, branch já existente): a aprovação fica registrada, a preparação é marcada como falha com o motivo e pode ser tentada novamente; nenhum card é gerado antes disso.
- Feature branch atrasada em relação à main: o PR de feature exibe o estado de conflito; atualizar a feature branch fica a cargo do usuário ou de um card dedicado.
- Card de épico excluído no Backlog: deixa de contar no progresso; se todos os restantes estiverem concluídos, o PR de feature fica pronto.
- Card avulso (sem épico): continua executando a partir da main, como hoje.
- Card criado manualmente e vinculado a um épico: passa a contar no progresso e executa a partir da feature branch.
- Épico arquivado com cards ativos: comportamento atual de arquivamento de Entregas é mantido (bloqueio ou confirmação conforme já definido).
- Entrega antiga migrada sem conteúdo nas fases técnicas: o épico migrado fica sem épico técnico, e o usuário pode iniciar o refinamento técnico normalmente.
- Entrega antiga migrada com cards já em execução a partir da main: esses cards continuam a partir da main; a feature branch só existe para épicos aprovados pelo novo fluxo.

## Requirements *(mandatory)*

### Functional Requirements

**Épico e migração**

- **FR-001**: O sistema MUST substituir o conceito de Entrega por Épico em toda a interface, API e servidor MCP.
- **FR-002**: Um épico MUST conter: título, objetivo, PRD, épico técnico (resumo e lista de decisões), cards vinculados, estado, link para a feature branch e para o PR de feature, e relatório.
- **FR-003**: Confirmar uma ideia no Discover MUST criar um épico com o PRD aprovado, registrando autor e data da aprovação.
- **FR-004**: A página do épico MUST ter as abas Produto, Técnico e Tarefas; a aba Tarefas MUST mostrar o progresso dos cards e um atalho para o Kanban filtrado pelo épico, sem replicar as colunas.
- **FR-005**: O Kanban MUST permitir filtrar um quadro pelos cards de um épico.
- **FR-006**: O sistema MUST remover as fases configuráveis por projeto, a configuração de fases nas configurações do projeto, o stepper de fases e os pipelines de agentes por fase.
- **FR-007**: O sistema MUST migrar cada Entrega existente para um épico: fase Discovery → PRD; fases Estudos Técnicos e Decisões Técnicas → texto do épico técnico; cards, estado de arquivamento e relatório preservados. Conteúdo de outras fases personalizadas MUST ser anexado ao texto do épico técnico com o nome da fase como título.
- **FR-008**: O servidor MCP MUST expor tools de épico equivalentes às ações da interface (criar, ler, listar, arquivar, relatório, conversar no chat técnico, fechar refinamento, enviar escolhas de aprovação, gerar cards para mudanças) e MUST deixar de expor as tools de entrega, fases e pipelines por fase.

**Épico técnico**

- **FR-009**: O sistema MUST oferecer um chat técnico por épico, com o mesmo comportamento do chat do Discover (texto em Markdown, perguntas estruturadas, indicador de espera, interromper, histórico).
- **FR-010**: O agente técnico MUST executar no runner local do projeto com leitura do código do repositório e acesso ao PRD do épico.
- **FR-011**: Ao fechar o refinamento, o agente MUST gerar um resumo arquitetural e uma lista de decisões; cada decisão MUST ter título, descrição, ao menos um requisito do PRD que atende (ou a indicação explícita de que é transversal), trade-offs, impactos e, opcionalmente, o texto completo de uma ADR.
- **FR-012**: Cada decisão MUST guardar seu histórico de versões, com a rodada que gerou cada versão.

**Aprovação por decisão**

- **FR-013**: A aba Técnico MUST exibir cada decisão com um seletor de dois estados, Aprovado e Revisar, com Aprovado como padrão a cada nova lista apresentada.
- **FR-014**: Marcar Revisar MUST exibir um campo de comentário opcional para aquela decisão.
- **FR-015**: A aba MUST ter um único botão de envio cujo rótulo é "Aprovar épico" quando nenhuma decisão está em Revisar e "Enviar N para revisão" quando N decisões estão em Revisar.
- **FR-016**: "Enviar N para revisão" MUST reabrir o chat técnico do épico, preservando o histórico, e fornecer ao agente apenas as decisões em revisão e seus comentários como escopo da rodada.
- **FR-017**: Ao fechar uma rodada de revisão, o sistema MUST criar nova versão das decisões revisadas e devolver a lista inteira para aprovação.
- **FR-018**: O agente MAY alterar decisões que não estavam em revisão quando impactadas; essas decisões MUST ser exibidas com o selo "alterada nesta rodada" e a diferença em relação à versão anterior.
- **FR-019**: "Aprovar épico" MUST registrar autor e data, e MUST pedir o quadro de destino dos cards, aceitando qualquer quadro do projeto, com o quadro padrão pré-selecionado.
- **FR-020**: Enviar decisões para revisão num épico já aprovado MUST invalidar a aprovação até um novo "Aprovar épico", sem alterar cards existentes.

**Branch, ADRs e cards**

- **FR-021**: Ao aprovar um épico pela primeira vez, o sistema MUST criar uma feature branch do épico a partir da main, com uma ADR por decisão aprovada que tenha ADR, no diretório de ADRs do repositório, e MUST abrir um PR de feature dessa branch para a main.
- **FR-022**: As ADRs MUST refletir apenas as versões aprovadas das decisões; rodadas intermediárias MUST NOT gerar commits. Uma reaprovação MUST atualizar as ADRs alteradas na feature branch.
- **FR-023**: Após a feature branch existir, um agente MUST gerar os cards do épico no Backlog do quadro escolhido; cada card MUST registrar os requisitos e as decisões que atende.
- **FR-024**: Após uma reaprovação, o sistema MUST oferecer a ação "Gerar cards para as mudanças", que gera cards apenas para as decisões alteradas desde a última geração; sem essa ação, nenhum card novo é gerado.
- **FR-025**: Cards vinculados a um épico MUST poder estar em qualquer quadro do projeto.

**Execução e conclusão**

- **FR-026**: O runner MUST preparar o espaço de trabalho de cards de épicos com feature branch a partir dessa branch; cards avulsos e cards de épicos sem feature branch MUST continuar partindo da main.
- **FR-027**: O trabalho de cada card de épico MUST ser publicado num PR do card para a feature branch, com link no card.
- **FR-028**: Ao chegar à coluna final do quadro, o PR do card MUST ser mergeado automaticamente na feature branch; em caso de conflito, o card MUST voltar para a última coluna com agentes, com a indicação de conflito, e o agente MUST ser acionado para resolvê-lo.
- **FR-029**: Quando todos os cards ativos do épico estiverem concluídos, o PR de feature MUST ser marcado como pronto para revisão, com o relatório do épico no corpo.
- **FR-030**: O épico MUST passar a "Concluído" quando o PR de feature for mergeado na main; se o PR for fechado sem merge, o épico MUST continuar ativo indicando o fechamento.
- **FR-031**: O usuário MUST poder arquivar manualmente um épico concluído, preservando o relatório.

**Governança**

- **FR-032**: A constituição do projeto MUST ser emendada: o Princípio III (fases da Entrega) é substituído pelo fluxo de Épicos (PRD aprovado → épico técnico aprovado por decisão → cards), e o Princípio II deixa de restringir cards vinculados ao quadro padrão.

### Key Entities

- **Épico**: substitui a Entrega. Título, objetivo, estado (em planejamento, aprovado, em execução, aguardando merge, concluído, arquivado), PRD com aprovação (autor/data), aprovação do épico técnico (autor/data, válida ou invalidada), quadro de destino, feature branch, PR de feature, relatório. Pode ter origem numa ideia do Discover.
- **Épico técnico**: resumo arquitetural e conjunto de decisões de um épico, com o chat técnico que o gerou e suas rodadas.
- **Decisão técnica**: título, descrição, requisitos atendidos, trade-offs, impactos, ADR opcional, estado de aprovação corrente (Aprovado/Revisar), comentário de revisão, versões (com a rodada de origem) e indicação de "alterada nesta rodada".
- **Rodada técnica**: um ciclo de conversa do chat técnico (o refinamento inicial ou uma revisão), com escopo (decisões em revisão e comentários) e resultado (versões geradas).
- **Card**: passa a referenciar um épico (em vez de uma entrega), os requisitos e decisões que atende e, quando aplicável, o PR do card para a feature branch.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário vai de uma ideia confirmada até cards no Backlog passando por no máximo dois gates de aprovação (PRD e épico), contra quatro aprovações de fase no fluxo atual.
- **SC-002**: 100% dos cards gerados por um épico citam ao menos um requisito ou decisão técnica.
- **SC-003**: 100% das decisões técnicas de um épico aprovado estão ligadas a ao menos um requisito do PRD ou marcadas explicitamente como transversais.
- **SC-004**: O progresso de um épico é acompanhado num único lugar: nenhuma tela de épico reproduz as colunas do Kanban.
- **SC-005**: Revisar uma única decisão não exige reescrever nem reaprovar individualmente as demais: numa rodada típica, o usuário interage apenas com as decisões marcadas e com as sinalizadas como "alteradas nesta rodada".
- **SC-006**: 100% das Entregas existentes são migradas para épicos sem perda de conteúdo de fase, cards ou relatório.
- **SC-007**: O código de cada épico chega à main por um único PR de feature, e o épico é marcado como concluído em até 1 minuto após o merge desse PR.

## Assumptions

- O chat técnico reaproveita o comportamento e os componentes do chat do Discover; muda o agente, o contexto (PRD + decisões) e o resultado (épico técnico).
- Requisitos do PRD são identificáveis individualmente (por exemplo, por identificadores FR/US no texto do PRD gerado pelo Discover); quando o PRD migrado não tiver identificadores, o agente referencia trechos do PRD.
- O diretório de ADRs padrão do repositório é `docs/adr`, configurável por projeto.
- O runner já tem acesso ao repositório e às credenciais do GitHub necessárias para criar branches, abrir e mergear PRs (como já faz para os jobs de card em worktrees).
- O merge automático do PR do card usa a estratégia padrão do repositório; revisão humana obrigatória do PR do card está fora do escopo.
- O merge do PR de feature na main é sempre humano; o sistema apenas detecta o merge.
- A ação de arquivar e as regras de permissão atuais de Entregas são mantidas para Épicos.
- A aprovação do PRD continua acontecendo na confirmação da ideia; épicos criados manualmente (sem Discover) têm o PRD aprovado ao serem criados.
- Esta especificação pode ser implementada em incrementos: (a) épico, migração e abas; (b) chat técnico e aprovação por decisão; (c) feature branch, ADRs, geração de cards, PRs e conclusão.
