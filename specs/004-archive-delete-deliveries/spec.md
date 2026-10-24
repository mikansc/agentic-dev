# Feature Specification: Arquivamento e Exclusão de Entregas

**Feature Branch**: `004-archive-delete-deliveries`

**Created**: 2026-10-24

**Status**: Draft

**Input**: User description: "Um projeto pode ter diversas entregas. Quero ter a opção de arquivar uma entrega ou de apagá-la do projeto. O arquivamento tira a entrega da lista de entregas e a coloca em um arquivo. Entregas arquivadas viram somente leitura. Deve-se exibir um campo para informar um motivo para o arquivamento. Ao acessar uma tarefa arquivada, deve-se abrir um relatório de uma página com os detalhes daquela entrega (cada etapa, resumo das execuções, resultado apenas da última execução, etc.) Para a exclusão de tarefas, somente usuários administradores poderão fazê-lo. Como ainda não existe RBAC implementado neste projeto, faça uma implementação mínima para indicar que o usuário atual é administrador, pensando numa evolução futura com RBAC."

---

## Clarifications

### Session 2026-10-24

- Q: Should users be able to unarchive a delivery and put it back in the active list? → A: Yes, but only administrators can unarchive.
- Q: How should the system decide who the current user is and whether that user is an administrator? → A: The current user is the authenticated login name (or a configured local user name when authentication is off); a configured list of user names marks who is an administrator.
- Q: When someone archives or deletes a delivery that still has agent runs pending or in progress, what should happen? → A: Block the action and tell the user to wait for or cancel the active runs first.
- Q: When an administrator deletes a delivery, should the data really be erased, or only hidden so it can be recovered? → A: Permanent removal of the delivery and everything under it; only a minimal deletion record (id, title, project, who, when) is kept.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Arquivar uma entrega com motivo (Priority: P1)

Como desenvolvedor ou tech lead, quero arquivar uma entrega que não está mais ativa (concluída, abandonada ou substituída), informando o motivo, para que ela saia da lista de entregas do projeto sem que eu perca o histórico do que foi feito.

**Why this priority**: É o núcleo da funcionalidade. Projetos acumulam entregas e a lista ativa fica poluída; arquivar resolve isso preservando o histórico, e é a operação segura (reversível em termos de dados) que todos os usuários podem fazer.

**Independent Test**: Em um projeto com duas entregas, arquivar uma delas informando um motivo e verificar que ela some da lista de entregas e aparece no arquivo do projeto com o motivo, data e autor do arquivamento.

**Acceptance Scenarios**:

1. **Given** uma entrega ativa sem execuções de agente em andamento, **When** o usuário escolhe "Arquivar", preenche o motivo e confirma, **Then** a entrega deixa de aparecer na lista de entregas do projeto e passa a aparecer no arquivo do projeto, com o motivo, a data/hora e quem arquivou.
2. **Given** o diálogo de arquivamento aberto, **When** o usuário tenta confirmar com o motivo vazio (ou só com espaços), **Then** a confirmação é bloqueada e o campo indica que o motivo é obrigatório.
3. **Given** uma entrega com uma execução de agente em andamento (em uma etapa ou em algum card), **When** o usuário tenta arquivá-la, **Then** o sistema impede o arquivamento e informa que é preciso aguardar o término ou cancelar as execuções ativas.
4. **Given** o diálogo de arquivamento aberto, **When** o usuário cancela, **Then** nada muda na entrega.

---

### User Story 2 - Consultar uma entrega arquivada como relatório de uma página (Priority: P1)

Como membro do time, quero abrir uma entrega arquivada e ver um relatório de uma única página com tudo o que importa sobre ela — dados gerais, motivo do arquivamento, cada etapa, resumo das execuções e o resultado da última execução — para entender o que foi feito sem navegar por várias telas.

**Why this priority**: Sem o relatório o arquivo é só uma lista de nomes; o valor do arquivamento é preservar o conhecimento de forma consultável. Também é a "visão somente leitura" da entrega arquivada.

**Independent Test**: Arquivar uma entrega que passou por várias etapas e teve execuções com sucesso e falha; abri-la pelo arquivo e verificar que o relatório mostra todas as seções esperadas, que só o resultado da última execução de cada etapa/agente é exibido por completo e que não há nenhum controle de edição.

