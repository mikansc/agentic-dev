# Feature Specification: Cards Avulsos no Kanban

**Feature Branch**: `014-standalone-cards`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Quero que seja possível cadastrar cards no kanban sem necessariamente seguir o fluxo de Entrega."

---

## Contexto atual

Hoje todo card do Kanban pertence obrigatoriamente a uma Entrega. Os cards nascem quando a Entrega avança da fase de Lista de Tarefas: cada tarefa vira um card no Backlog. Existe também uma forma de criar um card solto dentro de uma Entrega ativa, mas ela só está disponível pela integração com assistentes (MCP); a interface não tem botão de "novo card".

Consequências:

- Para registrar um trabalho pequeno (um bug, um ajuste, uma tarefa técnica) é preciso abrir uma Entrega e percorrer as fases de refinamento, ou pendurar o card numa Entrega que não tem relação com ele.
- O Board só mostra cards de Entregas ativas; arquivar ou excluir uma Entrega leva junto todos os seus cards.
- Depois de criado, um card não pode ser editado, excluído nem trocar de Entrega.

Esta feature permite criar cards direto no Kanban, com vínculo a uma Entrega opcional, e editar, excluir e (des)vincular cards enquanto ainda estão no Backlog. O pipeline de agentes por coluna não muda: um card avulso anda pelo Kanban exatamente como um card de Entrega.

---

## Clarifications

### Session 2026-10-27

Decisões tomadas em sessão de levantamento antes da especificação:

- Q: Como o card avulso se relaciona com Entregas? → A: O vínculo com Entrega passa a ser opcional. Ao criar, o usuário escolhe uma Entrega ativa ou "Nenhuma" (padrão).
- Q: Onde o card é cadastrado? → A: No Board (botão "+ Novo card"), na API e no MCP.
- Q: Em qual coluna o card nasce? → A: Sempre no Backlog.
- Q: O card avulso usa o mesmo pipeline de agentes? → A: Sim: mesmos agentes por coluna, mesma regra de branch e de avanço automático.
- Q: Quais campos o formulário pede? → A: Título (obrigatório), descrição (opcional) e Entrega (opcional, padrão "Nenhuma").
- Q: Como diferenciar no Board? → A: Cards vinculados mostram um ícone de Entrega com tooltip contendo o nome da Entrega; cards avulsos não mostram ícone.
- Q: O card pode ser editado ou excluído? → A: Sim, só enquanto está no Backlog e sem execução de agente em andamento. Vale para qualquer card, avulso ou de Entrega.
- Q: O vínculo com a Entrega é fixo? → A: Não: pode ser criado, trocado ou removido depois, nas mesmas condições da edição (Backlog, sem execução em andamento).
- Q: A quais Entregas um card pode ser vinculado? → A: A qualquer Entrega ativa (não arquivada), em qualquer fase.
- Q: O que acontece com os cards vinculados quando a Entrega é arquivada ou excluída? → A: Seguem a Entrega, como hoje, inclusive os que nasceram avulsos.
- Q: Onde ficam os avulsos arquivados (deploy confirmado em Production)? → A: Só consultáveis pela API e pelo MCP; sem tela nova nesta entrega.
- Q: Editar, excluir e (des)vincular também pela API e MCP? → A: Sim, com a mesma permissão exigida hoje para criar e mover cards.
- Q: A exclusão é definitiva? → A: Sim: apaga o card, suas execuções e seus logs. Pede confirmação na interface e confirmação explícita no MCP.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Criar card avulso pelo Board (Priority: P1)

Como desenvolvedor, quero criar um card direto no Kanban, informando só título e descrição, sem abrir uma Entrega, para registrar e executar trabalhos pequenos com o mesmo pipeline de agentes.

**Why this priority**: É o núcleo da feature. Sozinha, já elimina a obrigação de percorrer o fluxo de Entrega para um trabalho pequeno.

