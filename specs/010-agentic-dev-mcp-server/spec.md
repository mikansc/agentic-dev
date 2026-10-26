# Feature Specification: Servidor MCP do Agentic Dev

**Feature Branch**: `010-agentic-dev-mcp-server`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "MCP para o sistema Agentic Dev. Objetivo: Servidor MCP para gerenciar o Agentic Dev."

---

## Contexto atual

Hoje o Agentic Dev só é operado pela interface web: criar projetos, conduzir entregas pelas fases
(Discovery → … → Lista de Tarefas → Execução), aprovar fases, mover cards no Kanban, cadastrar agentes e
montar pipelines. Quem trabalha dentro de um assistente de IA (ex.: Claude Code) precisa sair dele, abrir o
navegador e repetir à mão o que o assistente poderia fazer: consultar o estado de uma entrega, preencher o
conteúdo de uma fase, criar cards a partir de uma lista de tarefas ou acompanhar as execuções de um card.

Esta feature cria um servidor MCP (Model Context Protocol) do Agentic Dev: um ponto de integração que
qualquer cliente compatível com MCP pode conectar para consultar e gerenciar o Agentic Dev em nome do
usuário, com as mesmas regras de negócio e permissões da interface web.

---

## Clarifications

### Session 2026-10-25

- Q: Onde o servidor MCP deve rodar e como ele se conecta ao Agentic Dev? → A: Processo local na máquina
  do desenvolvedor, iniciado pelo cliente MCP, que acessa o Agentic Dev na nuvem pela API com as credenciais
  do usuário (endpoint remoto fica para uma versão futura).
- Q: Qual credencial o servidor MCP local deve usar para se autenticar no Agentic Dev? → A: Token de acesso
  pessoal, gerado e revogado pelo usuário na interface web, válido só para a API/MCP.
- Q: O MCP deve permitir excluir entregas, ou apenas arquivá-las? → A: Apenas arquivar; excluir entrega
  fica fora do escopo do MCP.
- Q: Ao gerar um token de acesso pessoal, o usuário deve poder limitá-lo a somente leitura, ou todo token
  tem as mesmas permissões do usuário? → A: Dois escopos escolhidos na geração: "somente leitura" ou
  "leitura e escrita"; escrita com token somente leitura é recusada como "sem permissão".
- Q: Os tokens de acesso pessoal devem expirar automaticamente, ou valem até serem revogados? → A: Validade
  escolhida na geração (30 dias, 90 dias ou sem expiração), com 30 dias como padrão; token expirado é
  recusado como "não autenticado".
- Q: Como resolver a divergência sobre desarquivar entregas, já que o arquivamento é permanente desde a
  feature 007 (FR-016)? → A: O MCP não oferece desarquivar; arquivar é permanente e, por isso, passa a
  exigir confirmação explícita, como excluir agente.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Consultar o estado do Agentic Dev pelo assistente (Priority: P1)

O desenvolvedor conecta o servidor MCP ao seu assistente de IA e pergunta, em linguagem natural, coisas
como "quais entregas estão ativas no projeto X?", "em que fase está a entrega Y?" ou "como está o Kanban?".
O assistente obtém as respostas pelo MCP — projetos, entregas (ativas e arquivadas), fases e seu conteúdo,
quadro Kanban com seus cards, agentes, pipelines e o histórico/logs das execuções de um card — sem que o
desenvolvedor abra a interface web.

**Why this priority**: É a base de qualquer gestão: sem leitura confiável o assistente não consegue agir.
Sozinha, já elimina a troca de contexto para acompanhar o trabalho.

**Independent Test**: Conectar um cliente MCP, listar projetos e entregas, abrir o detalhe de uma entrega e
o Kanban de um projeto, e conferir que os dados batem com os exibidos na interface web.

**Acceptance Scenarios**:

1. **Given** um cliente MCP conectado e autenticado, **When** ele lista as operações disponíveis, **Then**
   recebe a lista de operações do Agentic Dev, cada uma com descrição e parâmetros explicados.
2. **Given** um projeto com duas entregas ativas e uma arquivada, **When** o assistente lista as entregas do
   projeto, **Then** recebe as duas ativas com nome e fase atual, e as arquivadas só quando pedir por elas.
3. **Given** um card com três execuções, **When** o assistente pede o histórico do card, **Then** recebe as
   três execuções com agente, status, resposta final e avisos, na ordem em que ocorreram.