**Acceptance Scenarios**:

1. **Given** uma entrega arquivada, **When** o usuário a seleciona no arquivo do projeto, **Then** é aberto um relatório de página única contendo: título, objetivo, projeto, fase em que estava ao ser arquivada, datas de criação e arquivamento, quem arquivou e o motivo.
2. **Given** o relatório aberto, **When** o usuário lê a seção de etapas, **Then** vê cada etapa da entrega (Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas, Execução) com seu status final e o conteúdo/artefatos aprovados; etapas nunca iniciadas aparecem como "não iniciada".
3. **Given** o relatório aberto, **When** o usuário lê o resumo de execuções, **Then** vê, por etapa e por coluna do Kanban, a quantidade de execuções, quantas tiveram sucesso, falharam ou foram canceladas, e a duração total.
4. **Given** uma etapa ou card com várias execuções do mesmo agente, **When** o relatório é exibido, **Then** apenas o resultado (saída, erros e avisos) da execução mais recente é mostrado; execuções anteriores aparecem apenas nos totais do resumo.
5. **Given** o relatório aberto, **When** o usuário lê a seção de tarefas, **Then** vê a lista de cards da entrega com a coluna final e o status de cada um.
6. **Given** o relatório aberto, **When** o usuário procura ações de edição, **Then** não há nenhum controle para editar, mover cards, aprovar etapas ou disparar agentes.

---

### User Story 3 - Excluir ou desarquivar uma entrega (somente administradores) (Priority: P2)

Como administrador da plataforma, quero apagar definitivamente uma entrega de um projeto (por exemplo, criada por engano ou de teste), para que ela e todos os seus dados deixem de existir, e quero poder desarquivar uma entrega arquivada por engano, devolvendo-a à lista ativa.

**Why this priority**: É necessário, mas é destrutivo e menos frequente que o arquivamento; o arquivamento já resolve a maior parte da necessidade de "tirar da frente".

**Independent Test**: Com um usuário administrador, excluir uma entrega e verificar que ela não aparece nem na lista nem no arquivo, e que seus cards e execuções também não existem mais. Com um usuário não administrador, verificar que a opção não aparece e que uma tentativa direta é recusada.

**Acceptance Scenarios**:

1. **Given** um usuário administrador e uma entrega (ativa ou arquivada) sem execuções em andamento, **When** ele escolhe "Excluir" e confirma digitando o título da entrega, **Then** a entrega, suas etapas, cards e histórico de execuções são removidos permanentemente e ela não aparece mais em lugar nenhum.
2. **Given** um usuário que não é administrador, **When** ele visualiza uma entrega ativa ou arquivada, **Then** a opção "Excluir" não é exibida.
3. **Given** um usuário que não é administrador, **When** ele tenta excluir uma entrega por qualquer outro meio (ex.: chamada direta ao serviço), **Then** a operação é recusada com indicação de falta de permissão e nada é removido.
4. **Given** o diálogo de exclusão aberto, **When** o texto digitado não corresponde ao título da entrega, **Then** a confirmação permanece bloqueada.
5. **Given** uma entrega com execução de agente em andamento, **When** o administrador tenta excluí-la, **Then** o sistema impede a exclusão e informa que é preciso aguardar ou cancelar as execuções ativas.
6. **Given** um usuário administrador e uma entrega arquivada, **When** ele escolhe "Desarquivar" e confirma, **Then** a entrega volta à lista de entregas ativas na mesma fase e com os mesmos dados que tinha ao ser arquivada, seus cards voltam ao Kanban nas mesmas colunas, ela volta a ser editável, e o arquivamento anterior (motivo, data, autor) permanece no histórico da entrega junto com quem desarquivou e quando.
7. **Given** um usuário que não é administrador, **When** ele visualiza uma entrega arquivada, **Then** a opção "Desarquivar" não é exibida, e tentativas por outros meios são recusadas.

---

### User Story 4 - Identificação mínima de administrador preparada para RBAC (Priority: P2)

