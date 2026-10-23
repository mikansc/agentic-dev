# Feature Specification: Core Agentic Development Platform

**Feature Branch**: `001-core-platform`  
**Created**: 2026-10-23  
**Status**: Ready for Planning  
**Input**: Gerenciador de processos de desenvolvimento agêntico de sistemas com projetos vinculados ao GitHub, entregas multifásicas, pipelines configuráveis de agentes/skills por etapa, Kanban reativo com colunas-gatilho e execução segura via Local Runner com conexão reversa WebSocket.

---

## User Scenarios & Testing

### User Story 1 - Cadastro de Projetos e Configuração de Pipelines de Agentes (Priority: P1)

Como engenheiro de software ou tech lead, quero cadastrar um projeto vinculado a um repositório GitHub e configurar quais agentes e skills atuam em cada etapa do processo e em cada coluna do Kanban, definindo sua ordem de execução e se o avanço é automático.

**Why this priority**: É a espinha dorsal de todo o sistema. Sem projeto e configuração de pipeline, nenhuma entrega ou automação pode ser executada.

**Independent Test**: Criar um projeto via interface web ou API, informar a URL do repositório GitHub e definir a ordem dos agentes para as fases e colunas.

**Acceptance Scenarios**:
1. **Given** um usuário autenticado na plataforma, **When** ele cria um novo projeto com nome e URL de repositório GitHub válidos, **Then** o projeto é salvo com sucesso e um token exclusivo de Runner é gerado.
2. **Given** um projeto cadastrado, **When** o usuário acessa as configurações de pipeline e reordena os agentes de uma etapa/coluna e ativa `auto_advance`, **Then** a nova ordem e a flag são persistidas no banco.

---

### User Story 2 - Criação e Refinamento de Entregas (Priority: P1)

Como desenvolvedor, quero criar uma nova Entrega (Delivery) dentro de um projeto e conduzi-la pelas fases conceituais (Discovery, Estudos Técnicos, Decisões Técnicas e Lista de Tarefas), permitindo que agentes gerem os artefatos e decomponham a entrega em cards de tarefas.

**Why this priority**: Garante que o desenvolvimento seja precedido de especificação rigorosa (Spec-Driven), gerando os cards atômicos que alimentarão o Kanban.

**Independent Test**: Iniciar uma Entrega, executar o pipeline de planejamento e verificar que um conjunto de tarefas foi criado na coluna `Backlog`.

**Acceptance Scenarios**:
1. **Given** um projeto ativo, **When** o usuário cria uma entrega com título e descrição de objetivo, **Then** a entrega entra na fase de `Discovery`.
2. **Given** a entrega na fase de `Decisões Técnicas`, **When** os agentes propõem um registro de decisão (ADR), **Then** o usuário pode aprovar ou editar o texto antes de passar para a fase de `Lista de Tarefas`.
3. **Given** a aprovação da `Lista de Tarefas`, **When** o usuário conclui o refinamento, **Then** cards de tarefas correspondentes são criados na coluna `Backlog` do Kanban e a entrega entra em fase de `Execução`.

---

### User Story 3 - Conexão Reversa do Local Runner & Execução de Tarefas (Priority: P1)

Como desenvolvedor, quero rodar um daemon local (`agentic-runner start --token <TOKEN>`) que se conecta ao backend na nuvem via WebSocket e executa tarefas com agentes locais acessando meus arquivos, ferramentas git, linters e testes, transmitindo logs ao vivo.

**Why this priority**: Viabiliza o princípio central de segurança: o código e as ferramentas rodam localmente sem expor a máquina do usuário à internet.

**Independent Test**: Iniciar o runner localmente, verificar o status "Online" no frontend, mover um card para `Doing` e observar os logs do agente sendo transmitidos em tempo real para a tela.

**Acceptance Scenarios**:
1. **Given** o CLI do runner iniciado localmente com o token do projeto, **When** ele conecta no endpoint WSS do backend, **Then** o backend registra o runner como ativo e notifica o frontend em tempo real.
2. **Given** um card movido para a coluna `Doing`, **When** a coluna possui um agente desenvolvedor configurado, **Then** o backend envia uma mensagem de dispatch para o Runner local, que inicia o trabalho, faz checkout da branch e transmite logs via WebSocket.
3. **Given** a conclusão com sucesso do agente em `Doing`, **When** `auto_advance` estiver ativado para a coluna, **Then** o card é movido automaticamente para a coluna `Review`; caso contrário, o card permanece em `Doing` com status de pronto para revisão.

