# Feature Specification: Handoff entre colunas do Kanban

**Feature Branch**: `027-kanban-column-handoff`

**Created**: 2026-10-30

**Status**: Draft

**Input**: User description: "Handoff entre colunas do Kanban. Hoje a saída de um agente só chega ao agente seguinte dentro da mesma coluna; entre colunas nada é passado (o agente de review não recebe o que o agente de doing produziu). Cada coluna do quadro deve poder declarar se produz e/ou consome um artefato de handoff: um resumo estruturado da etapa que a coluna seguinte recebe no prompt, visível na UI e no MCP, editável por um humano antes da próxima coluna rodar." (decisões detalhadas na sessão de descoberta, consolidadas abaixo).

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - A coluna seguinte recebe o resumo da anterior (Priority: P1)

Como tech lead, quero que o agente de review receba um resumo estruturado do que o agente de doing fez (resumo, decisões, pendências e riscos). Assim a revisão parte do contexto real da implementação, e não só do diff e da descrição original do card.

**Why this priority**: É o problema central. Sem produção e consumo, as colunas continuam sem conversar e nada mais da feature tem valor.

**Independent Test**: Num quadro com "doing" marcada como produtora e "review" como consumidora, mover um card para doing, esperar a cadeia terminar com sucesso, mover para review e confirmar que o prompt do primeiro agente da review contém a seção "Handoff da coluna Doing" com o conteúdo gravado.

**Acceptance Scenarios**:

1. **Given** a coluna "Doing" com handoff de produção ligado e dois agentes, **When** a cadeia de um card termina com sucesso, **Then** o último agente recebeu a instrução de encerrar com o bloco de handoff, e uma versão 1 do handoff de "Doing" fica gravada para o card, com origem "agente".
2. **Given** um card com handoff gravado de "Doing" e a coluna "Review" com consumo ligado, **When** o card entra em "Review", **Then** o primeiro agente da cadeia recebe a seção "Handoff da coluna Doing" com resumo, decisões, pendências e riscos; os demais agentes não a recebem diretamente.
3. **Given** a coluna "Doing" com produção ligada, **When** o último agente termina sem o bloco de handoff, com conteúdo mal formado ou com qualquer uma das quatro chaves ausente ou com tipo errado, **Then** o passo falha, a coluna fica com falha e nenhuma versão nova é gravada.
4. **Given** um card que passou por "Doing" (produtora) e "QA" (produtora e consumidora), **When** entra em "Review" (consumidora), **Then** recebe só o handoff mais recente de "QA", sem os de "Doing".
5. **Given** um card de volta em "Doing" vindo de "Review", sendo "Review" produtora e "Doing" consumidora, **When** a cadeia de "Doing" começa, **Then** recebe o handoff mais recente de "Review".
6. **Given** um handoff cujo texto renderizado passa do limite de tamanho do encadeamento, **When** é entregue ao primeiro agente, **Then** a seção é cortada no limite e o run registra o aviso de handoff truncado; o handoff gravado continua inteiro.
7. **Given** uma coluna sem handoff ligado, **When** um card roda nela, **Then** o comportamento é exatamente o atual: nenhuma instrução extra, nenhuma seção nova e nenhuma versão gravada.

---

### User Story 2 - Configurar produção e consumo por coluna (Priority: P1)

Como tech lead, quero ligar ou desligar, para cada coluna de um quadro, se ela produz e se ela consome handoff, tanto nas colunas padrão quanto nas customizadas.

**Why this priority**: Sem configuração ninguém liga a feature, já que tudo vem desligado.

**Independent Test**: Em Propriedades do projeto, editar as colunas de um quadro, ligar "produz" em Doing e "consome" em Review, salvar, recarregar e ver os flags persistidos; tentar ligar "produz" numa coluna sem agentes e ver o erro.

**Acceptance Scenarios**:

1. **Given** qualquer quadro, novo ou já existente, **When** o usuário abre a configuração das colunas, **Then** todas as colunas aparecem com "produz" e "consome" desligados.
2. **Given** uma coluna com pelo menos um agente, **When** o usuário liga "produz" e salva, **Then** o flag é persistido.
3. **Given** uma coluna sem agentes, **When** o usuário tenta salvar com "produz" ligado, **Then** o salvamento é recusado com uma mensagem que explica que produzir exige ao menos um agente.
4. **Given** a coluna inicial (Backlog), **When** o usuário tenta ligar "produz" ou "consome", **Then** os controles estão indisponíveis e uma requisição direta é recusada.
5. **Given** a coluna final, **When** o usuário liga "consome" e ela tem agentes, **Then** o flag é persistido.
6. **Given** uma coluna customizada criada pelo usuário, **When** ele liga os flags, **Then** ela tem o mesmo suporte das colunas padrão.
7. **Given** uma coluna com "produz" ligado, **When** o usuário remove todos os agentes dela e salva, **Then** o salvamento é recusado até "produz" ser desligado ou um agente ser adicionado.

---

### User Story 3 - Ver e editar o handoff no card (Priority: P2)

Como membro do projeto, quero ler o handoff de cada coluna no detalhe do card, ver as versões anteriores e, com o card parado, corrigir ou completar o conteúdo antes que a próxima coluna rode.

**Why this priority**: Dá controle humano sobre o que passa entre colunas. A feature funciona sem a UI, mas fica opaca.

**Independent Test**: Abrir um card com handoff, ver a aba Handoff com as quatro seções formatadas, alternar para JSON, editar uma pendência, salvar, ver a versão 2 com origem "humano" e confirmar que a próxima coluna recebe a versão 2.

**Acceptance Scenarios**:

1. **Given** um card com handoffs de uma ou mais colunas, **When** o usuário abre a aba Handoff, **Then** vê, por coluna, a versão mais recente formatada em Resumo, Decisões, Pendências e Riscos, com número da versão, origem (agente ou humano), autor e data.
2. **Given** a aba Handoff aberta, **When** o usuário alterna para JSON, **Then** vê o conteúdo bruto da mesma versão.
3. **Given** um handoff com várias versões, **When** o usuário abre a lista de versões e escolhe uma antiga, **Then** vê o conteúdo dela em modo só leitura.
4. **Given** um card sem job em execução, **When** o usuário edita o handoff pelo formulário por campo e salva, **Then** uma nova versão é gravada com origem "humano" e o autor da edição, e a versão do agente continua no histórico.
5. **Given** um card com job em execução, **When** o usuário tenta editar, **Then** o botão Editar fica indisponível, e uma tentativa direta é recusada como conflito.
6. **Given** uma edição com resumo vazio ou campo ausente, **When** o usuário tenta salvar, **Then** o salvamento é recusado com a indicação do campo inválido.
7. **Given** um card sem handoff e um quadro com pelo menos uma coluna produtora, **When** o usuário escolhe "Criar handoff" e indica a coluna produtora, **Then** a versão 1 é gravada com origem "humano" para aquela coluna.
8. **Given** um card que nunca passou por uma coluna com handoff e um quadro sem coluna produtora, **When** o usuário abre a aba Handoff, **Then** vê um estado vazio explicando que nenhuma coluna produz handoff.

---

### User Story 4 - Coluna consumidora sem handoff disponível (Priority: P2)

Como tech lead, quero que uma coluna que consome handoff não rode às cegas quando nenhum handoff existe para o card, e quero conseguir destravá-la.

**Why this priority**: Garante que a configuração de consumo é respeitada; sem isso, a revisão poderia rodar sem o contexto que o usuário pediu.

**Independent Test**: Mover um card direto do Backlog para uma coluna consumidora, ver o card com falha "handoff indisponível" sem nenhum job no runner, criar um handoff à mão e usar Retry para rodar a cadeia com ele.

**Acceptance Scenarios**:

1. **Given** um card sem nenhum handoff gravado, **When** ele é movido para uma coluna consumidora, **Then** o move é aceito, nenhum job é enviado ao runner, e o card fica com falha e a mensagem "nenhuma coluna produziu handoff para este card".
2. **Given** esse card com falha, **When** o usuário cria um handoff e aciona Retry, **Then** a cadeia é enviada com o handoff criado.
3. **Given** um card que tem só handoff da própria coluna consumidora (por já ter passado por ela antes), **When** volta a ela, **Then** esse handoff não conta como handoff disponível, porque vem da própria coluna.