Como operador da plataforma, quero designar quais usuários são administradores de forma simples, e como desenvolvedor da plataforma quero que essa verificação passe por um único ponto de decisão de permissões, para que a futura adoção de RBAC substitua apenas esse ponto, sem reescrever as telas e regras que dependem dele.

**Why this priority**: É pré-requisito da exclusão (US3), mas sozinha não entrega valor ao usuário final.

**Independent Test**: Configurar um usuário como administrador e outro não; autenticar com cada um e verificar que a interface e o serviço reconhecem corretamente quem pode excluir entregas.

**Acceptance Scenarios**:

1. **Given** o operador designou o usuário A como administrador, **When** A acessa a plataforma, **Then** a interface sabe que A é administrador e exibe as ações restritas a administradores.
2. **Given** nenhum usuário foi designado como administrador, **When** qualquer usuário acessa a plataforma, **Then** ninguém é tratado como administrador (padrão seguro) e a exclusão fica indisponível para todos.
3. **Given** a interface precisa decidir se mostra uma ação restrita, **When** ela consulta as permissões do usuário atual, **Then** recebe a resposta em termos de permissões nomeadas (ex.: "excluir entrega"), não apenas de um papel, de modo que novos papéis possam conceder ou negar a mesma permissão no futuro.

---

### Edge Cases

- **Execuções em andamento**: arquivar ou excluir uma entrega com qualquer execução de agente pendente ou em andamento (em etapa de refinamento ou em card) é bloqueado com mensagem clara; o usuário deve aguardar ou cancelar antes.
- **Arquivamento concorrente**: se duas pessoas tentam arquivar a mesma entrega ao mesmo tempo, apenas uma operação vale; a outra recebe a indicação de que a entrega já está arquivada.
- **Ação sobre entrega já arquivada**: tentativas de editar, aprovar etapa, mover card, disparar agente ou reexecutar algo em uma entrega arquivada são recusadas pelo sistema, mesmo que feitas fora da interface.
- **Runner enviando resultados tardios**: se um resultado de execução chegar depois do arquivamento (ex.: reconexão do runner), ele não altera a entrega arquivada.
- **Outros usuários com a entrega aberta**: quem estiver com a entrega ou o Kanban dela aberto é notificado em tempo real de que ela foi arquivada ou excluída e deixa de poder interagir com ela.
- **Entrega sem execuções**: o relatório exibe as seções normalmente, indicando "nenhuma execução" onde aplicável.
- **Agente removido do catálogo**: o relatório usa os dados do agente como eram na execução, mesmo que o agente tenha sido editado ou excluído depois.
- **Saídas muito longas**: resultados extensos da última execução aparecem resumidos no relatório, com opção de expandir, sem quebrar o formato de página única.
- **Motivo muito longo**: o motivo é limitado a 1.000 caracteres.
- **Projeto sem entregas ativas**: a lista de entregas mostra estado vazio com acesso ao arquivo.
- **Exclusão da entrega selecionada**: após excluir, o usuário é levado de volta à lista (ou ao arquivo) do projeto.

---

## Requirements *(mandatory)*

### Functional Requirements

**Arquivamento**

- **FR-001**: Usuários autenticados MUST poder arquivar qualquer entrega ativa de um projeto.
- **FR-002**: O arquivamento MUST exigir um motivo em texto livre, não vazio, com até 1.000 caracteres, informado no momento da confirmação.
- **FR-003**: O sistema MUST registrar, para cada arquivamento, o motivo, a data/hora, o usuário que arquivou e a fase em que a entrega estava.
- **FR-004**: Entregas arquivadas MUST deixar de aparecer na lista de entregas do projeto e MUST aparecer em uma área de arquivo do projeto, ordenada do arquivamento mais recente para o mais antigo, exibindo título, data de arquivamento, quem arquivou e motivo.
- **FR-005**: O sistema MUST impedir o arquivamento de entregas com execuções de agente pendentes ou em andamento, informando o motivo do bloqueio.
- **FR-006**: Entregas arquivadas MUST ser somente leitura: o sistema MUST recusar qualquer alteração de dados, transição de fase, aprovação de etapa, criação/edição/movimentação de cards e disparo de agentes relacionados a elas, independentemente do meio usado.
- **FR-007**: Cards de uma entrega arquivada MUST deixar de aparecer em quadros Kanban ativos.
- **FR-008**: Usuários conectados MUST ser notificados em tempo real quando uma entrega for arquivada ou excluída.