---

### User Story 4 - Kanban Reativo e Ciclo de Vida até Produção (Priority: P2)

Como desenvolvedor, quero visualizar todas as tarefas da entrega em um quadro Kanban interativo (colunas: Backlog, To Do, Doing, Review, Staging, Production) com atualização em tempo real, onde cada coluna aciona seus respectivos agentes e tarefas concluídas em Production são arquivadas.

**Why this priority**: Proporciona a interface visual de controle da engenharia, feedback imediato das transições e histórico das entregas.

**Independent Test**: Arrastar cards entre as colunas no frontend React, verificar o disparo dos agentes e constatar o arquivamento automático ao atingir `Production`.

**Acceptance Scenarios**:
1. **Given** um quadro Kanban carregado na interface React, **When** um card é arrastado para `Review`, **Then** o evento dispara a criação ou verificação de Pull Request no GitHub e aciona o agente de Code Review.
2. **Given** um card promovido para `Production`, **When** a etapa de deploy em produção é confirmada, **Then** o card é marcado como `is_archived = true`, desaparecendo das colunas ativas mas continuando listado no histórico detalhado da Entrega.

---

## Edge Cases

- **Queda de conexão do Runner Local:** Se o runner perder a conexão durante a execução de uma tarefa, o backend detecta timeout de heartbeat (30s) e marca a tarefa com status `runner_disconnected`, permitindo retentativa quando o runner reconectar.
- **Conflito de movimentação manual vs automática:** Se um usuário arrastar manualmente um card enquanto um agente estiver em execução, o sistema solicita confirmação para interromper o job atual antes de disparar o agente da nova coluna.
- **Falha no teste/execução do agente:** Se o agente em `Doing` falhar (ex: testes locais não passam após iterações máximas), o card NÃO avança, sendo marcado como `failed` com o log de erro visível no card.
- **Múltiplos agentes na mesma coluna:** Quando uma coluna possui múltiplos agentes ordenados (ex: Agente A -> Agente B), o Agente B só inicia se o Agente A finalizar com sucesso.

---

## Functional Requirements

- **FR-001**: O sistema DEVE permitir criar, editar e listar Projetos com vínculo a URLs de repositórios GitHub.
- **FR-002**: O sistema DEVE gerar um token de autenticação seguro por projeto para conexão do Local Runner.
- **FR-003**: O sistema DEVE permitir a configuração personalizada de pipelines de agentes e skills para cada uma das 5 fases de uma Entrega e cada uma das 6 colunas do Kanban.
- **FR-004**: O sistema DEVE permitir ordenar a sequência de execução de múltiplos agentes em uma mesma fase ou coluna.
- **FR-005**: O sistema DEVE fornecer uma flag `auto_advance` (booleana) configurável por coluna e projeto.
- **FR-006**: O sistema DEVE gerenciar o ciclo de Entregas (Deliveries) passando pelas fases: Discovery, Estudos Técnicos, Decisões Técnicas, Lista de Tarefas e Execução.
- **FR-007**: O sistema DEVE gerar automaticamente cards de tarefas (`TASK_CARD`) na coluna `Backlog` ao final da fase de Lista de Tarefas.
- **FR-008**: O quadro Kanban DEVE possuir as colunas fixas: `Backlog`, `To Do`, `Doing`, `Review`, `Staging` e `Production`.
- **FR-009**: O sistema DEVE disparar o Local Runner quando um card ingressa em uma coluna que possua agentes configurados.
- **FR-010**: O Local Runner DEVE comunicar-se com o Cloud Control Plane exclusivamente via conexão reversa WebSocket (WSS).
- **FR-011**: O Local Runner DEVE fazer streaming em tempo real de logs de execução e eventos de status para o Backend, que os repassa aos navegadores conectados.
- **FR-012**: O sistema DEVE arquivar cards após o deploy na coluna `Production`, ocultando-os do Kanban ativo.
- **FR-013**: O sistema DEVE permitir a consulta a qualquer momento das Entregas e de todos os seus cards (ativos e arquivados).
- **FR-014**: O frontend DEVE ser implementado estritamente em React com TypeScript e **Styled Components**, sendo vedado o uso de Tailwind CSS.
- **FR-015**: O backend DEVE ser implementado em Python com FastAPI, SQLAlchemy 2.0 assíncrono e PostgreSQL.
