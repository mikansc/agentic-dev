# Feature Specification: Refatoração da tela de fases da entrega

**Feature Branch**: `feature/5f5dd136-refatora-o-da-tela-de-fases-da-entrega`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "Refatoração da tela de fases da entrega — na tela Pipelines, a aba \"Fases da entrega\" passa a mostrar as fases como cards reordenáveis numa linha horizontal, com edição por modal, descrição opcional por fase e salvamento automático, substituindo a lista vertical com \"Descartar\"/\"Salvar fases\" e o \"Salvar pipeline\" separado. (PRD completo no card da entrega.)"

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Gerenciar fases como cards com salvamento automático (Priority: P1)

Como tech lead de um projeto, quero ver as fases da entrega como cards numa única linha horizontal e adicionar, renomear, descrever, reordenar e remover fases diretamente nesses cards, com cada ação salva automaticamente, para não ter que lidar com dois botões de salvar e duas representações da mesma fase.

**Why this priority**: É o núcleo do pedido: unifica a representação da fase e elimina o modelo de salvamento manual da aba.

**Independent Test**: Num projeto sem entregas ativas, abrir a aba "Fases da entrega", adicionar uma fase com descrição, renomeá-la pelo lápis, arrastá-la para a primeira posição e remover outra fase; recarregar a página e verificar que tudo persistiu sem que nenhum botão de salvar tenha sido usado.

**Acceptance Scenarios**:

1. **Given** a aba "Fases da entrega", **When** o usuário a abre, **Then** vê o título "Fases da entrega", o texto "Adicione, renomeie ou remova fases de refinamento. Lista de Tarefas e Execução são fixas no fim: podem ser renomeadas, mas não removidas.", o botão "Adicionar fase" e nenhum botão "Descartar", "Salvar fases" ou "Salvar pipeline".
2. **Given** a aba aberta, **When** há mais cards do que cabem na largura, **Then** os cards permanecem numa única linha com rolagem horizontal, sem quebra de linha.
3. **Given** um card de fase, **When** o usuário o visualiza, **Then** vê o título, a descrição (quando houver) e, à direita do título, um botão de lápis.
4. **Given** o usuário clica em "Adicionar fase", **When** preenche título (e opcionalmente descrição) e confirma, **Then** a fase é salva e aparece como a última fase livre, imediatamente antes de "Lista de Tarefas", com um pipeline de agentes vazio.
5. **Given** o usuário clica no lápis de qualquer fase, **When** altera título e/ou descrição e confirma, **Then** a mudança é salva e refletida no card.
6. **Given** uma fase livre, **When** o usuário a arrasta pela alça (ou a move pelo teclado) para outra posição entre as fases livres, **Then** a nova ordem é salva e a grade de agentes passa a seguir a nova ordem.
7. **Given** uma fase livre, **When** o usuário escolhe "Remover" no menu ⋯, **Then** abre o diálogo de confirmação informando quantos agentes configurados serão perdidos (os agentes continuam no catálogo); ao confirmar, a fase é removida e salva.
8. **Given** as fases "Lista de Tarefas" e "Execução", **When** o usuário as visualiza, **Then** cada uma mostra um ícone de cadeado e o lápis, sem alça de arrastar e sem menu ⋯, e ambas estão sempre no fim da linha, nessa ordem.
9. **Given** o usuário arrasta uma fase livre, **When** tenta soltá-la depois de "Lista de Tarefas" ou de "Execução", **Then** a fase não é posicionada ali e fica, no máximo, como a última fase livre.
10. **Given** o projeto já tem 12 fases, **When** o usuário vê o cabeçalho, **Then** "Adicionar fase" está desabilitado com indicação do limite.

---

### User Story 2 - Configurar agentes da fase com salvamento automático (Priority: P1)

Como tech lead, quero configurar os agentes de cada fase na grade logo abaixo dos cards, com cada alteração salva automaticamente, para montar o pipeline sem precisar de um "Salvar pipeline" separado.

**Why this priority**: Sem isso, a aba continuaria com dois modelos de salvamento, que é o problema que motiva a mudança.

**Independent Test**: Adicionar um passo numa fase, empilhar um segundo agente, reordenar os passos, marcar o encadeamento com o anterior e remover um passo; recarregar a página e verificar que a configuração persistiu.

**Acceptance Scenarios**:

