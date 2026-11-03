# Feature Specification: Agentes padrão de refinamento técnico e geração de cards

**Feature Branch**: `feature/bed73fa5-agente-de-refinamento-t-cnico-e-gera-o-d`

**Created**: 2026-11-02

**Status**: Draft

**Input**: User description: "Agente de Refinamento técnico e geração de card. Criar um agente padrão do sistema para refinamento técnico, usado na etapa de épico. Também criar um agente padrão do sistema para quebra de card, com orientações sobre transformar as tarefas em cards separados."

## Contexto e motivação

Com a feature 029, o trabalho de uma ideia passa por um épico: PRD → refinamento técnico (decisões ligadas aos requisitos) → aprovação → geração de cards. O projeto já nasce com um agente padrão para o Discover, criado junto com o projeto e já configurado no pipeline. As duas etapas seguintes do épico não têm o mesmo tratamento:

- os agentes "Arquiteto técnico" e "Gerador de cards" só aparecem no projeto na primeira vez que a etapa é usada; até lá o usuário não os vê no catálogo nem no pipeline e não pode revisá-los nem ajustá-los antes;
- as instruções desses agentes são curtas. O gerador de cards, em especial, não orienta como transformar o trabalho em cards separados: qual o tamanho de um card, como evitar cards que se sobrepõem ou que só fazem sentido juntos, como ordenar dependências, o que um card precisa trazer para ser executado sozinho por um agente na coluna do Kanban.

Esta feature transforma os dois em **agentes padrão do sistema**, presentes em todo projeto desde o início, com instruções completas para cada etapa.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cards gerados como entregas separadas e executáveis (Priority: P1)

Ao aprovar um épico, o usuário recebe no Backlog um conjunto de cards em que cada card é uma entrega pequena, independente e testável: tem um objetivo claro, o escopo do que muda, critérios de aceite verificáveis, as dependências de outros cards do épico e os requisitos e decisões que implementa. Nenhum card repete o trabalho de outro e nenhum card é só "preparação" sem resultado verificável. A ordem dos cards no Backlog segue as dependências.

**Why this priority**: É a parte do pedido sem cobertura hoje (orientação sobre quebrar as tarefas em cards separados) e é o que determina se os cards rodam bem nas colunas do Kanban. Um card mal quebrado gera trabalho repetido, conflitos de merge na feature branch e cards que não podem ser validados.

**Independent Test**: Aprovar um épico com PRD de pelo menos 5 requisitos e pelo menos 3 decisões técnicas num projeto novo e verificar que os cards gerados seguem a estrutura acima, cobrem todos os requisitos e decisões e não se sobrepõem.

**Acceptance Scenarios**:

1. **Given** um épico aprovado com PRD e decisões técnicas, **When** os cards são gerados pelo agente padrão, **Then** cada card traz na descrição as seções Objetivo, Escopo, Critérios de aceite e Dependências, e cita os requisitos (`RF-NN`, `RNF-NN`, `US-NN`) e as decisões (`D<n>`) que implementa.
2. **Given** um épico aprovado, **When** os cards são gerados, **Then** todo requisito do PRD e toda decisão aprovada aparecem em pelo menos um card, e nenhum par de cards descreve a mesma alteração.
3. **Given** um card que depende de outro do mesmo épico, **When** os cards aparecem no Backlog, **Then** o card do qual ele depende vem antes na ordem e é citado na seção Dependências pelo título.
4. **Given** um épico reaprovado após uma rodada de revisão, **When** são gerados cards só para as decisões alteradas, **Then** o agente não repete cards já existentes e cria apenas os cards novos ou complementares.
5. **Given** um trabalho que exige testes, **When** o card é gerado, **Then** os testes daquela alteração estão no próprio card, não num card separado só de testes.

---

### User Story 2 - Agentes do épico presentes desde a criação do projeto (Priority: P1)