**Independent Test**: Num projeto sem nenhuma Entrega ativa, abrir o Board, clicar em "+ Novo card", preencher o título e salvar; verificar que o card aparece no fim do Backlog sem ícone de Entrega. Mover o card para To Do e verificar que os agentes da coluna são disparados e uma branch é atribuída ao card.

**Acceptance Scenarios**:

1. **Given** o Board de um projeto, **When** o usuário clica em "+ Novo card", **Then** abre um formulário com Título (obrigatório), Descrição (opcional) e Entrega (opcional, com "Nenhuma" selecionada).
2. **Given** o formulário aberto, **When** o usuário salva só com o título, **Then** o card é criado no fim do Backlog, sem vínculo com Entrega e sem ícone de Entrega.
3. **Given** o formulário aberto, **When** o usuário tenta salvar com o título vazio ou só com espaços, **Then** o card não é criado e o campo Título indica o erro.
4. **Given** um card avulso no Backlog, **When** o usuário o move para outra coluna, **Then** os agentes daquela coluna são disparados exatamente como num card de Entrega (branch, logs em tempo real, avanço automático).
5. **Given** outro usuário com o mesmo Board aberto, **When** um card avulso é criado, **Then** ele aparece no Board desse outro usuário sem recarregar a página.
6. **Given** um projeto sem nenhuma Entrega, **When** o usuário abre o Board, **Then** o Board está disponível e o botão "+ Novo card" pode ser usado.

---

### User Story 2 - Criar card já vinculado a uma Entrega (Priority: P2)

Como desenvolvedor, quero, ao criar um card, poder escolher uma Entrega ativa, para que trabalhos que surgem durante uma Entrega fiquem registrados nela (relatório, histórico, arquivamento).

**Why this priority**: Amplia a US1 e substitui, na interface, a criação de card solto que hoje só existe via MCP.

**Independent Test**: Com uma Entrega ativa, criar um card escolhendo essa Entrega; verificar que o card aparece com o ícone de Entrega e que passar o mouse mostra o nome dela; abrir o relatório da Entrega e verificar que o card está lá.

**Acceptance Scenarios**:

1. **Given** o formulário de novo card, **When** o usuário abre o seletor de Entrega, **Then** ele lista "Nenhuma" e todas as Entregas ativas do projeto, qualquer que seja a fase de cada uma; Entregas arquivadas não aparecem.
2. **Given** uma Entrega ativa selecionada, **When** o usuário salva, **Then** o card é criado no Backlog vinculado a essa Entrega e mostra o ícone de Entrega.
3. **Given** um card vinculado no Board, **When** o usuário passa o mouse sobre o ícone de Entrega, **Then** aparece um tooltip com o nome da Entrega.
4. **Given** a Entrega escolhida foi arquivada por outra pessoa enquanto o formulário estava aberto, **When** o usuário salva, **Then** o card não é criado e o usuário vê uma mensagem informando que a Entrega não está mais ativa.

---

### User Story 3 - Editar, (des)vincular e excluir cards no Backlog (Priority: P2)

Como desenvolvedor, quero corrigir título e descrição, trocar a Entrega de um card ou excluí-lo enquanto ele ainda está no Backlog, para manter o quadro limpo e correto antes que os agentes trabalhem nele.

**Why this priority**: Sem edição, um erro de digitação ou de vínculo exige criar um card novo e deixar o errado parado no Backlog.

**Independent Test**: Criar um card avulso, editá-lo mudando título, descrição e vinculando-o a uma Entrega; verificar o ícone. Desvinculá-lo e verificar que o ícone some. Excluí-lo, confirmar no diálogo e verificar que ele sumiu do Board. Mover outro card para To Do e verificar que as ações de editar e excluir não estão mais disponíveis.

**Acceptance Scenarios**:

1. **Given** um card (avulso ou de Entrega) no Backlog sem execução em andamento, **When** o usuário abre o card, **Then** ele vê as ações "Editar" e "Excluir".
2. **Given** a edição aberta, **When** o usuário altera título, descrição e/ou Entrega (incluindo "Nenhuma") e salva, **Then** o card é atualizado no Board de todos que o estão vendo, e o ícone de Entrega aparece, muda ou some conforme o novo vínculo.
3. **Given** um card que nasceu de uma Entrega (pela Lista de Tarefas), **When** o usuário o desvincula no Backlog, **Then** ele passa a ser um card avulso e deixa de aparecer no relatório dessa Entrega.
4. **Given** um card no Backlog, **When** o usuário clica em "Excluir", **Then** um diálogo pede confirmação, explicando que a exclusão é definitiva; ao confirmar, o card, suas execuções e seus logs são apagados e ele some do Board de todos.
5. **Given** um card fora do Backlog, ou no Backlog com execução em andamento, **When** o usuário abre o card, **Then** as ações "Editar" e "Excluir" não estão disponíveis.
6. **Given** a edição aberta, **When** outra pessoa move o card para fora do Backlog antes do salvamento, **Then** a alteração é recusada e o usuário vê uma mensagem explicando que o card não está mais no Backlog.

---

### User Story 4 - Criar e gerenciar cards avulsos pela API e pelo MCP (Priority: P3)

Como desenvolvedor que usa um assistente de IA, quero criar, editar, (des)vincular e excluir cards pelo MCP (e pela API), com as mesmas regras da interface, para registrar trabalho sem sair da conversa com o assistente.

**Why this priority**: O MCP já cria cards dentro de Entregas; esta história estende-o aos novos casos. A interface (US1–US3) entrega o valor principal.

**Independent Test**: Pelo MCP, criar um card sem informar Entrega e verificar que ele aparece no Board sem ícone; atualizar seu título e vinculá-lo a uma Entrega; tentar excluí-lo sem confirmação e verificar a recusa; excluí-lo com confirmação.

**Acceptance Scenarios**:

1. **Given** o MCP conectado com token de escrita, **When** o assistente cria um card sem Entrega, **Then** o card é criado no Backlog do projeto informado, sem vínculo.
2. **Given** o MCP, **When** o assistente cria um card informando uma Entrega ativa, **Then** o comportamento é o mesmo de hoje (card no Backlog, vinculado).
3. **Given** um card no Backlog sem execução em andamento, **When** o assistente atualiza título, descrição e/ou vínculo, **Then** a mudança é aplicada e aparece em tempo real no Board.
4. **Given** um card, **When** o assistente pede a exclusão sem confirmação explícita, **Then** a exclusão é recusada com uma mensagem pedindo confirmação; com confirmação, o card é excluído definitivamente.
5. **Given** um token somente leitura, **When** o assistente tenta criar, editar ou excluir um card, **Then** a operação é recusada por falta de permissão.
6. **Given** um card avulso arquivado após deploy em Production, **When** o assistente consulta o card ou o board incluindo arquivados, **Then** o card é retornado.

---

### Edge Cases

- **Projeto sem Entregas**: o Board fica disponível e só exibe cards avulsos (ou fica vazio); o seletor de Entrega mostra apenas "Nenhuma".
- **Entrega arquivada**: os cards vinculados a ela (inclusive os que nasceram avulsos) somem do Board, como hoje. Cards avulsos não são afetados.
- **Entrega excluída**: os cards vinculados a ela são apagados junto, como hoje. Cards avulsos não são afetados.
- **Vincular a uma Entrega arquivada** (pela API, MCP, ou formulário desatualizado): recusado com mensagem de que a Entrega não está ativa.
- **Vincular a uma Entrega de outro projeto**: recusado como Entrega não encontrada no projeto.
- **Card de Entrega arquivada** pela API/MCP: editar, (des)vincular e excluir são recusados como hoje são recusadas as ações sobre cards de Entregas arquivadas.
- **Card com execução em andamento no Backlog** (o Backlog também pode ter agentes configurados): editar, (des)vincular e excluir são recusados até a execução terminar ou ser cancelada.
- **Card em fila aguardando runner** (runner offline): conta como execução pendente; editar, (des)vincular e excluir ficam bloqueados até que ela seja cancelada ou executada. Quando o runner volta, cards avulsos em fila são executados como os de Entrega.
- **Título com mais de 300 caracteres**: recusado, como hoje na criação de cards de Entrega.
- **Mudança de título depois que a branch foi criada**: não se aplica, pois a edição só é permitida no Backlog; a branch é atribuída na primeira execução e não muda depois.
- **Exclusão concorrente**: se o card foi excluído por outra pessoa, o Board remove o card em tempo real e uma tentativa de editar ou excluir de novo recebe "card não encontrado".
- **Posição no Backlog**: ao ser criado, o card vai para o fim do Backlog do projeto; ao trocar de vínculo, mantém sua posição.
- **Avulso arquivado após deploy**: some do Board e não aparece em nenhum relatório ou histórico de Entrega; só pode ser consultado pela API/MCP.