1. **Given** a grade de agentes, **When** o usuário a visualiza, **Then** há um bloco por fase, na mesma ordem dos cards, com quebra de linha e preenchimento automático da largura.
2. **Given** uma fase da grade, **When** o usuário usa "+ Passo", empilha agentes, reordena passos ou altera o encadeamento com o anterior, **Then** cada alteração é salva automaticamente.
3. **Given** um passo configurado, **When** o usuário o remove, **Then** o passo é removido e salvo imediatamente, sem diálogo de confirmação.
4. **Given** a fase "Lista de Tarefas", **When** o usuário a visualiza na grade, **Then** ela continua aceitando agentes como as demais.
5. **Given** a fase "Execução", **When** o usuário a visualiza na grade, **Then** no lugar dos agentes há um box com a mensagem de que a fase é bloqueada (os agentes da execução são configurados nas colunas do Kanban).
6. **Given** as abas "Colunas do Kanban" e "Discover", **When** o usuário as abre, **Then** o botão "Salvar pipeline" continua presente e funciona como hoje (sem salvamento automático); ele não aparece na aba "Fases da entrega".

---

### User Story 3 - Feedback de salvamento, erro e conflito (Priority: P1)

Como usuário, quero saber se cada alteração foi salva, e, em caso de erro ou conflito, ver a tela voltar a um estado consistente com uma explicação, para confiar no salvamento automático.

**Why this priority**: Salvamento automático sem feedback e sem recuperação de erro faria o usuário perder alterações sem perceber.

**Independent Test**: Executar uma ação com o serviço indisponível e verificar que a mudança é desfeita com mensagem; alterar as fases em outra aba do navegador e, na primeira, executar uma ação, verificando que a configuração é recarregada com aviso.

**Acceptance Scenarios**:

1. **Given** uma ação na aba, **When** o usuário a executa, **Then** a tela reflete a mudança imediatamente e um indicador mostra "Salvando…" e, ao concluir, "Salvo".
2. **Given** uma ação cujo salvamento falha, **When** o erro retorna, **Then** a mudança é desfeita na tela e uma mensagem explica o problema.
3. **Given** a configuração foi alterada por outra pessoa ou sessão, **When** o usuário salva uma ação baseada na versão antiga, **Then** a configuração atual é recarregada e o usuário é avisado de que as fases foram alteradas em outro lugar.
4. **Given** várias ações rápidas em sequência, **When** os salvamentos são processados, **Then** o estado final salvo corresponde à última ação do usuário, sem perder ações intermediárias.

---

### User Story 4 - Editar fases com entregas ativas (Priority: P2)

Como tech lead, quero poder corrigir o título e a descrição das fases mesmo com entregas ativas, mantendo bloqueadas apenas as mudanças estruturais (adicionar, mover, remover), para ajustar textos sem precisar arquivar entregas.

**Why this priority**: Remove uma fricção comum, mas depende das histórias anteriores e de uma mudança na regra do sistema.

**Independent Test**: Num projeto com uma entrega ativa, verificar que adicionar, mover e remover estão desabilitados com o aviso atual, e que renomear e editar a descrição pelo lápis funciona e persiste.

**Acceptance Scenarios**:

1. **Given** um projeto com entregas ativas, **When** o usuário abre a aba, **Then** "Adicionar fase", as alças de arrastar e os menus ⋯ ficam desabilitados e o aviso atual explica quantas entregas ativas precisam ser arquivadas ou excluídas.
2. **Given** um projeto com entregas ativas, **When** o usuário edita título e/ou descrição de qualquer fase pelo lápis, **Then** a alteração é aceita e salva.
3. **Given** um projeto com entregas ativas, **When** alguém tenta adicionar, remover ou reordenar fases por qualquer meio (tela, API ou MCP), **Then** a operação é recusada e nada muda.
4. **Given** uma fase renomeada com entregas ativas, **When** o usuário vê as entregas em andamento, **Then** elas exibem o novo nome da fase e continuam na mesma fase em que estavam.

---

### User Story 5 - Descrição da fase via API e MCP (Priority: P3)

Como integrador usando a API ou o servidor MCP, quero ler e gravar a descrição das fases, para manter a configuração completa por automação.

**Why this priority**: Mantém a paridade entre tela e integrações, mas não bloqueia o uso pela tela.

**Independent Test**: Chamar a leitura das fases e verificar o campo de descrição; gravar fases com descrição (e sem) pela API e pelo MCP e verificar o resultado.

**Acceptance Scenarios**:

1. **Given** um projeto, **When** a leitura de fases é chamada (API ou MCP), **Then** cada fase traz sua descrição (ou vazio quando não houver).
2. **Given** uma gravação de fases com descrição acima de 80 caracteres, **When** é enviada, **Then** é recusada com erro de validação.
3. **Given** uma gravação de fases sem informar descrição, **When** é enviada, **Then** é aceita e a fase fica sem descrição.
4. **Given** um projeto novo ou existente com as fases padrão, **When** as fases são consultadas, **Then** as fases padrão trazem descrições iniciais.