---

### User Story 5 - Ciclo de vida: reexecução, restart, falha e cancelamento (Priority: P2)

Como tech lead, quero que reexecutar colunas gere novas versões e que falhas, cancelamentos e restarts nunca apaguem o último handoff válido.

**Why this priority**: Sem regras claras, o handoff ficaria inconsistente ao mover cards para trás ou reiniciar agentes.

**Independent Test**: Rodar Doing duas vezes (versões 1 e 2), rodar uma terceira vez e cancelar, e confirmar que a versão 2 continua sendo a mais recente e é a que Review recebe.

**Acceptance Scenarios**:

1. **Given** um card com a versão 1 do handoff de "Doing", **When** o card volta para "Doing" e a cadeia termina com sucesso, **Then** é gravada a versão 2.
2. **Given** um card com a versão 2 de "Doing", **When** uma nova execução de "Doing" falha ou é cancelada, **Then** nada é gravado nem apagado, e a versão 2 continua sendo a mais recente.
3. **Given** uma cadeia produtora que falhou no meio, **When** o usuário reinicia um agente intermediário e a cadeia termina, **Then** a nova versão é gravada e as anteriores continuam no histórico.
4. **Given** uma coluna consumidora, **When** o usuário reinicia um agente ou aciona Retry depois de editar o handoff, **Then** o envio leva a versão mais recente no momento do restart, e o run registra qual versão consumiu.
5. **Given** um card cancelado, **When** o cancelamento ocorre durante o último agente de uma coluna produtora, **Then** nenhum handoff é gravado.

---

### User Story 6 - Acesso pelo MCP (Priority: P3)

Como agente externo (ou humano usando um cliente MCP), quero ler e editar o handoff de um card pelo MCP, com as mesmas regras da UI.

**Why this priority**: Fecha a visibilidade para fluxos automatizados; não bloqueia o uso pela UI.

**Independent Test**: Chamar a leitura para um card com handoff e receber a versão mais recente por coluna; gravar uma nova versão e vê-la na UI; tentar gravar com o card rodando e receber erro de conflito.

**Acceptance Scenarios**:

1. **Given** um card com handoffs, **When** a leitura é chamada só com o card, **Then** retorna a versão mais recente de cada coluna.
2. **Given** a leitura com coluna e versão, **When** chamada, **Then** retorna exatamente aquela versão, ou erro "não encontrado".
3. **Given** um card parado, **When** a gravação é chamada com conteúdo válido, **Then** grava uma nova versão com origem "humano" e o usuário do token como autor.
4. **Given** um card com job em execução, **When** a gravação é chamada, **Then** retorna erro de conflito.
5. **Given** conteúdo inválido ou coluna que não produz handoff, **When** a gravação é chamada, **Then** retorna erro de validação.

---

### User Story 7 - Agente que escreve o corpo do PR (Priority: P3)

Como tech lead, quero um agente "PR writer" pronto, que, como primeiro passo da review, reescreve o corpo do PR a partir do handoff recebido.

**Why this priority**: É o primeiro uso concreto do handoff, mas depende de tudo o resto e é configuração opcional.

**Independent Test**: Ligar "consome" na coluna de review, aceitar a sugestão de adicionar o PR writer como primeiro passo, rodar um card com handoff de Doing e ver o corpo do PR atualizado com o resumo, as decisões, as pendências e os riscos.

**Acceptance Scenarios**:

1. **Given** a biblioteca de agentes do projeto, **When** o usuário a abre, **Then** o agente "PR writer" está disponível.
2. **Given** a coluna de review sem o PR writer, **When** o usuário liga "consome", **Then** a tela oferece adicionar o PR writer como primeiro passo da cadeia; aceitar adiciona, recusar mantém a cadeia como está.
3. **Given** o PR writer como primeiro passo da review e um card com handoff, **When** a cadeia roda, **Then** o corpo do PR do card passa a refletir o handoff recebido.
4. **Given** qualquer quadro, **When** o usuário não liga "consome", **Then** nenhum agente é adicionado automaticamente.

---

### Edge Cases

