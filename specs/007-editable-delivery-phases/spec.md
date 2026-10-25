# Feature Specification: Fases de Entrega Editáveis

**Feature Branch**: `007-editable-delivery-phases`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Na tela de pipelines, aba \"Fases de entrega\", quero que seja possível editar as fases de entrega. Pode-se adicionar/remover fases. Pode-se alterar o nome da fase. Essa alteração só poderá ser permitida quando não houver nenhuma entrega ativa. A partir deste momento, entregas arquivadas não poderão ser desarquivadas por nenhum usuário. Todo o histórico usado para montar o relatório da entrega arquivada deve ser salvo em uma coluna JSON e será utilizado apenas para fins de auditoria futura."

---

## Clarifications

### Session 2026-10-25

- Q: As fases "Lista de Tarefas" e "Execução" podem ser removidas ou reordenadas? → A: Não. Podem apenas ser renomeadas e ficam sempre fixas como as duas últimas fases, nessa ordem.
- Q: O relatório da entrega arquivada é montado a partir do registro de auditoria ou dos dados atuais? → A: A partir do registro de auditoria, mostrando a entrega exatamente como era no arquivamento.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Editar as fases de entrega do projeto (Priority: P1)

Como tech lead de um projeto, quero adicionar, remover e renomear as fases de entrega na aba "Fases da entrega" da tela de Pipelines, para que o fluxo de refinamento reflita o processo real do meu time em vez de um fluxo fixo.

**Why this priority**: É o objetivo principal do pedido. Hoje as fases são fixas (Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas, Execução) e não servem para todos os times.

**Independent Test**: Em um projeto sem entregas ativas, abrir a aba "Fases da entrega", adicionar uma fase "Revisão de Segurança" entre duas existentes, renomear outra e remover uma terceira; salvar, recarregar a tela e verificar que a lista de fases persiste. Criar uma nova entrega e verificar que ela percorre exatamente as fases configuradas, na ordem configurada.

**Acceptance Scenarios**:

1. **Given** um projeto sem entregas ativas, **When** o usuário abre a aba "Fases da entrega", **Then** vê a lista ordenada de fases com controles para adicionar, remover e renomear.
2. **Given** a edição liberada, **When** o usuário adiciona uma fase informando nome e posição na sequência e salva, **Then** a fase passa a existir na posição escolhida, com um pipeline de agentes vazio que pode ser configurado como as demais.
3. **Given** a edição liberada, **When** o usuário renomeia uma fase e salva, **Then** o novo nome aparece na aba de pipelines, no indicador de fases da entrega e em todas as telas que exibem a fase; os agentes associados à fase continuam associados.
4. **Given** a edição liberada, **When** o usuário remove uma fase e confirma, **Then** a fase deixa de existir junto com o pipeline de agentes configurado para ela, e as fases seguintes sobem na sequência.
5. **Given** o usuário tenta salvar com um nome vazio, apenas espaços, com mais de 60 caracteres ou igual ao de outra fase do mesmo projeto (sem diferenciar maiúsculas/minúsculas), **When** confirma, **Then** o sistema bloqueia e indica o problema no campo.
6. **Given** a edição liberada, **When** o usuário visualiza as fases "Lista de Tarefas" e "Execução", **Then** elas só oferecem a opção de renomear (sem remover), aparecem sempre como as duas últimas, e uma nova fase só pode ser posicionada antes delas.
7. **Given** uma nova entrega criada após a alteração, **When** ela avança de fase, **Then** segue a nova sequência; a última fase de refinamento leva à fase de Execução (Kanban).

---

### User Story 2 - Bloquear a edição enquanto houver entregas ativas (Priority: P1)

Como tech lead, quero que o sistema só permita editar as fases quando o projeto não tiver nenhuma entrega ativa, para que nenhuma entrega em andamento fique numa fase que deixou de existir ou com histórico inconsistente.

**Why this priority**: É a salvaguarda que torna a edição segura; sem ela, a US1 corromperia entregas em andamento.

**Independent Test**: Em um projeto com uma entrega ativa, abrir a aba e verificar que os controles de edição estão desabilitados com a explicação; arquivar (ou excluir) a entrega e verificar que a edição é liberada.

**Acceptance Scenarios**:

1. **Given** um projeto com ao menos uma entrega ativa (não arquivada), **When** o usuário abre a aba "Fases da entrega", **Then** os controles de adicionar, remover e renomear ficam desabilitados e uma mensagem explica que é preciso arquivar ou excluir as entregas ativas, indicando quantas existem.
2. **Given** um projeto com entregas ativas, **When** alguém tenta alterar as fases por qualquer outro meio (ex.: chamada direta ao serviço), **Then** a operação é recusada e nada muda.
3. **Given** um projeto em que todas as entregas estão arquivadas ou que não tem entregas, **When** o usuário abre a aba, **Then** a edição está liberada.
4. **Given** o usuário está editando as fases, **When** outra pessoa cria uma entrega no projeto antes de ele salvar, **Then** o salvamento é recusado com a explicação, e nada muda.
5. **Given** a edição de fases está em andamento por um usuário, **When** outra pessoa tenta criar uma entrega, **Then** a criação só ocorre antes ou depois do salvamento, nunca deixando a entrega com uma sequência de fases misturada.
6. **Given** o bloqueio por entregas ativas, **When** o usuário quer apenas configurar os agentes de uma fase existente, **Then** isso continua permitido (o bloqueio vale só para adicionar, remover e renomear fases).

---

### User Story 3 - Fim do desarquivamento e registro de auditoria do relatório (Priority: P1)

Como responsável pela governança da plataforma, quero que entregas arquivadas fiquem permanentemente arquivadas e que, no momento do arquivamento, todo o conteúdo usado no relatório seja guardado como um registro fixo, para que o histórico de uma entrega não mude depois que as fases do projeto forem alteradas e possa ser auditado no futuro.

**Why this priority**: Viabiliza a US1 com segurança: se fosse possível desarquivar, uma entrega voltaria a uma sequência de fases que pode não existir mais; e sem o registro fixo, o histórico se perderia ao remover fases.

**Independent Test**: Arquivar uma entrega, verificar que nenhuma opção "Desarquivar" aparece (nem para administradores) e que tentativas diretas são recusadas; verificar que existe um registro de auditoria da entrega contendo o mesmo conteúdo do relatório exibido no momento do arquivamento; alterar as fases do projeto e verificar que o registro permanece idêntico.

**Acceptance Scenarios**:

1. **Given** qualquer usuário, inclusive administrador, **When** visualiza uma entrega arquivada, **Then** não há opção "Desarquivar".
2. **Given** qualquer usuário, **When** tenta desarquivar uma entrega por qualquer meio, **Then** a operação é recusada informando que entregas arquivadas são permanentes, e nada muda.
3. **Given** uma entrega ativa, **When** ela é arquivada, **Then** o sistema grava, junto com o arquivamento e de forma atômica, um registro de auditoria com todo o conteúdo usado para montar o relatório naquele momento (cabeçalho, fases com nomes e ordem vigentes, status e artefatos de cada fase, resumo de execuções, resultado da última execução por agente, cards e histórico de arquivamento).
4. **Given** um registro de auditoria gravado, **When** as fases do projeto são renomeadas ou removidas, ou agentes do catálogo são alterados, **Then** o registro permanece exatamente como foi gravado.
5. **Given** um registro de auditoria gravado, **When** qualquer usuário tenta alterá-lo, **Then** o sistema não oferece forma de fazê-lo; o registro só deixa de existir se a entrega for excluída por um administrador.
6. **Given** entregas que já estavam arquivadas antes desta funcionalidade, **When** a funcionalidade é implantada, **Then** cada uma recebe seu registro de auditoria gerado a partir dos dados existentes naquele momento.
7. **Given** uma entrega arquivada após uma alteração de fases, **When** o usuário abre seu relatório, **Then** o relatório é montado a partir do registro de auditoria e mostra as fases com os nomes e a ordem vigentes no momento do arquivamento, independentemente da configuração atual do projeto.

---

### Edge Cases

- **Fases com papel especial**: a fase "Lista de Tarefas" é a que gera os cards do Kanban, e a "Execução" é o próprio Kanban. Essas duas fases podem apenas ser renomeadas: não podem ser removidas e permanecem sempre as duas últimas, nessa ordem; novas fases só podem ser adicionadas antes delas.
- **Remover todas as fases de refinamento livres**: permitido; como "Lista de Tarefas" é fixa, sempre há ao menos uma fase antes da Execução.
- **Limite de fases**: no máximo 12 fases por projeto.
- **Remover fase com agentes configurados**: a confirmação avisa quantos agentes estão no pipeline da fase e que essa configuração será perdida; os agentes em si continuam no catálogo.
- **Execuções em andamento de entregas arquivadas**: não existem, pois o arquivamento já exige que não haja execuções ativas.
- **Entregas arquivadas com dados de fases removidas**: os dados permanecem guardados com a entrega e no registro de auditoria; a remoção de uma fase não apaga histórico de entregas arquivadas.
- **Fase renomeada para o nome de uma fase removida na mesma edição**: permitido, desde que o resultado final não tenha nomes duplicados.
- **Outro usuário com a aba aberta**: quem estiver com a aba "Fases da entrega" aberta vê a nova configuração em tempo real após o salvamento, e quem estiver editando é avisado de que a configuração mudou.
- **Primeira entrega de um projeto existente**: projetos existentes começam com as cinco fases atuais, com os nomes atuais, até serem editados.
- **Relatório muito grande**: o registro de auditoria guarda o conteúdo completo, sem o resumo/truncamento visual usado na tela.
- **Tentativa de desarquivar via telas antigas abertas**: a ação é recusada pelo sistema mesmo que a interface ainda mostre o botão.

