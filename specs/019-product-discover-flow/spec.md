# Feature Specification: Fluxo de Discover de produto

**Feature Branch**: `019-product-discover-flow`

**Created**: 2026-10-28

**Status**: Draft

**Input**: User description: "Fluxo de discover de produto: uma ideia descrita num campo de texto inicia uma sessão de refinamento (grilling) num chat com um agente executado no runner local; o agente responde em texto ou em perguntas estruturadas (estilo AskUserQuestion); ao final, o usuário fecha a ideia, que vira um PRD e uma Entrega no app."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Descrever uma ideia e refiná-la conversando com o agente (Priority: P1)

Na aba **Discover** de um projeto, o usuário descreve uma ideia num campo de texto e envia. O sistema cria a ideia e abre a tela de chat dela. O agente de discover, executado no runner local do projeto com leitura do código do repositório, responde à ideia. A resposta vem em texto ou como um conjunto de perguntas estruturadas. O usuário responde e a conversa segue, turno a turno, até a ideia estar refinada. Enquanto o agente processa, o chat exibe uma mensagem de espera.

**Why this priority**: É o núcleo da funcionalidade. Sem a conversa não há refinamento, e as demais histórias dependem dela.

**Independent Test**: Num projeto com runner conectado, descrever uma ideia, enviar, ver o indicador de espera, receber a primeira resposta do agente e responder a ela, com uma nova resposta chegando em seguida.

**Acceptance Scenarios**:

1. **Given** um projeto com runner conectado, **When** o usuário escreve uma ideia no campo "Descreva sua ideia" e envia, **Then** uma ideia é criada com status "Em refinamento", título provisório igual à primeira linha do texto, e o usuário é levado à tela de chat da ideia com o texto enviado como primeira mensagem.
2. **Given** o usuário acabou de enviar uma mensagem, **When** o agente ainda não respondeu, **Then** o chat mostra um balão do agente com "Pensando…" animado, o campo de envio fica desabilitado e um botão "Interromper" fica visível.
3. **Given** o agente respondeu com texto, **When** a resposta chega, **Then** o indicador de espera some, a resposta aparece formatada como Markdown e o campo de envio volta a ficar habilitado.
4. **Given** uma conversa com várias trocas, **When** o usuário envia uma nova mensagem, **Then** o agente responde levando em conta todo o histórico anterior da ideia.
5. **Given** o agente está processando, **When** o usuário clica em "Interromper", **Then** o turno é cancelado, a mensagem do usuário fica no histórico marcada como "interrompida", o campo de envio volta a ficar habilitado e a próxima mensagem continua a mesma conversa.

---

### User Story 2 - Responder às perguntas estruturadas do agente (Priority: P1)

Sempre que precisa de uma decisão do usuário, o agente faz perguntas estruturadas em vez de perguntas em texto livre. Cada pergunta tem um título curto, de 2 a 4 opções com descrição e a opção recomendada destacada. Pode ser de seleção única ou múltipla e sempre oferece um campo "Outro" para resposta livre. Várias perguntas de uma mesma rodada são respondidas juntas e enviadas de uma vez.

**Why this priority**: É o formato principal da interação de refinamento e o pedido explícito do usuário. Sem ele o grilling vira um chat comum.

**Independent Test**: Provocar uma resposta do agente com duas perguntas, uma de seleção única e outra de múltipla escolha. Escolher uma opção na primeira e preencher "Outro" na segunda, enviar e ver as respostas registradas no histórico e uma nova resposta do agente.

**Acceptance Scenarios**:

1. **Given** o agente respondeu com perguntas, **When** a resposta chega, **Then** é exibido um card com todas as perguntas da rodada. Cada pergunta mostra suas opções com descrição, a recomendada marcada e o campo "Outro".
2. **Given** um card de perguntas pendente, **When** o usuário ainda não respondeu, **Then** o campo de mensagem livre fica bloqueado com a indicação de que é preciso responder às perguntas.
3. **Given** uma pergunta de seleção múltipla, **When** o usuário marca mais de uma opção, **Then** todas as marcadas são enviadas como resposta.
4. **Given** um card com várias perguntas, **When** alguma pergunta está sem opção escolhida e sem "Outro" preenchido, **Then** o botão de enviar respostas fica desabilitado.
5. **Given** o usuário enviou as respostas, **When** o histórico é exibido, **Then** o card aparece respondido, em modo leitura, com as escolhas feitas.
6. **Given** a resposta do agente não respeita o formato esperado, **When** ela chega, **Then** o conteúdo é exibido como mensagem de texto e a conversa continua normalmente.

---

### User Story 3 - Fechar a ideia e gerar a Entrega (Priority: P1)

A qualquer momento do refinamento o usuário clica em **Fechar ideia**. O agente consolida a conversa num PRD com seções padrão e sugere um título e um objetivo. Numa tela de revisão, o usuário pode editar o PRD, o título e o objetivo, ou voltar ao chat para refinar mais. Ao confirmar, o sistema cria uma Entrega no projeto com o PRD como conteúdo da primeira fase em rascunho, e a ideia passa a "Fechada" com link para a Entrega.

**Why this priority**: É o resultado de negócio da funcionalidade: transformar a ideia refinada em trabalho rastreável no fluxo de Entregas.

**Independent Test**: Com uma ideia que já tem conversa, clicar em "Fechar ideia", aguardar a geração, editar uma linha do PRD e confirmar. A Entrega deve aparecer no projeto com o PRD editado na fase Discovery em rascunho.

**Acceptance Scenarios**:

1. **Given** uma ideia em refinamento sem agente processando, **When** o usuário clica em "Fechar ideia", **Then** o indicador de espera é exibido e, ao concluir, é aberta a tela de revisão com o PRD gerado, o título sugerido e o objetivo sugerido.
2. **Given** o PRD gerado, **When** a tela de revisão abre, **Then** o PRD contém as seções Problema, Objetivos, Usuários, Escopo / Fora de escopo, Requisitos, Critérios de aceite, Decisões tomadas e Questões em aberto, salvo se o template do agente do projeto tiver sido alterado.
3. **Given** a tela de revisão, **When** o usuário edita o PRD, o título ou o objetivo e confirma, **Then** é criada uma Entrega com o título e o objetivo editados, posicionada na primeira fase do projeto. O conteúdo dessa fase é o PRD editado, em status rascunho.
4. **Given** a Entrega foi criada, **When** o usuário volta à ideia, **Then** a ideia está "Fechada", mostra link para a Entrega e o chat fica somente leitura.
5. **Given** a tela de revisão, **When** o usuário escolhe "Voltar ao chat", **Then** a ideia continua "Em refinamento" e a conversa pode prosseguir. Um novo "Fechar ideia" gera o PRD novamente a partir da conversa completa.
6. **Given** uma Entrega criada a partir de uma ideia, **When** o usuário abre a Entrega, **Then** há um link para a conversa de origem, em modo leitura.

---

### User Story 4 - Retomar e gerenciar ideias (Priority: P2)

A aba Discover lista as ideias do projeto com título, status e data da última atividade. O usuário pode reabrir uma ideia em refinamento e continuar de onde parou, mesmo dias depois ou em outro navegador. Pode também descartar uma ideia que não vai seguir em frente.

**Why this priority**: Refinamentos reais se estendem por mais de uma sessão. Sem retomada, o usuário perde o trabalho ao sair da tela. Ainda assim, as histórias P1 já entregam valor numa única sessão.

**Independent Test**: Iniciar uma ideia, trocar algumas mensagens, sair da tela, voltar pela lista da aba Discover e enviar nova mensagem. O agente deve responder considerando o que já foi conversado.

**Acceptance Scenarios**:

1. **Given** um projeto com ideias, **When** o usuário abre a aba Discover, **Then** vê o campo de nova ideia e a lista de ideias com título, status (Em refinamento, Fechada, Descartada) e última atividade, mais recentes primeiro.
2. **Given** uma ideia em refinamento, **When** o usuário a abre pela lista, **Then** vê todo o histórico e pode continuar a conversa com o contexto preservado.
3. **Given** a conversa foi iniciada noutra máquina ou o contexto local do agente foi perdido, **When** o usuário envia uma nova mensagem, **Then** o agente responde considerando todo o histórico salvo da ideia.
4. **Given** uma ideia em refinamento, **When** o usuário escolhe "Descartar" e confirma, **Then** a ideia passa a "Descartada", deixa de aceitar mensagens e continua disponível para leitura.
5. **Given** o usuário saiu da tela com o agente ainda processando, **When** volta à ideia, **Then** vê a resposta, se já tiver chegado, ou o indicador de espera, se o turno ainda estiver em andamento.

---

### User Story 5 - Configurar o agente de discover do projeto (Priority: P3)

Cada projeto tem um agente "Discover" padrão, criado automaticamente, com as instruções de grilling, o formato de resposta e o template de PRD. O usuário pode editar esse agente ou vincular outro agente do catálogo do projeto ao Discover, ajustando o comportamento do refinamento e o template de PRD.

**Why this priority**: O padrão já atende ao fluxo principal. A personalização é uma melhoria por projeto.

**Independent Test**: Editar o template de PRD no agente Discover de um projeto, fechar uma ideia e verificar que o PRD segue o template editado.

**Acceptance Scenarios**:

1. **Given** um projeto recém-criado, **When** o usuário abre o catálogo de agentes, **Then** existe um agente "Discover" somente leitura vinculado ao Discover do projeto.
2. **Given** um projeto existente antes desta funcionalidade, **When** a funcionalidade é disponibilizada, **Then** o projeto também passa a ter o agente "Discover" padrão vinculado.
3. **Given** o usuário vinculou outro agente ao Discover, **When** inicia ou continua uma ideia, **Then** os próximos turnos usam o agente vinculado.
4. **Given** nenhum agente está vinculado ao Discover, **When** o usuário tenta enviar uma ideia, **Then** o envio é bloqueado com aviso orientando a configurar um agente.

---

### Edge Cases

- **Runner offline**: enquanto o runner do projeto está desconectado, o campo de envio (nova ideia, mensagem, respostas e "Fechar ideia") fica desabilitado com o aviso "Runner offline". Ele reabilita sozinho quando o runner reconecta, sem enfileirar mensagens.
- **Runner cai durante um turno**: o turno é marcado como falho. O chat mostra uma mensagem de erro com opção de reenviar a última mensagem, e o histórico não é perdido.
- **Erro do agente** (falha de execução, limite de uso etc.): o chat exibe uma mensagem de erro legível no lugar da resposta e libera o envio para nova tentativa.
- **Perguntas com formato inválido** (menos de 2 ou mais de 4 opções, campos ausentes): a resposta é exibida como texto, sem quebrar a conversa.
- **Resposta mista**: o agente envia texto e perguntas no mesmo turno. O texto é exibido acima do card de perguntas.
- **Duas abas abertas na mesma ideia**: ambas refletem o mesmo estado em tempo real. Um envio feito numa aba bloqueia o envio na outra enquanto o turno está em andamento.
- **Envio duplo**: não é possível iniciar um novo turno numa ideia que já tem um turno em andamento.
- **Fechar ideia sem conversa além da descrição inicial**: permitido. O PRD gerado marca em "Questões em aberto" o que não foi refinado.
- **Falha na geração do PRD**: a ideia permanece "Em refinamento", o erro é exibido e o usuário pode tentar fechar novamente.
- **Ideia fechada ou descartada**: não aceita mensagens, nem novo fechamento, nem descarte.
- **Repositório desatualizado ou indisponível localmente**: o agente responde com base no que estiver disponível e o turno não falha só por isso. Se o repositório não puder ser preparado, o turno falha com mensagem clara.
- **Trabalho em andamento nos cards**: um card em execução no Kanban do mesmo projeto não atrasa nem interfere nos turnos de discover, e vice-versa.