4. **Given** um identificador de projeto inexistente, **When** o assistente consulta esse projeto, **Then**
   recebe um erro claro dizendo que o projeto não foi encontrado.
5. **Given** um cliente MCP autenticado com um token "somente leitura", **When** o assistente tenta aprovar
   uma fase, **Then** a operação é recusada com erro "sem permissão" e nada é alterado, enquanto as
   consultas continuam funcionando.

---

### User Story 2 - Conduzir uma entrega pelas fases (Priority: P1)

O desenvolvedor pede ao assistente para criar uma entrega, preencher o conteúdo da fase atual (ex.: o
documento de Discovery que o próprio assistente redigiu), aprovar a fase e avançar para a próxima, até a
Lista de Tarefas, onde o assistente cria os cards que irão para o Kanban.

**Why this priority**: É o fluxo central do Agentic Dev (Princípio III da constituição) e onde o assistente
mais economiza trabalho manual.

**Independent Test**: Pelo MCP, criar uma entrega, gravar o conteúdo de Discovery, aprovar, avançar e
confirmar na interface web que a entrega está na fase seguinte com o conteúdo gravado.

**Acceptance Scenarios**:

1. **Given** um projeto existente, **When** o assistente cria uma entrega com nome e objetivo, **Then** a
   entrega aparece na interface web na primeira fase configurada do projeto.
2. **Given** uma entrega na fase Discovery, **When** o assistente grava o conteúdo da fase, aprova e avança,
   **Then** a entrega passa para a fase seguinte e o conteúdo fica visível no relatório da entrega.
3. **Given** uma entrega cuja fase atual não foi aprovada, **When** o assistente tenta avançar, **Then** a
   operação é recusada com a mesma mensagem de regra de negócio que a interface web exibiria.
4. **Given** uma entrega na fase Lista de Tarefas, **When** o assistente cria cinco cards, **Then** os cinco
   aparecem no Kanban da entrega, no Backlog.

---

### User Story 3 - Operar o Kanban (Priority: P2)

O desenvolvedor pede ao assistente para mover um card de coluna (disparando os agentes da coluna, como na
interface web), reexecutar uma execução que falhou, cancelar uma execução em andamento ou arquivar um card.

**Why this priority**: Completa o ciclo da entrega dentro do assistente, mas depende de já existir uma
entrega com cards (Histórias 1 e 2).

**Independent Test**: Pelo MCP, mover um card de To Do para Doing com o runner conectado e verificar que os
agentes da coluna Doing são disparados e que a interface web reflete a mudança em tempo real.

**Acceptance Scenarios**:

1. **Given** um card em To Do e o runner do projeto conectado, **When** o assistente move o card para Doing,
   **Then** o card muda de coluna, os agentes do pipeline de Doing são disparados e quem estiver com o
   Kanban aberto na interface web vê a mudança sem recarregar.
2. **Given** um card cuja última execução falhou, **When** o assistente pede para reexecutar, **Then** uma
   nova execução é iniciada e aparece no histórico do card.
3. **Given** um card com execução em andamento, **When** o assistente cancela, **Then** a execução é
   interrompida e marcada como cancelada.
4. **Given** um projeto sem runner conectado, **When** o assistente move um card para uma coluna com
   agentes, **Then** recebe a mesma resposta que a interface web daria nessa situação, indicando que não há
   runner disponível.

---

### User Story 4 - Configurar projetos, agentes e pipelines (Priority: P3)

O desenvolvedor pede ao assistente para criar um projeto, ajustar nome e descrição, cadastrar ou editar
agentes do catálogo, montar o pipeline de uma fase ou coluna, alternar o avanço automático de uma coluna ou
editar a lista de fases da entrega.

**Why this priority**: São tarefas de configuração, menos frequentes que a condução das entregas; a
interface web já as cobre bem.

**Independent Test**: Pelo MCP, cadastrar um agente, colocá-lo no pipeline da coluna Review e confirmar na
aba Pipelines da interface web.

**Acceptance Scenarios**:

1. **Given** um projeto, **When** o assistente cadastra um agente com nome, descrição, modelo e prompt,
   **Then** o agente aparece no catálogo do projeto com os mesmos valores.
2. **Given** um projeto com entregas ativas, **When** o assistente tenta alterar a lista de fases, **Then**
   a operação é recusada, explicando que é preciso arquivar ou excluir as entregas ativas antes.
3. **Given** um usuário sem a permissão necessária para uma configuração, **When** o assistente tenta
   alterá-la em nome dele, **Then** a operação é recusada como seria na interface web.

---