Ao criar um projeto, o usuário já encontra no catálogo de agentes o agente de refinamento técnico e o agente de geração de cards, ao lado do Discover, e já os vê ligados às etapas "Refinamento técnico" e "Geração de cards" nas configurações do projeto. Ele pode ler e editar as instruções antes de usar o primeiro épico. Projetos existentes recebem os mesmos agentes padrão.

**Why this priority**: É o que faz os agentes serem "padrão do sistema": visíveis, configuráveis e previsíveis desde o início, como o Discover.

**Independent Test**: Criar um projeto novo e verificar, sem abrir nenhum épico, que os dois agentes existem no catálogo e estão ligados às suas etapas. Abrir um projeto existente sem essas etapas configuradas e verificar o mesmo.

**Acceptance Scenarios**:

1. **Given** um projeto recém-criado, **When** o usuário abre o catálogo de agentes, **Then** vê o Discover, o agente de refinamento técnico e o agente de geração de cards, cada um com nome, descrição e instruções preenchidos.
2. **Given** um projeto recém-criado, **When** o usuário abre a configuração das etapas do projeto, **Then** a etapa "Refinamento técnico" usa o agente de refinamento técnico padrão e a etapa "Geração de cards" usa o agente de geração de cards padrão.
3. **Given** um projeto existente sem agente configurado para uma dessas etapas, **When** a atualização é aplicada, **Then** o projeto passa a ter o agente padrão daquela etapa ligado a ela.
4. **Given** um projeto existente que já tem um agente configurado numa dessas etapas, **When** a atualização é aplicada, **Then** a configuração do usuário é mantida e nada é trocado.
5. **Given** um projeto que já tem um agente com o mesmo nome do agente padrão, mas incompatível com a etapa (por exemplo, com permissão de escrita), **When** o padrão é criado, **Then** ele é criado com um nome alternativo (sufixo "(padrão)") e o agente do usuário fica intacto.

---

### User Story 3 - Refinamento técnico conduzido com método (Priority: P2)

Na aba Técnico do épico, o agente de refinamento técnico padrão conduz a conversa com um método claro: lê o PRD e o repositório, apresenta como o código atual é organizado nas áreas afetadas, propõe alternativas com prós e contras, pergunta ao usuário só o que é decisão dele e, ao fechar a rodada, entrega decisões ligadas aos requisitos, com trade-offs, impactos no código e uma ADR por decisão relevante.

**Why this priority**: O agente técnico já existe e funciona; melhorar suas instruções eleva a qualidade das decisões (e, por consequência, dos cards), mas não bloqueia o uso.

**Independent Test**: Iniciar o refinamento técnico de um épico num projeto novo, conduzir duas rodadas e fechar; verificar que as decisões entregues seguem o método descrito.

**Acceptance Scenarios**:

1. **Given** um épico com PRD aprovado, **When** o refinamento técnico começa, **Then** a primeira resposta do agente resume as áreas do código afetadas pelo PRD antes de fazer perguntas.
2. **Given** um ponto com mais de uma solução viável, **When** o agente o leva ao usuário, **Then** apresenta de 2 a 4 opções com a recomendada marcada e as implicações de cada uma.
3. **Given** a rodada fechada, **When** as decisões são entregues, **Then** cada uma cita os requisitos que atende ou é marcada como transversal, e traz trade-offs, impactos no código e ADR.
4. **Given** uma rodada de revisão com escopo definido, **When** o agente responde, **Then** altera só as decisões do escopo e sinaliza qualquer mudança fora dele.
5. **Given** um requisito do PRD que nenhuma decisão cobre, **When** a rodada é fechada, **Then** o resumo lista esse requisito como não coberto ou explica por que não precisa de decisão técnica.

---

### User Story 4 - Atualização das instruções padrão sem perder personalizações (Priority: P3)

Projetos em que o "Arquiteto técnico" ou o "Gerador de cards" já foram criados com as instruções antigas recebem as instruções novas, desde que o usuário não as tenha editado. Agentes editados pelo usuário mantêm as instruções dele.

