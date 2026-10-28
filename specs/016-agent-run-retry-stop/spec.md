# Feature Specification: Reiniciar e Parar a Execução de um Agente no Card

**Feature Branch**: `feature/9dd3cd6a-possibilidade-de-disparar-uma-run-dentro`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Possibilidade de disparar uma run dentro de um card novamente. Hoje, quando uma cadeia de agentes está configurada e um dos agentes falha, não é possível disparar novamente o runner do agente problemático. Possibilitar o disparo ou parada do run de um agente específico através da interface do card; exibir ícone de 'reiniciar' e 'parar' conforme o status atual. Deve funcionar independentemente da quantidade de agentes, manter o artefato anterior e ser chamado exatamente como no fluxo automático, estar disponível também por MCP e usar a última versão do agente."

---

## Contexto atual

Quando um card entra numa coluna, a cadeia de agentes configurada para aquela coluna é disparada no runner local do projeto. Cada agente da cadeia gera uma execução (run) própria, e um agente pode receber como entrada o resultado (artefato) do agente anterior.

Hoje as ações disponíveis valem para o card inteiro:

- **Cancelar** interrompe toda a cadeia em andamento.
- **Tentar novamente** dispara a cadeia inteira da coluna desde o primeiro agente.

Consequências:

- Se o terceiro de quatro agentes falha, não há como executar novamente só ele: é preciso reexecutar os agentes que já tinham concluído com sucesso, gastando tempo e produzindo artefatos novos no lugar dos que já estavam bons.
- Não há como interromper um agente específico para ajustar suas instruções e depois retomar a cadeia a partir dele.
- O controle não existe por agente nem na interface nem pela integração com assistentes (MCP).

Esta feature permite parar e reiniciar a execução de um agente específico da cadeia do card, retomando a cadeia a partir dele com os artefatos já produzidos pelos agentes anteriores e com a versão mais recente da configuração do agente.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Reiniciar um agente que falhou (Priority: P1)

Um desenvolvedor acompanha um card cuja coluna tem uma cadeia de agentes. Um dos agentes falha. No detalhe do card, ao lado desse agente, aparece o ícone "reiniciar". Ao clicar, o agente é executado novamente, recebendo o mesmo artefato do agente anterior que teria recebido no fluxo automático; se ele concluir com sucesso, a cadeia segue normalmente para os agentes seguintes.

**Why this priority**: É a dor principal relatada: hoje uma falha no meio da cadeia obriga a reexecutar tudo ou a mover o card manualmente.

**Independent Test**: Configurar uma coluna com 3 agentes encadeados, fazer o 2º falhar, clicar em "reiniciar" no 2º e verificar que o 1º não é reexecutado, que o 2º recebe o artefato do 1º e que o 3º é executado em seguida.

**Acceptance Scenarios**:

1. **Given** um card com cadeia de 3 agentes em que o 1º concluiu e o 2º falhou, **When** o usuário clica em "reiniciar" no 2º agente, **Then** o 2º agente é executado novamente recebendo o artefato produzido pelo 1º, sem reexecutar o 1º.
2. **Given** o 2º agente reiniciado concluiu com sucesso, **When** a execução termina, **Then** o 3º agente é executado na sequência, exatamente como no fluxo automático.
3. **Given** a cadeia reiniciada concluiu com sucesso e a coluna tem avanço automático ligado, **When** o último agente termina, **Then** o card avança para a próxima coluna como no fluxo automático.
4. **Given** uma coluna com um único agente que falhou, **When** o usuário clica em "reiniciar" nesse agente, **Then** ele é executado novamente.
5. **Given** um agente foi reiniciado, **When** o usuário consulta o histórico de execuções do card, **Then** a execução anterior (com falha) continua registrada e a nova aparece como uma execução adicional do mesmo agente.

---

### User Story 2 - Parar um agente em execução (Priority: P1)

Durante a execução de um agente, o desenvolvedor percebe que as instruções estão erradas. No detalhe do card, ao lado do agente em execução, aparece o ícone "parar". Ao clicar, a execução do agente é interrompida e os agentes seguintes da cadeia não são disparados.

**Why this priority**: Parar é o par necessário do reiniciar: sem ele, o usuário não consegue interromper um agente para corrigir instruções sem cancelar o card inteiro.

**Independent Test**: Disparar uma cadeia de 2 agentes, clicar em "parar" no 1º durante a execução e verificar que ele termina com status de interrompido, que o 2º não é executado e que o ícone muda para "reiniciar".

**Acceptance Scenarios**:

1. **Given** um agente da cadeia está em execução, **When** o usuário clica em "parar" nesse agente, **Then** a execução é interrompida no runner e o agente passa a constar como interrompido.
2. **Given** um agente foi parado, **When** a interrupção é concluída, **Then** os agentes seguintes da cadeia não são executados e ficam marcados como não executados.
3. **Given** um agente foi parado, **When** o usuário visualiza o card, **Then** o ícone "parar" desse agente é substituído pelo ícone "reiniciar".

---

### User Story 3 - Reiniciar com a versão mais recente do agente (Priority: P2)

O desenvolvedor parou um agente, ajustou as instruções dele no catálogo de agentes e clicou em "reiniciar". A nova execução usa as instruções ajustadas, não as da execução anterior.

**Why this priority**: Torna o ciclo "parar → ajustar → reiniciar" útil; sem isso, reiniciar repetiria o mesmo erro.

**Independent Test**: Parar um agente, alterar suas instruções, reiniciar e verificar que a nova execução registra a configuração alterada.

**Acceptance Scenarios**:

1. **Given** um agente foi parado e teve suas instruções alteradas, **When** o usuário o reinicia, **Then** a nova execução usa a configuração atual do agente.
2. **Given** um agente reiniciado e os agentes seguintes da cadeia, **When** a cadeia prossegue, **Then** cada agente seguinte também é executado com a sua configuração atual no momento em que a cadeia foi retomada.

---

### User Story 4 - Reiniciar e parar pelo MCP (Priority: P2)

Um assistente conectado via MCP consulta as execuções de um card, identifica o agente que falhou e solicita reiniciá-lo; ou identifica um agente em execução e solicita pará-lo. O comportamento é idêntico ao da interface.

**Why this priority**: O MCP é um canal de primeira classe do produto; a operação precisa estar disponível para automações e assistentes.

**Independent Test**: Pelo MCP, listar as execuções de um card com agente falho, pedir o reinício desse agente e verificar o mesmo resultado obtido pela interface; repetir com "parar".

**Acceptance Scenarios**:

1. **Given** um card com um agente falho, **When** o assistente solicita o reinício desse agente pelo MCP, **Then** o agente é executado novamente com as mesmas regras da interface.
2. **Given** um card com um agente em execução, **When** o assistente solicita parar esse agente pelo MCP, **Then** a execução é interrompida com as mesmas regras da interface.
3. **Given** uma solicitação inválida (agente já em execução para reiniciar, ou agente não em execução para parar), **When** o assistente a envia, **Then** recebe um erro de conflito com mensagem explicando o motivo.

---

### Edge Cases