### Edge Cases

- Credenciais ausentes, inválidas, revogadas ou expiradas: toda operação é recusada com erro de autenticação, sem
  revelar dados.
- Duas alterações concorrentes no mesmo recurso (ex.: lista de fases editada na web e pelo MCP ao mesmo
  tempo): vale a mesma detecção de conflito da interface web; a operação que perder recebe erro de conflito
  e nada é sobrescrito em silêncio.
- Parâmetros inválidos (nome vazio, nome de fase com mais de 60 caracteres, coluna inexistente): erro de
  validação indicando o campo e a regra violada.
- Entrega arquivada: operações de escrita sobre ela são recusadas, inclusive desarquivar, porque o
  arquivamento é permanente.
- Listas grandes (muitos cards, logs extensos): os resultados são paginados ou truncados com indicação clara
  de que há mais itens e de como obtê-los.
- Servidor do Agentic Dev indisponível: o cliente MCP recebe erro explicando que o Agentic Dev não respondeu,
  em vez de ficar aguardando indefinidamente.
- Operações destrutivas (excluir agente, arquivar entrega): exigem confirmação explícita no próprio pedido;
  sem ela, são recusadas com instrução de como confirmar.
- Pedido para excluir uma entrega: o MCP não oferece essa operação; o assistente pode apenas arquivá-la, e a
  exclusão continua disponível só na interface web.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O sistema MUST oferecer um servidor MCP que exponha as operações do Agentic Dev a qualquer
  cliente compatível com o Model Context Protocol.
- **FR-002**: Cada operação MUST ter nome, descrição em linguagem natural e descrição de cada parâmetro
  suficientes para que um assistente de IA escolha e use a operação sem documentação externa.
- **FR-003**: O servidor MUST oferecer operações de leitura para: projetos; entregas ativas e arquivadas;
  detalhe, fases e relatório de uma entrega; quadro Kanban e cards de uma entrega; histórico de execuções e
  logs de um card; catálogo de agentes; pipelines de fases e colunas; lista de fases do projeto; e
  configurações globais.
- **FR-004**: O servidor MUST oferecer operações de escrita para o ciclo da entrega: criar entrega, gravar o
  conteúdo de uma fase, aprovar fase, avançar fase, arquivar entrega (ação permanente: não existe
  desarquivar, conforme a feature 007, FR-016) e criar cards na fase de
  Lista de Tarefas.
- **FR-005**: O servidor MUST oferecer operações de escrita para o Kanban: mover card de coluna, reexecutar,
  cancelar execução e arquivar card.
- **FR-006**: O servidor MUST oferecer operações de configuração: criar e editar projeto, cadastrar, editar e
  excluir agentes, definir pipelines, alternar o avanço automático de colunas e editar a lista de fases.
- **FR-007**: Toda operação MUST aplicar exatamente as mesmas regras de negócio, validações e permissões da
  interface web (ex.: bloqueio de edição de fases com entregas ativas, fases fixas Lista de Tarefas e
  Execução, aprovação antes de avançar).
- **FR-008**: Mudanças feitas pelo MCP MUST produzir os mesmos efeitos que a mesma ação na interface web,
  incluindo disparo de agentes no runner e atualização em tempo real para quem estiver com a interface
  aberta.
- **FR-009**: O servidor MUST exigir autenticação por token de acesso pessoal e agir em nome do usuário dono
  do token; toda alteração MUST ser atribuída a esse usuário da mesma forma que as alterações feitas pela
  interface web.
- **FR-010**: Operações destrutivas (excluir agente, arquivar entrega) MUST exigir um parâmetro de
  confirmação explícita e MUST ser recusadas sem ele. O MCP MUST NOT oferecer operação de excluir entrega.
- **FR-011**: Erros MUST ser devolvidos em formato compreensível pelo assistente, distinguindo: não
  encontrado, validação (com campo e regra), conflito, sem permissão, não autenticado e Agentic Dev
  indisponível.
- **FR-012**: Resultados de listas e logs MUST ter limite de tamanho, com indicação de que há mais itens e
  meio de obter os seguintes.
- **FR-013**: O servidor MUST NOT expor segredos: tokens de runner e credenciais nunca aparecem nos
  resultados.
- **FR-014**: O servidor MUST oferecer uma forma documentada de instalação e conexão em clientes MCP comuns
  (incluindo Claude Code), descrita no README do projeto.