---

## Requirements *(mandatory)*

### Functional Requirements

**Configuração de fases**

- **FR-001**: Cada projeto MUST ter sua própria sequência ordenada de fases de entrega, exibida na aba "Fases da entrega" da tela de Pipelines.
- **FR-002**: Projetos existentes e novos MUST começar com as fases atuais (Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas, Execução), com os nomes e a ordem atuais.
- **FR-003**: Usuários MUST poder adicionar uma fase informando nome e posição na sequência.
- **FR-004**: Usuários MUST poder renomear uma fase; o nome MUST ser não vazio, ter até 60 caracteres e ser único no projeto, sem diferenciar maiúsculas/minúsculas e ignorando espaços nas pontas.
- **FR-005**: Usuários MUST poder remover uma fase, com confirmação que informa quantos agentes estão configurados no pipeline dela; a remoção MUST descartar esse pipeline, mas não os agentes do catálogo.
- **FR-006**: O projeto MUST ter no máximo 12 fases no total, incluindo "Lista de Tarefas" e "Execução".
- **FR-007**: Uma alteração de fases (adições, remoções e renomeações feitas numa mesma edição) MUST ser aplicada de uma vez ao salvar: ou tudo é aplicado, ou nada.
- **FR-008**: Renomear uma fase MUST preservar seu pipeline de agentes e seus dados; o novo nome MUST aparecer em todas as telas que exibem a fase.
- **FR-009**: Novas entregas MUST percorrer a sequência de fases vigente no projeto, em ordem; a passagem para a Execução continua gerando os cards a partir da lista de tarefas aprovada.
- **FR-010**: As regras de papel especial das fases "Lista de Tarefas" (gera os cards) e "Execução" (Kanban) MUST continuar valendo independentemente do nome dado a elas.
- **FR-010a**: As fases "Lista de Tarefas" e "Execução" MUST poder apenas ser renomeadas: o sistema MUST impedir sua remoção e MUST mantê-las sempre como as duas últimas fases, nessa ordem; novas fases MUST ser inseridas antes delas.
- **FR-011**: Configurar os agentes do pipeline de uma fase existente MUST continuar permitido a qualquer momento, inclusive com entregas ativas.

**Bloqueio por entregas ativas**

- **FR-012**: O sistema MUST permitir adicionar, remover ou renomear fases somente quando o projeto não tiver nenhuma entrega ativa (não arquivada).
- **FR-013**: Com entregas ativas, a aba MUST exibir os controles de edição desabilitados e uma mensagem com a quantidade de entregas ativas e a orientação de arquivá-las ou excluí-las.
- **FR-014**: O sistema MUST recusar alterações de fases feitas com entregas ativas por qualquer meio, inclusive fora da interface, e MUST verificar a condição no momento do salvamento, tratando a criação concorrente de entregas sem deixar estado misto.
- **FR-015**: Usuários conectados MUST ver a nova configuração de fases em tempo real após o salvamento.

**Fim do desarquivamento**

- **FR-016**: A partir da implantação desta funcionalidade, o sistema MUST recusar o desarquivamento de qualquer entrega, por qualquer usuário (inclusive administradores) e por qualquer meio.
- **FR-017**: A opção "Desarquivar" MUST ser removida de todas as telas, e a permissão "desarquivar entrega" MUST deixar de ser concedida a qualquer usuário.
- **FR-018**: O histórico de arquivamentos e desarquivamentos já registrado antes desta funcionalidade MUST ser preservado e continuar visível no relatório.
- **FR-019**: A exclusão de entregas por administradores (inclusive arquivadas) MUST continuar funcionando como hoje.

**Registro de auditoria do relatório**

