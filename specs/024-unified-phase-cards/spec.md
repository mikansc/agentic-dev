# Feature Specification: Cards unificados de fase e passos

**Feature Branch**: `feature/5f5dd136-refatora-o-da-tela-de-fases-da-entrega`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "A parte de fases da entrega está dividida em duas partes: uma para configurar as fases, outra para configurar os agentes de cada fase. Eu quero que esses cards sejam unificados. No mesmo card que eu configuro os agentes (passos), eu quero ter a descrição e título. A ideia é deixar unificado — não ter dois lugares diferentes para configurar as fases e os passos."

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Configurar fase e passos no mesmo card (Priority: P1)

Como tech lead de um projeto, quero que cada fase da entrega apareça como um único card que reúne título, descrição e os passos (agentes) da fase. Assim configuro tudo num lugar só, sem procurar a mesma fase em dois blocos diferentes da tela.

**Why this priority**: É o pedido central. Elimina a duplicação entre o bloco de fases e a grade de agentes.

**Independent Test**: Abrir a aba "Fases da entrega" e verificar que há um card por fase, sem uma segunda grade de agentes. Num mesmo card, editar título e descrição, adicionar e reordenar passos, recarregar a página e confirmar que tudo persistiu.

**Acceptance Scenarios**:

1. **Given** a aba "Fases da entrega", **When** o usuário a abre, **Then** vê um único painel "Fases da entrega" com um card por fase. Não existe mais o bloco separado com o texto "Escolha os agentes de cada etapa…" nem uma segunda grade de cards de agentes.
2. **Given** um card de fase livre, **When** o usuário o visualiza, **Then** vê no cabeçalho a alça de arrastar, o título, o lápis de edição e o menu ⋯. Logo abaixo vem a descrição (quando houver) e, em seguida, a lista de passos com o botão "+ Passo".
3. **Given** um card, **When** o usuário clica no lápis, altera título e/ou descrição no modal e confirma, **Then** a mudança é salva automaticamente e aparece no próprio card.
4. **Given** um card, **When** o usuário adiciona, troca, reordena, encadeia ou remove passos, **Then** cada alteração é salva automaticamente, como antes.
5. **Given** o usuário adiciona uma fase pelo botão "Adicionar fase" no topo do painel, **When** confirma, **Then** surge um card novo como a última fase livre, antes de "Lista de Tarefas", sem passos. Os controles de passos ficam indisponíveis até a fase ser confirmada pelo servidor.
6. **Given** uma fase livre, **When** o usuário escolhe "Remover" no menu ⋯ e confirma, **Then** o card inteiro (fase e passos) some da tela.

---

### User Story 2 - Reordenar fases na linha horizontal de cards unificados (Priority: P1)

Como tech lead, quero reordenar as fases arrastando os cards unificados numa linha horizontal, sem confundir esse gesto com a reordenação dos passos dentro do card.

**Why this priority**: Com a unificação, a linha de cards passa a ser o único lugar em que se define a ordem das fases.

**Independent Test**: Num projeto sem entregas ativas, arrastar um card de fase livre para a primeira posição, reordenar dois passos dentro de outro card e verificar que as duas ordens persistem de forma independente.

**Acceptance Scenarios**:

1. **Given** a aba aberta, **When** há mais cards do que cabem na largura, **Then** os cards ficam numa única linha com rolagem horizontal, todos com a mesma largura e alinhados pelo topo. Cada card tem a altura que seu conteúdo pede.
2. **Given** uma fase livre, **When** o usuário a arrasta pela alça do cabeçalho (ou a move pelo teclado), **Then** a nova ordem de fases é salva e os passos acompanham a fase.
3. **Given** um card com vários passos, **When** o usuário arrasta um passo, **Then** só a ordem dos passos daquela fase muda e a ordem das fases fica como estava.
4. **Given** as fases fixas "Lista de Tarefas" e "Execução", **When** o usuário tenta soltar uma fase livre depois delas, **Then** a fase fica, no máximo, como a última fase livre.