## Requirements *(mandatory)*

### Functional Requirements

**Modelo e regras**

- **FR-001**: Um card MUST pertencer a um projeto e MAY pertencer a no máximo uma Entrega desse projeto; card sem Entrega é chamado de "card avulso".
- **FR-002**: Os cards já existentes MUST continuar vinculados às suas Entregas após a mudança, sem perda de dados.
- **FR-003**: Todo card criado manualmente (interface, API ou MCP) MUST nascer no Backlog, na última posição.
- **FR-004**: O vínculo de um card só MAY apontar para uma Entrega ativa (não arquivada) do mesmo projeto, em qualquer fase.
- **FR-005**: Editar título/descrição, criar/trocar/remover o vínculo e excluir um card MUST ser permitidos apenas quando o card está no Backlog, não está arquivado, não tem execução em andamento ou em fila e, se vinculado, sua Entrega está ativa. Fora dessas condições, a operação MUST ser recusada com mensagem explicando o motivo.
- **FR-006**: A exclusão de um card MUST ser definitiva, apagando o card, suas execuções e seus logs.
- **FR-007**: Cards avulsos MUST percorrer o Kanban com o mesmo comportamento dos cards de Entrega: disparo dos agentes da coluna ao entrar nela, atribuição de branch na primeira execução, streaming de logs, avanço automático, nova tentativa, cancelamento, fila quando o runner está offline e arquivamento após deploy em Production.
- **FR-008**: Ao arquivar ou excluir uma Entrega, os cards vinculados a ela no momento MUST seguir o comportamento atual (sumir do Board / ser apagados); cards avulsos MUST NOT ser afetados.
- **FR-009**: Criar, editar, (des)vincular e excluir cards MUST exigir a mesma permissão exigida hoje para criar e mover cards (incluindo escopo de escrita para tokens de acesso).

**Board (interface)**

- **FR-010**: O Board MUST exibir os cards não arquivados do projeto que são avulsos ou pertencem a Entregas ativas.
- **FR-011**: O Board MUST oferecer o botão "+ Novo card", que abre um formulário com Título (obrigatório, até 300 caracteres, não vazio), Descrição (opcional) e Entrega (opcional; opções "Nenhuma" e as Entregas ativas do projeto; padrão "Nenhuma").
- **FR-012**: Cards vinculados MUST exibir um ícone de Entrega cujo tooltip mostra o nome da Entrega; cards avulsos MUST NOT exibir esse ícone.
- **FR-013**: Para cards que atendem às condições do FR-005, o detalhe do card MUST oferecer as ações "Editar" (título, descrição e Entrega, com o mesmo formulário da criação) e "Excluir"; para os demais, essas ações MUST NOT estar disponíveis.
- **FR-014**: "Excluir" MUST pedir confirmação em diálogo que informa que a exclusão é definitiva, antes de excluir.
- **FR-015**: Criação, edição, troca de vínculo e exclusão de cards MUST refletir em tempo real no Board de todos os usuários conectados ao projeto.
- **FR-016**: Erros de validação ou de regra (FR-004, FR-005) MUST ser exibidos ao usuário com mensagem compreensível, sem perder o que foi digitado no formulário.