**Relatório da entrega arquivada**

- **FR-009**: Ao abrir uma entrega arquivada, o sistema MUST exibir um relatório de página única, sem controles de edição.
- **FR-010**: O relatório MUST conter um cabeçalho com título, objetivo, projeto, fase no momento do arquivamento, data de criação, data de arquivamento, quem arquivou e motivo.
- **FR-011**: O relatório MUST listar cada etapa da entrega com status final e conteúdo/artefatos registrados; etapas não iniciadas MUST aparecer identificadas como tal.
- **FR-012**: O relatório MUST apresentar um resumo das execuções agrupado por etapa e por coluna do Kanban: total de execuções, contagem por resultado (sucesso, falha, cancelada, ignorada) e duração total.
- **FR-013**: Para cada etapa e cada card, o relatório MUST exibir o resultado completo (saída, erro e avisos, inclusive negações de permissão) apenas da execução mais recente de cada agente; execuções anteriores MUST contar apenas nos totais do resumo.
- **FR-014**: O relatório MUST listar os cards da entrega com coluna final e status.
- **FR-015**: O relatório MUST identificar os agentes pelos dados registrados no momento da execução, não pelo estado atual do catálogo.
- **FR-016**: O relatório MUST poder ser impresso ou salvo como documento a partir do navegador mantendo legibilidade.

**Exclusão**

- **FR-017**: Somente usuários com a permissão "excluir entrega" MUST poder excluir entregas, ativas ou arquivadas.
- **FR-018**: A exclusão MUST exigir confirmação explícita em que o usuário digita o título da entrega.
- **FR-019**: A exclusão MUST remover permanentemente a entrega e todos os dados dependentes (etapas, cards, execuções, saídas e logs).
- **FR-020**: O sistema MUST impedir a exclusão de entregas com execuções de agente pendentes ou em andamento.
- **FR-021**: A opção de exclusão MUST ficar oculta para usuários sem a permissão, e o sistema MUST recusar tentativas de exclusão sem permissão mesmo fora da interface.
- **FR-022**: O sistema MUST manter um registro mínimo de cada exclusão (título e identificador da entrega, projeto, quem excluiu e quando) que sobreviva à remoção dos dados.

**Desarquivamento**

- **FR-022a**: Somente usuários com a permissão "desarquivar entrega" MUST poder desarquivar uma entrega; a opção MUST ficar oculta para os demais, e o sistema MUST recusar tentativas sem permissão mesmo fora da interface.
- **FR-022b**: Ao desarquivar, a entrega MUST voltar à lista ativa na fase e no estado em que estava ao ser arquivada, com seus cards de volta ao Kanban nas mesmas colunas, e MUST voltar a aceitar alterações.
- **FR-022c**: Cada arquivamento e desarquivamento MUST ficar registrado no histórico da entrega (ação, motivo quando houver, autor e data/hora); uma entrega pode ser arquivada e desarquivada mais de uma vez.

**Administração e permissões (base para RBAC)**

- **FR-023**: O usuário atual MUST ser identificado pelo nome de login do mecanismo de autenticação da implantação; quando a autenticação estiver desligada, MUST ser usado um nome de usuário local definido na configuração.
- **FR-023a**: O operador da plataforma MUST poder designar administradores por meio de uma lista de nomes de usuário na configuração da implantação, sem tela de gestão de usuários; um usuário é administrador se, e somente se, seu nome estiver nessa lista.
- **FR-024**: Na ausência de designação, nenhum usuário MUST ser considerado administrador.
- **FR-024a**: Os registros de arquivamento, desarquivamento e exclusão MUST guardar o nome do usuário atual como autor.
- **FR-025**: Todas as decisões de autorização desta funcionalidade MUST passar por um único ponto de verificação que responde se o usuário atual possui uma permissão nomeada (nesta funcionalidade: "excluir entrega" e "desarquivar entrega"); nesta versão, administradores possuem todas as permissões restritas e os demais usuários, nenhuma.
- **FR-026**: A interface MUST obter do sistema a identidade do usuário atual e a lista de permissões que ele possui, e MUST decidir a exibição de ações restritas com base nessa lista.