- **FR-020**: Ao arquivar uma entrega, o sistema MUST gravar, na mesma operação do arquivamento, um registro de auditoria com todo o conteúdo usado para montar o relatório da entrega naquele momento, incluindo os nomes e a ordem das fases vigentes, os dados de cada fase, o resumo de execuções, o resultado da última execução de cada agente (completo, sem truncamento), os cards e o histórico de arquivamento.
- **FR-021**: O registro de auditoria MUST ser imutável: nenhum usuário pode editá-lo, e alterações posteriores em fases, agentes ou projeto MUST não afetá-lo.
- **FR-022**: O registro de auditoria MUST incluir a data/hora de geração e uma versão do formato, para que seja interpretável no futuro mesmo que o formato do relatório evolua.
- **FR-023**: Entregas já arquivadas no momento da implantação MUST receber seu registro de auditoria gerado a partir dos dados existentes, identificado como gerado retroativamente.
- **FR-024**: O registro de auditoria MUST ser removido apenas junto com a exclusão da entrega por um administrador.
- **FR-025**: O relatório exibido ao abrir uma entrega arquivada MUST ser montado a partir do registro de auditoria da entrega, e não dos dados atuais; entregas arquivadas são exibidas sempre como eram no momento do arquivamento. Nesta versão, não há tela para consultar o registro bruto.
- **FR-026**: A remoção de uma fase MUST não apagar os dados que entregas arquivadas tenham produzido nela.

### Key Entities

- **Fase de Entrega (configuração do projeto)**: etapa nomeada e ordenada do fluxo de um projeto; tem nome, posição e, quando aplicável, um papel especial (gerar cards / Execução). Cada fase tem seu pipeline de agentes.
- **Pipeline da Fase**: sequência de agentes configurada para uma fase; é descartado quando a fase é removida.
- **Entrega (Delivery)**: passa a percorrer as fases configuradas do seu projeto; quando arquivada, é permanente.
- **Dados da Fase da Entrega**: conteúdo, status e artefatos produzidos por uma entrega em uma fase; preservados mesmo que a fase seja removida depois.
- **Registro de Auditoria do Relatório**: cópia fixa e imutável de todo o conteúdo do relatório de uma entrega no momento do arquivamento (ou gerada retroativamente para entregas já arquivadas), com data de geração e versão do formato; uma por entrega arquivada.
- **Registro de Arquivamento**: histórico existente de arquivamentos/desarquivamentos; passa a receber apenas arquivamentos.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário consegue adicionar, renomear ou remover uma fase e salvar em menos de 1 minuto.
- **SC-002**: 100% das tentativas de alterar fases com entregas ativas no projeto são recusadas sem alterar nada.
- **SC-003**: 100% das tentativas de desarquivar uma entrega, por qualquer usuário, são recusadas.
- **SC-004**: 100% das entregas arquivadas (novas e já existentes) têm um registro de auditoria cujo conteúdo corresponde ao relatório do momento do arquivamento (ou da implantação, para as retroativas).
- **SC-005**: Após renomear ou remover fases, os registros de auditoria de entregas arquivadas permanecem 100% idênticos ao que foi gravado.
- **SC-006**: Novas entregas criadas após uma alteração percorrem exatamente a sequência de fases configurada, sem erros, em 100% dos casos.
- **SC-007**: Outros usuários conectados veem a nova configuração de fases em até 2 segundos após o salvamento.

---

## Assumptions

- "Entrega ativa" significa entrega não arquivada; entregas excluídas não existem mais e não contam.
- As fases são configuradas por projeto, como os pipelines de agentes já são hoje.
- Qualquer usuário autenticado pode editar as fases (a tela de pipelines não tem restrição de permissão hoje); a restrição pedida é apenas a ausência de entregas ativas.
- Reordenar fases já existentes não foi pedido; a posição é escolhida ao adicionar uma fase. Reordenação livre fica fora do escopo desta versão.
- A fase "Execução" (Kanban) e as colunas do Kanban não são afetadas pela edição de fases, exceto pela possibilidade de renomear a fase "Execução".
- O pedido diz que o registro em JSON serve "apenas para auditoria"; por decisão do usuário, ele também é a fonte do relatório exibido, para que entregas arquivadas sempre apareçam como eram. Ele não é exposto em tela própria.
- "Não poderão ser desarquivadas por nenhum usuário" vale para todas as entregas arquivadas, inclusive as arquivadas antes desta funcionalidade.
- O registro de auditoria fica guardado junto da entrega como um documento estruturado e não terá tela de consulta nesta versão; acesso futuro para auditoria será definido em outra funcionalidade.
- A mudança de fases fixas para configuráveis altera o Princípio III da constituição (fases fixas de refinamento) e o esquema de dados; ambas serão registradas em ADR e, se necessário, em emenda à constituição.