---

### User Story 3 - Cards das fases fixas (Priority: P2)

Como tech lead, quero que as fases fixas sigam o mesmo formato de card e indiquem claramente o que pode ou não ser alterado nelas.

**Why this priority**: Mantém a tela coerente. As regras dessas fases já existem e só mudam de apresentação.

**Independent Test**: Verificar os cards de "Lista de Tarefas" e "Execução": ambos mostram cadeado e lápis, sem alça nem menu ⋯. Lista de Tarefas aceita passos. Execução mostra o aviso com o atalho para as colunas do Kanban.

**Acceptance Scenarios**:

1. **Given** o card "Lista de Tarefas", **When** o usuário o visualiza, **Then** vê cadeado, título, lápis, descrição e a lista de passos editável.
2. **Given** o card "Execução", **When** o usuário o visualiza, **Then** vê cadeado, título, lápis e descrição. No lugar dos passos aparece a mensagem de que os agentes da Execução são configurados nas colunas do Kanban, com um botão que leva à aba "Colunas do Kanban".

---

### User Story 4 - Avisos e textos do painel unificado (Priority: P2)

Como usuário, quero que as instruções e os avisos da aba fiquem num só lugar, no topo do painel, para entender rapidamente o que posso fazer.

**Why this priority**: Com a remoção do segundo bloco, os textos e avisos precisam ser reorganizados.

**Independent Test**: Abrir a aba em três situações (normal, com entrega ativa e sem agentes no catálogo) e conferir os textos e avisos exibidos no topo do painel.

**Acceptance Scenarios**:

1. **Given** a aba aberta, **When** o usuário lê o cabeçalho do painel, **Then** vê um único texto explicativo, com o mesmo sentido de: "Adicione, renomeie, reordene ou remova fases e escolha os agentes de cada uma. Os passos rodam em sequência: um só inicia se o anterior concluir com sucesso. 🔒 Lista de Tarefas e Execução são fixas no fim." Ao lado ficam o status de salvamento e o botão "Adicionar fase".
2. **Given** o projeto tem entregas ativas, **When** o usuário abre a aba, **Then** o aviso de travamento aparece no topo do painel. Adicionar, reordenar e remover fases fica indisponível, mas editar título, descrição e passos continua disponível.
3. **Given** o catálogo de agentes do projeto está vazio, **When** o usuário abre a aba, **Then** os cards de fase aparecem normalmente e podem ser editados e reordenados. Um único aviso "Nenhum agente cadastrado", com o botão "Cadastrar agente", aparece no topo do painel. Cada card mostra que não tem passos e o botão "+ Passo" fica indisponível.

---

### Edge Cases