- **FR-015**: O servidor MUST rodar como processo local na máquina do desenvolvedor, iniciado pelo próprio
  cliente MCP, e MUST acessar o Agentic Dev na nuvem pela API existente, com as credenciais do usuário. Ele
  não abre portas nem recebe conexões de entrada (Princípio I da constituição).
- **FR-016**: A interface web MUST permitir que o usuário gere, liste e revogue seus tokens de acesso
  pessoal. O valor do token MUST ser exibido uma única vez, na geração; depois, só o nome, o escopo e as
  datas de criação, expiração e último uso ficam visíveis. Um token revogado MUST deixar de funcionar imediatamente.
- **FR-017**: Tokens de acesso pessoal MUST servir apenas para a API/MCP e MUST NOT substituir o login da
  interface web.
- **FR-018**: Ao gerar um token, o usuário MUST escolher o escopo "somente leitura" ou "leitura e escrita".
  Com um token somente leitura, toda operação que altera dados MUST ser recusada com erro "sem permissão",
  sem alterar nada. Um token nunca concede mais permissões do que o usuário dono tem na interface web.
- **FR-019**: Ao gerar um token, o usuário MUST escolher a validade entre 30 dias, 90 dias ou sem expiração,
  com 30 dias pré-selecionado. A lista de tokens MUST mostrar a data de expiração de cada um. Um token
  expirado MUST ser recusado com erro "não autenticado", como um token revogado.

### Key Entities *(include if feature involves data)*

- **Operação MCP**: uma ação que o assistente pode executar (ex.: "listar entregas", "aprovar fase"); tem
  nome, descrição, parâmetros e indica se é somente leitura ou se altera dados.
- **Sessão MCP**: a conexão de um cliente MCP ao servidor, vinculada a um usuário autenticado; todas as
  operações da sessão são executadas em nome desse usuário.
- **Token de acesso pessoal**: credencial de um usuário para a API/MCP; tem nome, dono, escopo ("somente
  leitura" ou "leitura e escrita"), data de criação, data de expiração (opcional), data de último uso e
  estado (ativo, expirado ou revogado). O valor só é conhecido pelo usuário no momento da geração.
- **Entidades existentes do Agentic Dev** (sem mudança de significado): Projeto, Entrega, Fase, Card,
  Execução (run), Agente, Pipeline, Configurações globais.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um desenvolvedor consegue conectar o servidor MCP ao seu assistente seguindo o README em menos
  de 5 minutos.
- **SC-002**: 100% das ações listadas em FR-003 a FR-006 podem ser executadas pelo MCP, com resultado idêntico
  ao da mesma ação na interface web.
- **SC-003**: Uma entrega pode ser conduzida da criação até os cards no Kanban inteiramente pelo assistente,
  sem abrir a interface web.
- **SC-004**: Alterações feitas pelo MCP aparecem para quem está com a interface web aberta em até 2
  segundos, sem recarregar a página.
- **SC-005**: Consultas de leitura respondem em até 2 segundos em 95% dos casos, para projetos com até 50
  entregas e 500 cards.
- **SC-006**: Nenhuma operação executada sem credenciais válidas retorna dados ou altera o estado do sistema.
- **SC-007**: Em testes com um assistente de IA, pelo menos 90% dos pedidos comuns ("aprove a fase atual da
  entrega X", "mova o card Y para Review") são atendidos com a operação correta na primeira tentativa.

## Assumptions

- O escopo é "gerenciar" no sentido amplo: leitura e escrita de tudo que a interface web permite hoje, exceto
  ações explicitamente fora do escopo abaixo.
- Fora do escopo da primeira versão: gerar ou rotacionar o token do runner, conectar/desconectar o runner,
  excluir projetos, excluir entregas e alterar a lista de administradores. Um endpoint MCP remoto, hospedado na nuvem, também
  fica fora da primeira versão.
- O servidor MCP não duplica regras de negócio: ele usa as regras já existentes do Agentic Dev, que continua
  sendo a única fonte de verdade.
- A autenticação reutiliza os usuários já existentes no Agentic Dev: o token de acesso pessoal pertence a um
  usuário existente, que o gera depois de entrar na interface web pelo login atual (HTTP basic auth). Esta
  feature não cria nenhum novo cadastro de usuários.
- O MCP não executa código nem operações git: execuções de agentes continuam acontecendo apenas no Local
  Runner, conforme o Princípio I da constituição.
- O streaming de logs em tempo real continua na interface web; pelo MCP, o assistente consulta os logs sob
  demanda.
- Mensagens e descrições das operações são em português, como o restante da aplicação.