## Requirements *(mandatory)*

### Functional Requirements

**Ideias e navegação**

- **FR-001**: O sistema MUST oferecer, em cada projeto, uma aba "Discover" com um campo de texto multilinha "Descreva sua ideia" e a lista das ideias do projeto.
- **FR-002**: Ao enviar o texto, o sistema MUST criar uma ideia vinculada ao projeto, com status "Em refinamento" e título provisório igual à primeira linha não vazia do texto (truncada a 120 caracteres). Em seguida, MUST abrir a tela de chat da ideia e iniciar o primeiro turno do agente com o texto como primeira mensagem.
- **FR-003**: A lista MUST mostrar título, status e data da última atividade de cada ideia, ordenada da mais recente para a mais antiga, e cada item MUST abrir a tela de chat da ideia.
- **FR-004**: Uma ideia MUST ter exatamente um destes status: "Em refinamento", "Fechada" ou "Descartada". As únicas transições permitidas são Em refinamento → Fechada e Em refinamento → Descartada.
- **FR-005**: O usuário MUST poder descartar uma ideia em refinamento, após confirmação.

**Conversa**

- **FR-006**: O sistema MUST persistir todas as mensagens da ideia (do usuário, do agente, cards de perguntas e respectivas respostas), na ordem e com autoria e horário, para permitir retomada a qualquer momento e de qualquer navegador.
- **FR-007**: Cada mensagem do usuário MUST disparar um turno do agente de discover no runner local do projeto. O agente MUST receber o contexto de toda a conversa anterior da ideia.
- **FR-008**: Se o contexto local da conversa não estiver disponível no runner (outra máquina, contexto removido), o sistema MUST reconstituir o contexto a partir do histórico persistido, sem ação do usuário.
- **FR-009**: Cada resposta do agente MUST ser classificada como "texto" ou "perguntas", conforme o formato de resposta definido nas instruções do agente. Uma resposta pode trazer texto introdutório junto com perguntas.
- **FR-010**: Respostas que não respeitem o formato MUST ser exibidas como texto, sem interromper a conversa.
- **FR-011**: Mensagens de texto do agente MUST ser renderizadas como Markdown.
- **FR-012**: Um card de perguntas MUST exibir, para cada pergunta: título curto, enunciado, de 2 a 4 opções (rótulo e descrição), a opção recomendada destacada, o modo de seleção (única ou múltipla) e um campo "Outro" de texto livre.
- **FR-013**: O usuário MUST responder a todas as perguntas de um card de uma só vez. O envio só é habilitado quando cada pergunta tem ao menos uma opção marcada ou o campo "Outro" preenchido.
- **FR-014**: Enquanto houver um card de perguntas sem resposta, o campo de mensagem livre MUST ficar bloqueado.
- **FR-015**: Após o envio, o card MUST ficar em modo leitura mostrando as escolhas feitas, e as respostas MUST ser enviadas ao agente identificando a pergunta e a escolha (ou o texto de "Outro").

**Espera, interrupção e disponibilidade**

- **FR-016**: Do envio até a resposta, o chat MUST exibir um indicador de espera ("Pensando…" animado), desabilitar o envio e mostrar o botão "Interromper".
- **FR-017**: "Interromper" MUST cancelar o turno em andamento, marcar a mensagem do usuário como "interrompida" e liberar o envio. A conversa MUST continuar com o mesmo contexto no próximo turno.
- **FR-018**: O estado do turno (em andamento, concluído, falho, interrompido) MUST ser atualizado em tempo real em todas as abas abertas na ideia, inclusive ao reabrir a tela durante um turno.
- **FR-019**: O sistema MUST impedir mais de um turno simultâneo na mesma ideia.
- **FR-020**: Quando o runner do projeto estiver offline, o sistema MUST bloquear o envio de novas ideias, mensagens, respostas e o "Fechar ideia", exibindo o aviso "Runner offline", e MUST reabilitar automaticamente quando o runner reconectar.
- **FR-021**: Falhas de execução do agente MUST aparecer no chat como mensagem de erro legível, preservando o histórico e liberando nova tentativa.