**Why this priority**: Garante que os projetos que já usaram épicos se beneficiem da melhoria, sem atropelar quem personalizou.

**Independent Test**: Num projeto com o "Gerador de cards" criado pela versão anterior e não editado, aplicar a atualização e verificar as instruções novas; num projeto com o agente editado, verificar que as instruções do usuário continuam.

**Acceptance Scenarios**:

1. **Given** um agente padrão com as instruções exatamente iguais às da versão anterior, **When** a atualização é aplicada, **Then** ele passa a ter as instruções novas.
2. **Given** um agente padrão cujas instruções foram editadas pelo usuário, **When** a atualização é aplicada, **Then** as instruções do usuário são mantidas.

---

### Edge Cases

- O usuário exclui o agente padrão ou troca o agente de uma etapa: o sistema respeita a escolha e não recria nem religa o padrão enquanto a etapa tiver um agente configurado. Se a etapa ficar sem agente, o padrão volta a ser criado e ligado no próximo uso da etapa (comportamento atual).
- O usuário remove a permissão de leitura ou dá permissão de escrita ao agente de refinamento técnico: o comportamento atual de rejeitar agentes incompatíveis com a conversa se mantém, com mensagem clara.
- Um épico com um único requisito pequeno: o gerador pode produzir um único card; não há número mínimo de cards.
- Um épico muito grande: o gerador agrupa trabalhos relacionados para não passar de um número razoável de cards e indica no card o que ficou agrupado, em vez de gerar dezenas de cards minúsculos.
- Duas decisões que alteram o mesmo arquivo ou área: o gerador as coloca no mesmo card ou declara a dependência entre os cards, para evitar conflito de merge na feature branch.
- A resposta do gerador não segue o formato esperado: o comportamento atual (a geração falha e pode ser repetida) se mantém.

## Requirements *(mandatory)*

### Functional Requirements

**Presença como agentes padrão**

- **FR-001**: Todo projeto criado MUST receber, junto com o Discover, um agente padrão de refinamento técnico e um agente padrão de geração de cards, já ligados às etapas "Refinamento técnico" e "Geração de cards" do projeto.
- **FR-002**: Projetos existentes sem agente configurado nessas etapas MUST receber os agentes padrão ligados a elas; projetos com agente já configurado MUST manter a configuração.
- **FR-003**: Quando já existir no projeto um agente com o nome do padrão e compatível com a etapa, o sistema MUST reutilizá-lo; quando incompatível, MUST criar o padrão com o nome alternativo "<nome> (padrão)" sem alterar o agente existente.
- **FR-004**: Os agentes padrão MUST ser somente leitura (não alteram arquivos do repositório) e MUST aparecer no catálogo de agentes como qualquer outro agente, editáveis pelo usuário.
- **FR-005**: Projetos cujo agente padrão foi criado com as instruções da versão anterior e não foi editado MUST receber as instruções novas; agentes editados MUST manter as instruções do usuário.

**Agente de refinamento técnico**

- **FR-006**: As instruções do agente de refinamento técnico MUST orientar a ler o PRD e o repositório antes de perguntar, e a abrir a conversa com um resumo das áreas do código afetadas.
- **FR-007**: As instruções MUST orientar a levar ao usuário apenas o que é decisão dele, sempre como perguntas com 2 a 4 opções, a recomendada marcada e as implicações de cada opção.
- **FR-008**: As instruções MUST orientar a entregar, no fechamento, decisões em que cada uma cita os requisitos atendidos ou é transversal, e traz trade-offs, impactos no código e ADR.
- **FR-009**: As instruções MUST orientar a sinalizar requisitos do PRD não cobertos por nenhuma decisão.
- **FR-010**: Numa rodada de revisão, as instruções MUST orientar a alterar só as decisões do escopo e sinalizar mudanças fora dele.

**Agente de geração de cards**