- O último agente emite mais de um bloco de handoff: vale o último.
- O bloco existe, mas tem chaves extras além das quatro: as extras são descartadas e o restante é validado normalmente.
- Listas com itens que não são texto, ou resumo só com espaços: inválido, e a coluna falha.
- A coluna produtora tem só um agente: ele é ao mesmo tempo o primeiro (recebe o handoff consumido, se a coluna também consome) e o último (recebe a instrução de produção).
- A coluna produtora é removida do quadro depois de gerar handoffs: os handoffs continuam legíveis no card com o último nome da coluna, mas a criação manual para ela não é mais oferecida.
- O flag "produz" é desligado depois de gerar handoffs: as versões continuam no histórico e ainda podem ser consumidas como "último handoff produzido".
- Se o card mudar de quadro dentro do projeto, só contam handoffs de colunas do quadro atual dele.
- Auto-avanço de uma coluna produtora para uma consumidora: o handoff recém-gravado é o que vai no envio seguinte.
- Restart do último agente de uma coluna produtora: a instrução de produção é injetada de novo e, se a cadeia terminar com sucesso, gera nova versão.
- Runner com protocolo anterior ao exigido: é recusado na conexão com a mensagem de atualização, como nas versões anteriores do protocolo.
- Edições concorrentes do mesmo handoff: cada gravação gera uma versão; a que chegar por último é a mais recente.

## Requirements *(mandatory)*

### Functional Requirements

**Configuração**

- **FR-001**: Cada coluna de quadro MUST ter dois atributos independentes, "produz handoff" e "consome handoff", ambos desligados por padrão em quadros novos e existentes.
- **FR-002**: O sistema MUST recusar salvar uma coluna com "produz" ligado e nenhum agente na cadeia.
- **FR-003**: O sistema MUST recusar "produz" ou "consome" ligados na coluna inicial.
- **FR-004**: Colunas customizadas e colunas padrão MUST ter o mesmo suporte aos dois atributos, incluindo a coluna final.
- **FR-005**: Uma coluna com os dois atributos desligados MUST se comportar exatamente como antes desta feature.

**Produção**

- **FR-006**: Quando a coluna produz, o último agente da cadeia MUST receber uma instrução fixa para encerrar a resposta com um bloco de handoff delimitado, contendo um objeto estruturado com quatro campos obrigatórios: resumo (texto não vazio), decisões, pendências e riscos (listas de textos, que podem ser vazias).
- **FR-007**: Ao fim do último agente de uma coluna produtora, o sistema MUST extrair o último bloco de handoff e validá-lo; bloco ausente ou inválido MUST fazer o passo falhar com um erro que indique o motivo.
- **FR-008**: Ao fim bem-sucedido da cadeia de uma coluna produtora, o sistema MUST validar o handoff de novo e gravá-lo como nova versão para o par (card, coluna), com origem "agente" e vínculo com o run que o produziu.
- **FR-009**: Falha, cancelamento ou restart MUST NOT apagar nem alterar versões já gravadas; falha e cancelamento MUST NOT gravar versão nova.

**Consumo**

- **FR-010**: Quando um card entra numa coluna consumidora, o sistema MUST selecionar a versão mais recente do handoff da última coluna que produziu handoff para o card, excluindo a própria coluna atual, e enviá-la junto com o job.
- **FR-011**: O handoff consumido MUST aparecer apenas no prompt do primeiro agente da cadeia, numa seção própria intitulada com o nome da coluna de origem, com os quatro campos.
- **FR-012**: Se a seção renderizada passar do limite de tamanho já usado no encadeamento entre agentes, ela MUST ser cortada no limite e o run MUST registrar um aviso de truncamento; o handoff gravado MUST continuar inteiro.
- **FR-013**: Se a coluna consome e não há handoff disponível, o sistema MUST aceitar o move, MUST NOT enviar o job ao runner e MUST deixar o card com falha e a mensagem de handoff indisponível. Retry MUST tentar de novo com a mesma regra.
- **FR-014**: Restart de agente e Retry numa coluna consumidora MUST enviar a versão mais recente disponível no momento do restart.
- **FR-015**: Cada run que consumiu handoff MUST registrar a coluna e a versão consumidas.

**Edição e visibilidade**