---

### Edge Cases

- Título vazio, só com espaços, acima de 60 caracteres ou igual ao de outra fase (sem diferenciar maiúsculas/minúsculas, desconsiderando espaços nas pontas): o modal bloqueia a confirmação e indica o erro no campo.
- Descrição acima de 80 caracteres: o contador sinaliza e a confirmação é bloqueada; descrição só com espaços é tratada como vazia.
- Fechar ou cancelar o modal não salva nada.
- Arrastar e soltar na mesma posição não dispara salvamento.
- Uma entrega é criada por outra pessoa enquanto o usuário arrasta uma fase: o salvamento é recusado, a ordem anterior é restaurada e o aviso de entregas ativas passa a aparecer.
- Remover uma fase que tem agentes configurados: a confirmação informa a quantidade; os agentes permanecem no catálogo.
- Passo que aponta para um agente que não existe mais: a tela continua sinalizando o problema; ações em outros passos continuam sendo salvas.
- Erro em uma ação no meio de uma sequência de ações rápidas: apenas a ação que falhou é desfeita e o estado da tela volta a refletir o que está salvo.
- Usuário sem permissão de edição: os controles de edição não são oferecidos (mesmo comportamento atual).

## Requirements *(mandatory)*

### Functional Requirements

**Cabeçalho**

- **FR-001**: A aba "Fases da entrega" MUST manter o título e o texto explicativo atuais (ver US1, cenário 1).
- **FR-002**: A aba MUST NOT exibir os botões "Descartar", "Salvar fases" nem "Salvar pipeline".
- **FR-003**: O cabeçalho MUST oferecer o botão "Adicionar fase", desabilitado quando o projeto atingir 12 fases ou tiver entregas ativas.
- **FR-004**: O botão "Salvar pipeline" MUST continuar existindo, com o comportamento atual, apenas nas abas "Colunas do Kanban" e "Discover".

**Linha de cards**

- **FR-005**: As fases MUST ser exibidas como cards numa única linha com rolagem horizontal, sem quebra de linha, na ordem do ciclo da entrega.
- **FR-006**: Cada card MUST exibir o título, a descrição (quando houver) e, à direita do título, um botão de lápis que abre um modal para editar título e descrição.
- **FR-007**: Cards de fases livres MUST oferecer uma alça para reordenar arrastando e MUST permitir a reordenação pelo teclado.
- **FR-008**: Cards de fases livres MUST oferecer um menu ⋯ com a opção "Remover", que abre o diálogo de confirmação atual (quantidade de agentes perdidos; agentes permanecem no catálogo).
- **FR-009**: Os cards de "Lista de Tarefas" e "Execução" MUST exibir um ícone de cadeado e o lápis, MUST NOT ter alça nem menu ⋯ e MUST ficar sempre no fim da linha, nessa ordem.
- **FR-010**: O sistema MUST impedir que qualquer fase seja posicionada depois de "Lista de Tarefas" ou "Execução".
- **FR-011**: "Adicionar fase" MUST abrir um modal com título e descrição; ao confirmar, a fase MUST ser salva como a última fase livre, imediatamente antes de "Lista de Tarefas".
- **FR-012**: O título da fase MUST ser obrigatório, ter no máximo 60 caracteres e ser único no projeto sem diferenciar maiúsculas/minúsculas.
- **FR-013**: A descrição da fase MUST ser opcional, com no máximo 80 caracteres, e o modal MUST exibir um contador de caracteres.

**Grade de agentes**

- **FR-014**: A grade de agentes MUST manter o layout atual (quebra de linha, preenchimento automático) e seguir a mesma ordem dos cards; reordenar cards MUST reordenar a grade.
- **FR-015**: A grade MUST manter os comportamentos atuais: empilhar agentes, "+ Passo", reordenar passos e encadear com o anterior.
- **FR-016**: Remover um passo MUST acontecer sem diálogo de confirmação.
- **FR-017**: A fase "Lista de Tarefas" MUST continuar aceitando agentes.
- **FR-018**: A fase "Execução" MUST exibir, no lugar dos agentes, um box com a mensagem de fase bloqueada.

**Salvamento automático (somente aba "Fases da entrega")**