- **FR-011**: As instruções do agente de geração de cards MUST orientar a quebrar o épico em cards em que cada um é uma entrega independente, verificável e executável sozinha por um agente numa coluna do Kanban.
- **FR-012**: As instruções MUST definir a estrutura da descrição de cada card: Objetivo, Escopo (o que muda e o que fica de fora), Critérios de aceite verificáveis e Dependências (títulos de outros cards do épico ou "Nenhuma").
- **FR-013**: As instruções MUST orientar a preferir fatias verticais (um comportamento completo, com seus testes) a cards por camada técnica, e a não criar cards só de testes, só de preparação ou só de documentação quando esse trabalho pertence a outro card.
- **FR-014**: As instruções MUST orientar a evitar sobreposição: nenhuma alteração aparece em dois cards; alterações que tocam a mesma área ficam no mesmo card ou têm dependência declarada.
- **FR-015**: As instruções MUST orientar a devolver os cards na ordem em que devem ser executados, respeitando as dependências, e o sistema MUST preservar essa ordem no Backlog.
- **FR-016**: As instruções MUST orientar a cobrir todo requisito do PRD e toda decisão aprovada em pelo menos um card, citando-os no card.
- **FR-017**: As instruções MUST orientar o tamanho do card (algo que um agente conclui numa única execução) e o agrupamento de trabalhos pequenos e relacionados, sem número mínimo de cards.
- **FR-018**: Na geração só para decisões alteradas, as instruções MUST orientar a não repetir os cards existentes informados e a criar apenas cards novos ou complementares.

### Key Entities

- **Agente padrão do sistema**: agente de um projeto criado pelo sistema a partir de uma definição de referência (nome, descrição, instruções, somente leitura). Pertence ao projeto e pode ser editado; o sistema distingue se as instruções ainda são as de referência para poder atualizá-las.
- **Etapa do projeto**: ponto de uso de um agente fora das colunas do Kanban (Discover, Refinamento técnico, Geração de cards), com um agente ligado.
- **Card gerado**: card do Backlog vinculado ao épico, com título, descrição estruturada (Objetivo, Escopo, Critérios de aceite, Dependências), requisitos e decisões que implementa, e posição na ordem de execução.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% dos projetos novos, os agentes de refinamento técnico e de geração de cards estão no catálogo e ligados às suas etapas antes do primeiro épico.
- **SC-002**: Em 100% dos projetos existentes com etapas sem agente, os agentes padrão passam a estar ligados após a atualização; 0 projetos têm a configuração do usuário alterada.
- **SC-003**: Em épicos de referência gerados com o agente padrão, 100% dos cards trazem as quatro seções da descrição e citam ao menos um requisito ou decisão.
- **SC-004**: Em épicos de referência, 100% dos requisitos do PRD e das decisões aprovadas aparecem em pelo menos um card.
- **SC-005**: Em épicos de referência, nenhum card é só de testes ou só de preparação, e nenhum par de cards descreve a mesma alteração (revisão humana).
- **SC-006**: Em épicos de referência, 100% dos cards com dependência aparecem no Backlog depois dos cards de que dependem.

## Assumptions

- Os agentes padrão reaproveitam os nomes atuais, "Arquiteto técnico" e "Gerador de cards", para não duplicar agentes nos projetos que já os têm.
- Os formatos de resposta já existentes para as duas etapas (conversa com perguntas, envelope de decisões, envelope de cards) são mantidos; a melhoria está nas instruções e na presença dos agentes, não no contrato.
- A estrutura da descrição do card (Objetivo, Escopo, Critérios de aceite, Dependências) vai em Markdown no campo de descrição existente; não se criam campos novos no card.
- As dependências entre cards são expressas pelo título e pela ordem no Backlog; não há bloqueio automático de execução por dependência nesta feature.
- Não há catálogo global de agentes: "padrão do sistema" significa uma definição de referência que o sistema cria em cada projeto, como já acontece com o Discover.
- Uma ação "restaurar instruções padrão" na interface está fora do escopo.
- As instruções são escritas em português, como as do Discover.