### Key Entities

- **Entrega (Delivery)**: unidade de trabalho de um projeto, com título, objetivo, fase, etapas e cards. Ganha um estado de arquivamento (ativa ou arquivada) e, quando arquivada, os dados do arquivamento.
- **Registro de Arquivamento**: evento de arquivamento ou desarquivamento de uma entrega, com ação, motivo (obrigatório no arquivamento), data/hora, usuário e fase da entrega no momento. Uma entrega pode ter vários; o mais recente de arquivamento é o exibido no arquivo e no relatório.
- **Etapa da Entrega**: fase da entrega com status, conteúdo e artefatos; exibida no relatório.
- **Execução de Agente**: resultado de um passo de pipeline em uma etapa ou card, com status, saída, erros, avisos, agente utilizado (como era na época) e horários; base do resumo e do "resultado da última execução".
- **Card de Tarefa**: tarefa da entrega com coluna e status; listado no relatório. Não confundir com o arquivamento de cards já existente ao chegar em Production, que continua independente.
- **Usuário Atual**: identidade que faz a requisição, representada pelo nome de login (ou pelo nome local configurado quando não há autenticação).
- **Permissão**: capacidade nomeada (ex.: "excluir entrega") concedida ao usuário atual; nesta versão derivada apenas do status de administrador, preparada para ser concedida por papéis no futuro.
- **Registro de Exclusão**: rastro mínimo de uma entrega excluída (identificador, título, projeto, autor, data/hora).

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário consegue arquivar uma entrega, incluindo o preenchimento do motivo, em menos de 30 segundos.
- **SC-002**: 100% das entregas arquivadas deixam de aparecer na lista de entregas ativas e aparecem no arquivo imediatamente após a confirmação, inclusive para outros usuários conectados (em até 2 segundos).
- **SC-003**: 100% das tentativas de alterar uma entrega arquivada, ou de excluir uma entrega sem ser administrador, são recusadas sem alterar dados.
- **SC-004**: O relatório de uma entrega arquivada abre em menos de 3 segundos para entregas com até 50 cards e 500 execuções.
- **SC-005**: Um membro do time consegue responder "o que esta entrega produziu e por que foi arquivada" usando apenas o relatório, sem abrir outras telas.
- **SC-006**: Após uma exclusão, nenhum dado da entrega (etapas, cards, execuções, logs) permanece consultável, exceto o registro mínimo de exclusão.
- **SC-007**: A introdução futura de RBAC exige alterar apenas a regra que concede permissões, sem mudar as telas e regras de arquivamento/exclusão que consultam essas permissões.

---

## Assumptions

- Onde a descrição diz "tarefa arquivada" e "exclusão de tarefas", entende-se **entrega** (Delivery), coerente com o restante do pedido ("arquivar uma entrega ou apagá-la do projeto"). O arquivamento automático de cards em Production, já existente, não é alterado.
- O motivo do arquivamento é obrigatório; o pedido exige exibir o campo, e um arquivo sem motivo perde valor como histórico.
- Qualquer usuário autenticado pode arquivar; a exclusão e o desarquivamento são restritos a administradores.
- A identidade do usuário atual vem do login já existente na implantação (hoje um único login compartilhado, o que faz a lista de administradores funcionar na prática como um liga/desliga); quando a implantação roda sem autenticação (ex.: ambiente local de desenvolvimento), usa-se o nome de usuário local configurado, que pode constar da lista de administradores. Cadastro de usuários e gestão de papéis ficam para a futura RBAC.
- "Resultado apenas da última execução" é interpretado por agente dentro de cada etapa e de cada card, já que uma etapa pode ter vários agentes encadeados e cada um contribui uma parte do resultado.
- Os logs de stream detalhados (stdout/stderr linha a linha) não fazem parte do relatório; ele mostra a saída final, erros e avisos registrados de cada execução.
- O arquivo é por projeto, não global.
- Mudanças de esquema de dados e do contrato de permissões serão registradas em ADR, conforme a constituição do projeto.