- **FR-019**: Toda ação na aba — adicionar, mover, editar e remover fase; adicionar, remover, reordenar e alterar passos — MUST ser salva automaticamente, sem ação adicional do usuário.
- **FR-020**: A tela MUST refletir a mudança imediatamente (atualização otimista) e exibir um indicador "Salvando…" durante o salvamento e "Salvo" ao concluir.
- **FR-021**: Em caso de erro no salvamento, a tela MUST desfazer a mudança e exibir uma mensagem explicando o erro.
- **FR-022**: Em caso de conflito por configuração alterada em outro lugar, a tela MUST recarregar a configuração atual e avisar o usuário.
- **FR-023**: Ações sucessivas MUST ser salvas na ordem em que foram feitas, de forma que o estado final salvo corresponda à última ação.

**Entregas ativas**

- **FR-024**: Com entregas ativas no projeto, adicionar, mover e remover fases MUST ficar desabilitados na tela e ser recusados pelo sistema em qualquer meio, com o aviso atual.
- **FR-025**: Com entregas ativas, editar título e descrição de qualquer fase (inclusive "Lista de Tarefas" e "Execução") MUST continuar permitido, sem alterar a fase em que cada entrega ativa está.

**Dados, API e MCP**

- **FR-026**: Cada fase MUST ter um campo de descrição opcional (pode ser vazio), com no máximo 80 caracteres; fases já existentes ficam sem descrição, exceto as fases padrão.
- **FR-027**: As fases padrão MUST receber descrições iniciais, tanto em projetos novos quanto em projetos existentes cujas fases padrão ainda não tenham descrição.
- **FR-028**: A descrição MUST estar disponível na leitura e na gravação de fases pela API e pelo MCP, com a mesma validação da tela.
- **FR-029**: A descrição MUST NOT ser exibida fora da aba "Fases da entrega" da tela Pipelines (ex.: indicador de fases da entrega, relatórios).

### Key Entities

- **Fase da entrega**: etapa do ciclo de uma entrega num projeto. Atributos: identificador estável, título (≤ 60, único no projeto), descrição (opcional, ≤ 80), posição na sequência, indicação de fase fixa (Lista de Tarefas, Execução). Possui um pipeline de agentes.
- **Pipeline da fase**: sequência ordenada de passos com agentes do catálogo, com opção de encadeamento com o passo anterior. Removido junto com a fase.
- **Configuração de fases do projeto**: conjunto ordenado de fases com uma versão usada para detectar alterações concorrentes.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: O usuário consegue adicionar uma fase com descrição, posicioná-la e configurar um agente nela em menos de 1 minuto, sem usar nenhum botão de salvar.
- **SC-002**: 100% das ações na aba "Fases da entrega" persistem após recarregar a página sem ação explícita de salvar.
- **SC-003**: O indicador de salvamento mostra o resultado ("Salvo" ou mensagem de erro) em até 2 segundos em condições normais de rede.
- **SC-004**: Em 100% das falhas de salvamento e conflitos, a tela termina mostrando exatamente a configuração salva, com mensagem ao usuário.
- **SC-005**: Todas as ações de reordenação podem ser concluídas apenas com o teclado.
- **SC-006**: Com entregas ativas, 100% das tentativas de adicionar, mover ou remover fases são recusadas, e 100% das edições de título/descrição válidas são aceitas.

## Assumptions

- As fases padrão e suas descrições iniciais (sugestão, ajustável no plano): Discovery — "Requisitos, escopo e critérios de aceite"; Estudos Técnicos — "Inspeção do código e provas de viabilidade"; Decisões Técnicas — "Decisões de arquitetura registradas em ADRs"; Lista de Tarefas — "Quebra em tarefas que viram cards no Kanban"; Execução — "Implementação das tarefas no Kanban".
- O seed de descrições em projetos existentes só preenche fases padrão (identificadas pela chave) que estejam sem descrição; nomes e descrições já customizados não são sobrescritos.
- O limite de 12 fases, as regras de título e o diálogo de remoção existentes são mantidos.
- A mensagem do box da fase Execução reaproveita o texto de fase bloqueada já usado na aplicação (os agentes da execução são definidos nas colunas do Kanban).
- Permitir renomear fases com entregas ativas altera a regra registrada no Princípio III da constituição ("a configuração de fases não muda com entregas ativas"); a constituição deve ser emendada para restringir o bloqueio a mudanças estruturais (adicionar, remover, reordenar). Relatórios de entregas arquivadas continuam usando o registro de auditoria, então não são afetados por renomeações posteriores.
- Salvamento automático e remoção de "Salvar pipeline" valem apenas para a aba "Fases da entrega"; "Colunas do Kanban" e "Discover" ficam como estão.
- Permissões de edição seguem as regras atuais do projeto.