**Execução do agente**

- **FR-022**: O agente de discover MUST ter acesso somente de leitura ao código do repositório do projeto, na versão mais recente do branch padrão. Qualquer alteração que ele tente fazer MUST ser descartada.
- **FR-023**: Turnos de discover MUST NOT esperar nem interferir em execuções de cards ou fases em andamento no mesmo projeto, e essas execuções MUST NOT ver ou alterar o ambiente usado pelo discover.
- **FR-024**: O progresso do agente durante o turno (como arquivos lidos) MAY ser exibido como atividade secundária, mas o indicador de espera MUST permanecer até a resposta final.

**Agente de discover configurável**

- **FR-025**: Cada projeto MUST ter um vínculo "Discover" que aponta para um agente do catálogo do projeto.
- **FR-026**: Projetos novos e existentes MUST receber um agente padrão "Discover", somente leitura e vinculado ao Discover. Ele contém as instruções de refinamento (perguntar sempre que houver decisão, uma rodada por vez, com recomendação), o formato de resposta obrigatório e o template de PRD.
- **FR-027**: O usuário MUST poder editar o agente padrão ou vincular outro agente ao Discover. A troca vale para os próximos turnos de todas as ideias do projeto.
- **FR-028**: Sem agente vinculado ao Discover, o sistema MUST bloquear o envio de ideias e mensagens com aviso orientando a configuração.

**Fechamento e Entrega**

- **FR-029**: Enquanto a ideia estiver "Em refinamento" e sem turno em andamento, o usuário MUST poder acionar "Fechar ideia" a qualquer momento.
- **FR-030**: "Fechar ideia" MUST disparar um turno final que pede ao agente o PRD consolidado da conversa, seguindo o template do agente, mais um título e um objetivo sugeridos para a Entrega.
- **FR-031**: O sistema MUST exibir uma tela de revisão com o PRD editável em Markdown, com pré-visualização, e campos editáveis de título e objetivo.
- **FR-032**: Na revisão, o usuário MUST poder "Voltar ao chat" sem fechar a ideia. Um novo "Fechar ideia" MUST gerar o PRD novamente a partir da conversa completa.
- **FR-033**: Ao confirmar, o sistema MUST criar uma Entrega no projeto com o título e o objetivo revisados, na primeira fase do projeto. O conteúdo dessa fase deve ser o PRD revisado, em status rascunho, seguindo dali em diante o fluxo normal de aprovação de fases.
- **FR-034**: A criação da Entrega e a mudança da ideia para "Fechada" MUST ocorrer juntas: ou as duas acontecem, ou nenhuma.
- **FR-035**: Uma ideia fechada MUST guardar o link para sua Entrega e exibir o chat somente leitura. A Entrega MUST exibir link para a conversa de origem.
- **FR-036**: Ideias "Fechadas" ou "Descartadas" MUST NOT aceitar novas mensagens, respostas, fechamento ou descarte.

### Key Entities