**API e MCP**

- **FR-017**: A API MUST permitir criar um card no projeto informando título, descrição e, opcionalmente, a Entrega; a criação de card dentro de uma Entrega, que existe hoje, MUST continuar funcionando.
- **FR-018**: A API MUST permitir editar título, descrição e vínculo de um card e excluí-lo, aplicando as regras do FR-004 e do FR-005.
- **FR-019**: A ferramenta de criação de card do MCP MUST aceitar criação sem Entrega (informando o projeto).
- **FR-020**: O MCP MUST oferecer ferramentas para editar um card (título, descrição, vínculo) e para excluí-lo; a exclusão MUST exigir confirmação explícita e ser recusada sem ela.
- **FR-021**: As consultas de card e de board da API e do MCP MUST retornar cards avulsos, inclusive os arquivados quando a consulta pedir arquivados, indicando se o card está vinculado e a qual Entrega.

**Qualidade**

- **FR-022**: Os novos comportamentos MUST ter testes automatizados cobrindo criação com e sem Entrega, edição, (des)vínculo, exclusão, as recusas do FR-004 e do FR-005, a exibição de avulsos no Board, a execução de cards avulsos em fila quando o runner volta e as novas ferramentas do MCP.

### Key Entities

- **Card (tarefa do Kanban)**: título, descrição, coluna, posição, estado de execução, branch e vínculo **opcional** com uma Entrega. Pertence sempre a um projeto. Sem Entrega, é um card avulso.
- **Entrega**: inalterada. Continua gerando cards pela Lista de Tarefas e agrupa, em relatório e histórico, os cards vinculados a ela no momento da consulta.
- **Execução e log do card**: inalterados; são apagados junto quando o card é excluído.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário cria um card avulso no Board em no máximo 3 interações (abrir formulário, digitar título, salvar) e em menos de 30 segundos, sem criar ou abrir nenhuma Entrega.
- **SC-002**: 100% dos cards avulsos movidos para colunas com agentes configurados disparam os mesmos agentes que um card de Entrega dispararia na mesma coluna.
- **SC-003**: 100% dos cards existentes antes da mudança continuam vinculados às mesmas Entregas e visíveis nos mesmos lugares depois dela.
- **SC-004**: Criação, edição e exclusão de um card aparecem no Board dos demais usuários conectados em até 2 segundos, sem recarregar a página.
- **SC-005**: Nenhuma operação de edição, (des)vínculo ou exclusão é aplicada a um card fora do Backlog ou com execução em andamento.
- **SC-006**: Nenhuma regressão no fluxo de Entrega: todos os testes automatizados existentes de cards, Entregas, relatório e MCP continuam passando.

## Assumptions

- A permissão para criar e mover cards hoje é a de qualquer usuário autenticado, com escopo de escrita no caso de tokens de acesso; as novas operações seguem a mesma regra, inclusive a exclusão (diferente da exclusão de Entrega, que exige permissão de administrador).
- A edição de cards no Backlog vale também para cards gerados pela Lista de Tarefas: não há distinção entre cards por origem depois de criados.
- O relatório e o histórico de uma Entrega mostram os cards vinculados a ela no momento da consulta; um card desvinculado deixa de aparecer neles, e um card vinculado depois passa a aparecer.
- Não há filtro novo no Board nem tela de histórico de avulsos arquivados nesta entrega.
- Não há campos novos no card (prioridade, tipo, etiquetas); ficam para uma entrega futura.
- A regra de nome de branch não muda: deriva do identificador e do título do card na primeira execução.
- **Dependência de governança**: a constituição (Princípio II) diz que cards arquivados em Production continuam "ligados à sua Entrega", e o Princípio III descreve a Lista de Tarefas como geradora dos cards. Esta feature torna o vínculo opcional, então exige emenda da constituição e, por mudar o esquema do banco, um ADR, conforme a seção Governance.