- **FR-016**: O detalhe do card MUST ter uma aba Handoff que mostra, por coluna, a versão mais recente formatada, com versão, origem, autor e data; um modo de visualização do conteúdo bruto; e a lista de versões, cada uma consultável.
- **FR-017**: Usuários com permissão de editar cards MUST poder gravar uma nova versão do handoff de uma coluna por um formulário por campo, com a mesma validação da produção, gravada com origem "humano" e o autor.
- **FR-018**: Usuários MUST poder criar a primeira versão de um handoff para qualquer coluna produtora do quadro do card.
- **FR-019**: Edição e criação MUST ser recusadas como conflito enquanto o card tiver job em execução.
- **FR-020**: O MCP MUST oferecer leitura do handoff de um card (a mais recente por coluna, ou uma coluna e versão específicas) e gravação de nova versão humana, com as mesmas regras de validação, permissão e conflito da UI.

**Corpo do PR**

- **FR-021**: A biblioteca de agentes MUST oferecer um agente "PR writer" que, ao receber um handoff, reescreve o corpo do PR do card a partir dele.
- **FR-022**: Ao ligar "consome" numa coluna de revisão que não tem o PR writer, a tela de configuração MUST oferecer adicioná-lo como primeiro passo, sem adicioná-lo sem confirmação.

**Compatibilidade**

- **FR-023**: O runner MUST exigir a nova versão do protocolo; runners anteriores MUST ser recusados na conexão com a orientação de atualização.

### Key Entities

- **Handoff de card (versão)**: o resumo estruturado que uma coluna deixou para um card. Atributos: card, quadro, coluna de origem, número de versão (sequencial por card e coluna), conteúdo (resumo, decisões, pendências, riscos), origem (agente ou humano), run de origem (quando é do agente), autor (quando é humano) e data de criação. Versões nunca são alteradas; editar cria uma nova.
- **Coluna de quadro** (existente, feature 026): ganha os atributos "produz handoff" e "consome handoff".
- **Run de agente** (existente): passa a registrar qual coluna e versão de handoff consumiu, e os avisos novos (handoff truncado).
- **Agente "PR writer"**: agente da biblioteca, com prompt voltado a reescrever o corpo do PR a partir do handoff.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% das execuções bem-sucedidas de colunas produtoras, existe uma nova versão do handoff gravada para o card e a coluna.
- **SC-002**: Em 100% das entradas de cards em colunas consumidoras com handoff disponível, o primeiro agente recebe o handoff da última coluna produtora; sem handoff disponível, 0 jobs são enviados.
- **SC-003**: Quadros sem nenhuma coluna com handoff ligado mantêm prompts e resultados idênticos aos de antes da feature.
- **SC-004**: Um usuário consegue ler o handoff de um card e editá-lo em menos de 1 minuto, sem sair do detalhe do card.
- **SC-005**: Nenhuma falha, cancelamento ou restart apaga uma versão de handoff gravada (verificável pelo histórico de versões).
- **SC-006**: Com o PR writer como primeiro passo da revisão, o corpo do PR passa a conter o resumo, as decisões, as pendências e os riscos do handoff em todas as execuções bem-sucedidas.

## Assumptions

- A permissão para editar handoff é a mesma já exigida para editar ou mover cards no projeto.
- "Última coluna que produziu" considera apenas colunas do quadro em que o card está.
- O limite de tamanho é o mesmo já usado no encadeamento de saídas entre agentes da mesma coluna.
- A instrução de produção e o esquema do conteúdo são fixos e iguais para todas as colunas; esquema configurável por coluna fica fora do escopo.
- O PR writer usa as ferramentas que os agentes já têm para atualizar o PR; nenhuma ação nova do runner atualiza o PR por conta própria.
- Quadros e colunas existentes não são alterados pela migração além de receber os dois atributos desligados.
- Mudanças no esquema de dados e no protocolo do runner são registradas no ADR-0017, como exige a constituição.
- Esta feature entra antes da 025 e sobe o protocolo do runner de v4 para v5; a 025 passa a usar a versão seguinte.
- Fora do escopo: acumular handoffs de várias colunas, usar handoff em pipelines de fase da entrega ou no Discover, e entregar o handoff a todos os agentes da cadeia.