- **Runner offline ao reiniciar**: o pedido é aceito e o card fica na fila, como no fluxo automático; a cadeia é retomada a partir do agente escolhido quando o runner voltar.
- **Reiniciar enquanto outro agente do card está em execução**: não é permitido; o ícone "reiniciar" não é exibido e o pedido via MCP retorna conflito. Só existe uma execução em andamento por card.
- **Reiniciar um agente cujo antecessor não concluiu com sucesso** (ex.: o 1º falhou e o 3º nunca rodou): não é permitido reiniciar o 3º; só agentes cujos antecessores na cadeia concluíram com sucesso podem ser reiniciados.
- **Reiniciar um agente que já concluiu com sucesso**: permitido (desde que os antecessores tenham concluído), retomando a cadeia a partir dele; útil após ajustar instruções.
- **Cadeia da coluna alterada depois da execução** (agentes adicionados, removidos ou reordenados): o reinício segue a cadeia atual da coluna; se o agente escolhido não fizer mais parte dela, o pedido é recusado com mensagem orientando a usar "tentar novamente" no card.
- **Agente excluído do catálogo**: o reinício é recusado com mensagem clara.
- **Runner desconecta durante o agente reiniciado**: mesmo tratamento do fluxo automático (card marcado como runner desconectado, execução registrada como falha).
- **Card movido de coluna**: os controles por agente passam a se referir à cadeia da nova coluna; execuções de colunas anteriores ficam apenas no histórico, sem ícones de reiniciar/parar.
- **Card arquivado**: não exibe controles e pedidos via MCP retornam conflito.
- **Cliques repetidos**: um segundo clique em "reiniciar" ou "parar" enquanto o primeiro está sendo processado não gera execução duplicada.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O detalhe do card MUST listar cada agente da cadeia da coluna atual com o status da sua execução mais recente (pendente, em execução, sucesso, falha, interrompido, não executado).
- **FR-002**: O sistema MUST exibir o ícone "parar" ao lado de um agente somente enquanto ele estiver em execução.
- **FR-003**: O sistema MUST exibir o ícone "reiniciar" ao lado de um agente somente quando: o agente não está em execução, nenhum outro agente do card está em execução, e todos os agentes anteriores a ele na cadeia concluíram com sucesso na execução mais recente.
- **FR-004**: Os ícones MUST ter rótulo acessível/tooltip ("Reiniciar agente", "Parar agente") e refletir mudanças de status em tempo real, sem recarregar a página.
- **FR-005**: Ao parar um agente, o sistema MUST interromper sua execução no runner, registrá-la como interrompida, não disparar os agentes seguintes e marcá-los como não executados.
- **FR-006**: Ao reiniciar um agente, o sistema MUST executá-lo e, em caso de sucesso, prosseguir com os agentes seguintes da cadeia, exatamente como no fluxo automático (incluindo ações da coluna e avanço automático quando habilitado).
- **FR-007**: Ao reiniciar um agente, o sistema MUST NOT reexecutar os agentes anteriores; o agente reiniciado MUST receber como entrada o artefato da última execução bem-sucedida do agente imediatamente anterior, quando estiver configurado para encadear com o anterior.
- **FR-008**: O reinício MUST usar a mesma branch, título, descrição e contexto do card usados no fluxo automático.
- **FR-009**: O reinício MUST usar a configuração atual (mais recente) do agente reiniciado e dos agentes seguintes no momento do pedido.
- **FR-010**: O sistema MUST preservar no histórico todas as execuções anteriores (com seus artefatos e logs); um reinício gera uma nova execução, sem sobrescrever as anteriores.
- **FR-011**: As operações de reiniciar e parar MUST funcionar para qualquer quantidade de agentes na cadeia, inclusive cadeias com um único agente.
- **FR-012**: As operações de reiniciar e parar um agente específico MUST estar disponíveis pelo MCP, com as mesmas regras e mensagens de erro da interface.
- **FR-013**: Pedidos inválidos (fora das condições de FR-002/FR-003, card arquivado, agente fora da cadeia atual, agente excluído) MUST ser recusados com erro de conflito e mensagem explicativa, sem alterar o estado do card.
- **FR-014**: Se não houver runner disponível no momento do reinício, o card MUST ficar na fila e a cadeia MUST ser retomada a partir do agente escolhido quando um runner se conectar.
- **FR-015**: As ações existentes no nível do card ("cancelar" e "tentar novamente" a cadeia inteira) MUST continuar funcionando sem alteração.
- **FR-016**: A operação MUST respeitar as mesmas permissões já exigidas para mover, cancelar ou tentar novamente um card.

### Key Entities

- **Execução de agente (run)**: registro de uma execução de um agente da cadeia para um card; tem agente, posição na cadeia, status, artefato produzido, logs, erro, início e fim. Um reinício cria uma nova execução para o mesmo agente e posição.
- **Cadeia da coluna**: lista ordenada de agentes configurada para a coluna do card; define a ordem e se cada agente recebe o artefato do anterior.
- **Card**: mantém o status geral da execução em andamento; só pode ter uma execução de cadeia ativa por vez.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Após a falha de um agente no meio de uma cadeia, o usuário consegue reexecutá-lo com no máximo 1 clique a partir do detalhe do card.
- **SC-002**: Em 100% dos reinícios, nenhum agente anterior ao reiniciado é reexecutado.
- **SC-003**: O status exibido (e o ícone correspondente) reflete a mudança de estado do agente em até 2 segundos após ela ocorrer.
- **SC-004**: Ao parar um agente, a execução é interrompida em até 5 segundos com o runner conectado, e nenhum agente seguinte é disparado.
- **SC-005**: Em 100% dos reinícios realizados após edição do agente, a nova execução usa a configuração editada.
- **SC-006**: Reiniciar e parar pelo MCP produz o mesmo resultado que pela interface em todos os cenários de aceitação.

## Assumptions

- "Reiniciar" retoma a cadeia a partir do agente escolhido (ele e os seguintes), já que o pedido exige comportamento idêntico ao do fluxo automático; não existe modo de "executar só este agente e parar".
- "Parar" um agente interrompe o restante da cadeia; os agentes seguintes não rodam até um reinício.
- "Manter o artefato anterior" significa usar o artefato já produzido pelo agente antecessor como entrada e preservar no histórico os artefatos e logs das execuções anteriores.
- Os controles por agente valem apenas para a cadeia da coluna atual do card; não se aplicam aos pipelines das fases de Entrega.
- A branch do card é reaproveitada; o estado do código no repositório local é o deixado pelas execuções anteriores (não há rollback automático de alterações).
- O status "não executado" já existe para agentes que não rodaram por interrupção ou falha anterior.