- **Ideia**: proposta em refinamento dentro de um projeto. Atributos: título (provisório e, depois do fechamento, o da Entrega), texto original, status (Em refinamento, Fechada, Descartada), criada por, datas de criação e última atividade, referência ao contexto de conversa do agente no runner e Entrega gerada (quando fechada).
- **Mensagem da ideia**: item do histórico. Atributos: autor (usuário, agente ou sistema), tipo (texto, perguntas, respostas, erro), conteúdo, estado (normal, interrompida, falha) e horário. Mensagens do tipo "perguntas" contêm a lista de perguntas; as do tipo "respostas" referenciam o card respondido e as escolhas.
- **Pergunta estruturada**: título curto, enunciado, de 2 a 4 opções (rótulo, descrição, recomendada sim/não) e seleção múltipla sim/não.
- **Turno de discover**: execução do agente para uma ideia. Atributos: mensagem de origem, tipo (conversa ou fechamento), status (em andamento, concluído, falho, interrompido), início e fim. Para turnos de fechamento, guarda o PRD, o título e o objetivo sugeridos.
- **Vínculo Discover do projeto**: o agente do catálogo do projeto que conduz o discover.
- **Entrega** (existente): passa a poder ter uma ideia de origem, e o conteúdo inicial de sua primeira fase é o PRD.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: O usuário vai da descrição da ideia ao chat com o indicador de espera visível em até 2 segundos após enviar, com o runner online.
- **SC-002**: Em 100% dos turnos o usuário vê um sinal de espera imediatamente após enviar e um desfecho visível (resposta, erro ou interrupção), sem estados travados que exijam recarregar a página.
- **SC-003**: Pelo menos 95% das respostas do agente padrão que pedem decisão do usuário chegam como perguntas estruturadas, e não como perguntas em texto livre.
- **SC-004**: O usuário consegue ir de uma ideia refinada até uma Entrega criada com o PRD na primeira fase em menos de 3 minutos, contando a partir do clique em "Fechar ideia" e excluindo o tempo de geração do agente.
- **SC-005**: 100% das ideias retomadas, inclusive de outro navegador ou após perda do contexto local, continuam a conversa com todo o histórico considerado pelo agente.
- **SC-006**: Nenhum turno de discover espera por execuções de cards ou fases do mesmo projeto, nem as atrasa.
- **SC-007**: Nenhuma alteração no repositório do usuário é causada por um turno de discover.

## Assumptions

- O usuário de Discover é o mesmo membro autenticado do projeto que hoje cria Entregas. Não há papéis ou permissões novos.
- O fluxo depende do runner do projeto conectado. Discover sem runner (execução na nuvem) está fora de escopo.
- O formato de resposta do agente é um contrato definido nas instruções do agente. Respostas fora do contrato são toleradas e exibidas como texto, sem tentativa de correção automática.
- O agente não consegue usar perguntas interativas nativas da ferramenta de agente no modo não interativo. Por isso, as perguntas estruturadas fazem parte do formato de resposta.
- A resposta do agente é exibida completa ao fim do turno. Streaming do texto da resposta está fora de escopo; só a atividade secundária (FR-024) pode aparecer durante o turno.
- O título provisório da ideia vem da primeira linha do texto. Um título definitivo só é proposto no fechamento.
- Ideias descartadas não podem ser reabertas nesta versão.
- Reabrir uma ideia fechada, ou gerar mais de uma Entrega a partir da mesma ideia, está fora de escopo.
- Edição ou exclusão de mensagens já enviadas está fora de escopo.
- A Entrega criada segue normalmente a configuração de fases do projeto. A regra de não alterar fases com Entregas ativas também vale para Entregas nascidas de ideias.

### Decisões técnicas já tomadas (insumo para o plano)

Estas decisões foram fechadas no refinamento e devem guiar `/speckit-plan`. Mudanças no protocolo do runner e no schema exigem ADR (Constituição, Governança).

- Novo tipo de job no protocolo runner ↔ backend para turnos de discover, separado de `JOB_DISPATCH` e `STAGE_DISPATCH`.
- Cada turno executa o CLI do agente em modo não interativo com saída `stream-json`, retomando a sessão via `--resume <session_id>`. O `session_id` é capturado do evento de inicialização e salvo na ideia. Se a sessão local não existir, o transcript persistido é reenviado como contexto (FR-008).
- O discover roda numa git worktree dedicada do branch padrão, atualizada (pull) antes de cada turno, fora do lock de repositório usado por cards e fases.
- O agente usa `can_write = false`, e o mecanismo de proteção do workspace reverte alterações.
- O agente é vinculado por um novo escopo `discover` em PipelineStep. O agente padrão "Discover" é semeado na criação do projeto e via migração para projetos existentes.
- Envelope de resposta: `{type: "text" | "questions", text?, questions?: [{question, header, options: [{label, description, recommended}], multiSelect}]}`.
- Interromper reutiliza `JOB_CANCEL`.