- Uma fase com muitos passos deixa o card bem mais alto que os vizinhos. Os cards continuam alinhados pelo topo, sem esticar os demais.
- Um card recém-adicionado, ainda sem confirmação do servidor, exibe os controles de passos indisponíveis e não pode ser arrastado. Ao confirmar, os controles são liberados.
- Se um salvamento falhar ou houver conflito, o comportamento continua o mesmo da feature 023: o card e seus passos voltam ao último estado salvo e uma mensagem é exibida no topo do painel.
- Quando o limite de 12 fases é atingido, "Adicionar fase" fica desabilitado e a tela indica o limite.
- Um título longo é truncado com reticências no cabeçalho do card, e o nome completo fica visível ao passar o mouse. Uma descrição longa é limitada a duas linhas.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A aba "Fases da entrega" MUST apresentar cada fase como um único card que reúne título, descrição e configuração de passos. Não pode haver uma segunda representação da mesma fase na aba.
- **FR-002**: Os cards MUST ser exibidos numa única linha horizontal com rolagem, com largura fixa igual para todos (suficiente para o seletor de agente), alinhados pelo topo e com altura livre.
- **FR-003**: O cabeçalho do card de fase livre MUST conter, nesta ordem: alça de arrastar, título, botão de edição (lápis) e menu ⋯ com "Remover". Nas fases fixas, a alça é substituída por um cadeado e o menu ⋯ não aparece.
- **FR-004**: A descrição da fase (quando houver) MUST aparecer logo abaixo do cabeçalho, antes dos passos.
- **FR-005**: O título e a descrição MUST continuar sendo editados pelo modal atual, aberto pelo lápis, com as mesmas validações: título obrigatório, único, até 60 caracteres; descrição até 80 caracteres.
- **FR-006**: Os passos de cada fase (exceto Execução) MUST ser configurados dentro do próprio card, com as mesmas capacidades de hoje: adicionar, trocar agente, reordenar, encadear com o anterior, remover e abrir o agente.
- **FR-007**: A reordenação de fases MUST acontecer arrastando a alça do cabeçalho do card ou pelo teclado, e MUST ser independente da reordenação de passos dentro do card.
- **FR-008**: As fases fixas MUST permanecer no fim da linha, em ordem fixa (Lista de Tarefas e depois Execução), e nenhuma fase livre pode ser posicionada depois delas.
- **FR-009**: O card da Execução MUST exibir, no lugar dos passos, a mensagem de que os agentes são configurados nas colunas do Kanban e um atalho para a aba "Colunas do Kanban".
- **FR-010**: O botão "Adicionar fase", o status de salvamento, o aviso de travamento e as mensagens de erro/conflito MUST ficar no topo do mesmo painel que contém os cards.
- **FR-011**: Os dois textos explicativos atuais MUST ser substituídos por um único texto no cabeçalho do painel, cobrindo a gestão de fases, a escolha de agentes, a regra de sequência dos passos e as fases fixas.
- **FR-012**: Com o catálogo de agentes vazio, os cards MUST continuar visíveis e editáveis quanto à fase. Um único aviso "Nenhum agente cadastrado", com ação para cadastrar, MUST aparecer no topo do painel, e o "+ Passo" MUST ficar indisponível em todos os cards.
- **FR-013**: Com entregas ativas, adicionar, reordenar e remover fases MUST ficar indisponível. Editar título, descrição e passos MUST continuar disponível.
- **FR-014**: Todas as alterações (fase e passos) MUST continuar salvas automaticamente, com o mesmo comportamento de salvando/salvo, reversão em erro e recarga em conflito da feature 023.
- **FR-015**: O diálogo de remoção de fase MUST continuar informando quantos agentes configurados serão perdidos.

### Key Entities

- **Fase da entrega**: etapa do ciclo de vida da entrega, com chave imutável, título, descrição opcional, posição e indicação de fase fixa.
- **Passo**: agente do catálogo atribuído a uma fase, com posição dentro da fase e indicação de encadeamento com o passo anterior.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Toda configuração de uma fase (título, descrição e passos) pode ser feita num único card, sem que o usuário precise olhar para outra área da aba.
- **SC-002**: A aba exibe exatamente um elemento visual por fase, contra dois na versão anterior.
- **SC-003**: Num teste com o usuário, reordenar uma fase e reordenar um passo dentro de outra fase dá certo de primeira em 100% das tentativas, sem que um gesto afete a ordem do outro.
- **SC-004**: Todos os cenários de salvamento automático, erro e conflito da feature 023 continuam passando sem regressão.

## Assumptions

- A mudança é só de apresentação na tela de configuração. As regras de negócio, o armazenamento e as integrações externas (API e ferramentas de automação) de fases e passos não mudam.
- O salvamento automático, as validações do modal e o diálogo de remoção da feature 023 são reaproveitados sem alteração de comportamento.
- As abas "Colunas do Kanban" e "Discover" ficam fora do escopo e continuam com o "Salvar pipeline" manual.
- A largura do card é de cerca de 320px, o suficiente para o seletor de agente e os indicadores do passo.
