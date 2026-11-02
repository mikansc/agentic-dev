# Feature Specification: Execução de jobs do runner em worktrees isoladas

**Feature Branch**: `028-runner-worktree-jobs`

**Created**: 2026-11-02

**Status**: Draft

**Input**: User description: "@specs/025-runner-worktree-jobs/spec.md" — refazer a spec 025 (worktrees isoladas e paralelismo no Local Runner) partindo do sistema atual, que já tem múltiplos quadros Kanban (026) e handoff entre colunas (027). A 025 foi escrita antes dessas features e fica substituída por esta. As questões em aberto da 025 entram aqui já decididas (research da 025, R1–R8).

---

## Contexto

Hoje o Local Runner executa os jobs de card e de fase direto no clone de trabalho que o usuário indicou ao subir o runner. Os dois tipos de job disputam uma única trava, então só um roda por vez, e o job de card troca o branch desse clone. O resultado:

- tarefas independentes não rodam em paralelo, mesmo em quadros diferentes;
- o clone de trabalho do usuário é alterado pelo runner, com troca de branch e arquivos gerados;
- a proteção que desfaz o que agentes somente leitura mudaram depende da trava global para não desfazer o trabalho de outro job.

Só o Discover já roda isolado, numa cópia de leitura própria.

Desde a 025, o sistema passou a ter vários quadros por projeto, cada um com colunas e agentes próprios (026), e colunas que produzem e consomem um handoff entre si (027). Esta spec trata as duas coisas como parte do comportamento existente, que precisa continuar funcionando com os jobs isolados e em paralelo.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Jobs de card e de fase isolados do clone do usuário (Priority: P1) 🎯 MVP

Como desenvolvedor que roda o Local Runner na própria máquina, quero que cada card e cada entrega trabalhem numa cópia de trabalho própria. Assim o meu clone fica intocado enquanto os agentes trabalham, e um job não interfere no outro.

**Why this priority**: É a base de tudo. Sem isolamento, rodar em paralelo é inseguro, e o clone do usuário continua sendo alterado.

**Independent Test**: Com limite de 1 job por vez (comportamento serial), mover um card de Doing para Review e rodar uma fase de entrega. Conferir que o branch e o estado do clone do usuário ficam iguais antes e depois, que o commit informado é o da cópia do card e que os arquivos gerados numa fase aparecem na fase seguinte da mesma entrega.

**Acceptance Scenarios**:

1. **Given** um card em qualquer quadro do projeto, **When** ele entra numa coluna com agentes, **Then** os agentes trabalham numa cópia de trabalho exclusiva do card, no branch do card, e o clone do usuário não muda de branch nem de arquivos.
2. **Given** um card que já rodou em Doing, **When** ele passa para Review, **Then** reaproveita a mesma cópia de trabalho, o pull request é garantido a partir dela e o commit informado é o último commit dessa cópia.
3. **Given** uma entrega com uma fase concluída que gerou arquivos, **When** a fase seguinte roda, **Then** ela trabalha na cópia da entrega, atualizada com a versão mais recente do branch base, e os arquivos gerados antes continuam disponíveis.
4. **Given** um agente somente leitura que altera arquivos, **When** a execução dele termina, **Then** as alterações são desfeitas só na cópia do próprio job, e outros jobs não são afetados.
5. **Given** uma coluna que produz handoff e outra que consome (027), **When** o card passa de uma para a outra, **Then** o handoff é produzido, validado e entregue exatamente como antes da mudança.
6. **Given** o branch do card em checkout no clone do usuário, sem mudanças pendentes, **When** o job começa, **Then** o clone é desanexado do branch automaticamente, o fato fica registrado no log do card e o job roda normalmente.
7. **Given** o branch do card em checkout no clone do usuário, com mudanças pendentes, **When** o job começa, **Then** o job falha sem rodar agentes, com uma mensagem que explica o motivo e o que fazer.
8. **Given** a cópia de um card apagada do disco à mão, **When** o card roda de novo, **Then** a cópia é recriada a partir do branch sem intervenção do usuário.

---

### User Story 2 - Vários jobs em paralelo, com limite por projeto (Priority: P1)

Como responsável pelo projeto, quero definir quantos jobs cada runner executa ao mesmo tempo. Assim várias tarefas avançam juntas sem estourar a CPU, o disco ou a cota de API da máquina.

**Why this priority**: É o ganho de produtividade que motivou a feature. Depende do isolamento da US1.

**Independent Test**: Mudar o limite para 3 com o runner online e ver o novo valor valer sem reiniciar o runner. Tentar 0 e 9 e ver o erro de validação. Com dois runners e limite 2, mover quatro cards e ver os quatro rodando juntos, dois por runner.

**Acceptance Scenarios**:

1. **Given** um projeto com limite 2, **When** dois cards entram em colunas com agentes, **Then** os dois rodam ao mesmo tempo, cada um na sua cópia.
2. **Given** um runner online, **When** o responsável muda o limite nas configurações do projeto, pela API ou pelo MCP, **Then** o runner passa a respeitar o novo limite sem ser reiniciado.
3. **Given** a tela de configurações do projeto, **When** o usuário informa um limite fora da faixa de 1 a 8, **Then** o valor é recusado com uma mensagem de validação e nada muda.
4. **Given** dois runners online e limite 2, **When** quatro jobs são disparados, **Then** os quatro rodam juntos, dois em cada runner.
5. **Given** jobs rodando e o limite reduzido, **When** o limite muda, **Then** os jobs em andamento terminam normalmente e nenhum job novo começa até sobrar vaga.
6. **Given** todas as vagas ocupadas, **When** o usuário envia uma mensagem no Discover, **Then** o turno do Discover começa na hora, porque o Discover não ocupa vaga.

---

### User Story 3 - Fila "Aguardando vaga" visível (Priority: P2)

Como desenvolvedor que move cards e roda fases, quero ver quais itens estão esperando vaga e em que posição. Assim sei que nada travou e quando cada item vai começar.

**Why this priority**: Sem a fila visível, os itens a mais parecem parados sem explicação. O paralelismo funciona sem ela, mas fica opaco.

**Independent Test**: Com limite 2, mover três cards para colunas com agentes. Ver dois rodando e o terceiro como "Aguardando vaga (1º)", que começa sozinho quando um dos dois termina. Desligar todos os runners e mover um card: ele aparece como "Aguardando runner", sem posição.

**Acceptance Scenarios**:

1. **Given** todas as vagas ocupadas, **When** um card entra numa coluna com agentes, **Then** ele fica com o status "Aguardando vaga" e a posição na fila, em qualquer quadro do projeto.
2. **Given** todas as vagas ocupadas, **When** o usuário manda rodar uma fase de entrega, **Then** a fase fica "Aguardando vaga — posição N na fila", em vez de dar erro, e o editor da fase fica bloqueado como quando ela está rodando.
3. **Given** itens esperando, **When** um job termina, um runner conecta ou o limite aumenta, **Then** os itens são despachados por ordem de chegada enquanto houver vaga, e as posições dos que continuam esperando são atualizadas na tela sem recarregar.
4. **Given** cards de quadros diferentes e fases esperando, **When** uma vaga libera, **Then** todos dividem uma única fila do projeto, sem prioridade entre eles.
5. **Given** nenhum runner online, **When** um card entra numa coluna com agentes, **Then** ele fica "Aguardando runner", sem posição, e não "Aguardando vaga".
6. **Given** um card esperando vaga, **When** o usuário move, cancela ou arquiva o card, **Then** ele sai da fila e as posições dos demais são atualizadas.
7. **Given** uma coluna com auto-avanço e itens esperando vaga, **When** o card termina com sucesso e avança para a coluna seguinte do mesmo quadro, **Then** ele usa a vaga que acabou de liberar e começa a nova coluna na hora, sem ir para o fim da fila; os itens que esperavam continuam na mesma ordem.
8. **Given** uma fase esperando vaga, **When** o usuário tenta rodá-la de novo, **Then** recebe um aviso de que a fase já está esperando vaga.

---

### User Story 4 - Comando de setup da cópia de trabalho (Priority: P2)

Como responsável pelo projeto, quero configurar um comando que prepara cada cópia nova (por exemplo, instalar dependências ou copiar um arquivo de ambiente). Assim os agentes começam numa cópia pronta para compilar e testar.

**Why this priority**: Sem o setup, cada cópia nasce sem dependências, e os agentes que rodam testes falham. Quem não precisa de setup consegue usar a feature sem ele.

**Independent Test**: Configurar um setup que falha e ver o card ficar com falha, com o log do setup e sem rodar agentes. Trocar para um setup que funciona, clicar em *Tentar novamente* e ver o setup rodar e os agentes executarem.

**Acceptance Scenarios**:

1. **Given** um comando de setup configurado, **When** a cópia de um card ou de uma entrega é criada, **Then** o setup roda dentro dela antes dos agentes, e a saída aparece em tempo real no log.
2. **Given** um setup que termina com erro, **When** o job roda, **Then** o job falha com o log do setup, nenhum agente roda e a cópia fica marcada como não preparada.
3. **Given** uma cópia não preparada, **When** o usuário clica em *Tentar novamente*, **Then** o setup roda de novo antes dos agentes.
4. **Given** uma cópia já preparada, **When** o responsável altera o comando de setup, **Then** o próximo job daquela cópia roda o novo setup antes dos agentes; cópias que já rodaram o comando atual não repetem o setup.
5. **Given** um setup que passa de 30 minutos, **When** o tempo estoura, **Then** o setup é interrompido e o job falha como num setup com erro.
6. **Given** um setup rodando, **When** o usuário cancela o job, **Then** o setup também é interrompido.

---

### User Story 5 - Limpeza das cópias no fim do ciclo (Priority: P3)

Como quem opera o Local Runner, quero que as cópias de trabalho sejam removidas quando não servem mais. Assim o disco não enche de cópias de cards e entregas encerrados.

**Why this priority**: O acúmulo é gradual e não impede o uso no começo, mas com o tempo cada card ativo guarda uma cópia inteira do repositório.

**Independent Test**: Arquivar um card que chegou em produção e arquivar uma entrega: as cópias somem do disco e o branch local continua existindo. Com o runner desligado, arquivar um card e ligar o runner: a cópia do card é removida assim que ele conecta.

**Acceptance Scenarios**:

1. **Given** um card com cópia de trabalho, **When** ele é arquivado (ao chegar em produção ou junto com a entrega) ou excluído, **Then** a cópia é removida do disco e o branch local é mantido.
2. **Given** uma entrega com cópia de trabalho, **When** ela é arquivada ou excluída, **Then** a cópia da entrega e as dos cards dela são removidas.
3. **Given** um job rodando numa cópia, **When** chega o pedido de remoção dessa cópia, **Then** a remoção espera o job terminar.
4. **Given** cards arquivados ou excluídos enquanto o runner estava desligado, **When** o runner conecta, **Then** as cópias de cards e entregas que não estão mais ativos são removidas, sem tocar nas cópias com job rodando nem na cópia do Discover.
5. **Given** um job cancelado ou um agente parado, **When** o cancelamento acontece, **Then** a cópia do card é mantida, para que *Tentar novamente* continue de onde parou.
6. **Given** um pedido de remoção de uma cópia que não existe nesse runner, **When** ele chega, **Then** nada acontece.

---

### Edge Cases

- **Card em outro runner**: se um card roda num runner diferente do anterior, a cópia é recriada a partir do branch, usando a versão já enviada ao repositório remoto quando ela existir. O que não foi commitado e enviado no runner anterior não é transferido.
- **Branch em outra cópia do usuário**: se o branch do card estiver em checkout numa cópia de trabalho do próprio usuário (fora do runner), o job falha com uma mensagem que cita o caminho dessa cópia.
- **Conflito ao atualizar a cópia da entrega**: se a atualização para a versão mais recente do branch base conflitar com arquivos já gerados, a fase roda na versão atual da cópia e o conflito fica registrado como aviso no log.
- **Todos os runners caem com itens esperando vaga**: os itens continuam "Aguardando vaga" e são despachados, junto com os "Aguardando runner", quando um runner conecta.
- **Dois jobs terminam quase ao mesmo tempo**: o mesmo item da fila nunca é despachado duas vezes, e o limite nunca é ultrapassado.
- **Runner desatualizado**: um runner que não suporta cópias isoladas é recusado ao conectar, com a mensagem de runner desatualizado que já existe, em vez de rodar jobs no clone do usuário.
- **Arquivar ou excluir entrega com item esperando vaga**: um card ou uma fase esperando vaga conta como trabalho ativo e bloqueia o arquivamento e a exclusão da entrega, como um item rodando.
- **Retry de item esperando vaga**: *Tentar novamente* não vale para um card que está esperando vaga, porque ele já vai rodar sozinho.
- **Pipeline alterado durante a espera**: uma fase que esperou vaga roda com o pipeline e os conteúdos aprovados no momento do despacho, e não no momento em que entrou na fila.
- **Quadro ou coluna alterados durante a espera**: um card que esperou vaga roda com os agentes, o handoff e as configurações que a coluna dele tem no momento do despacho.

## Requirements *(mandatory)*

### Functional Requirements

**Cópias de trabalho (US1)**

- **FR-001**: O runner MUST executar cada job de card numa cópia de trabalho exclusiva do card, com o branch do card em checkout, e reaproveitar essa cópia em todas as colunas por onde o card passa, em qualquer quadro do projeto.
- **FR-002**: O runner MUST criar o branch do card, quando ele não existir, a partir da versão remota do branch do card, se ela existir; senão, a partir da versão remota do branch base; senão, do branch base local; senão, da versão atual do clone.
- **FR-003**: O runner MUST executar os jobs de fase numa cópia de trabalho exclusiva da entrega, posicionada na versão mais recente do branch base e atualizada antes de cada fase, mantendo os arquivos gerados pelas fases anteriores.
- **FR-004**: Tudo que um job faz no repositório (execução dos agentes, garantia do pull request, leitura do commit final, proteção que desfaz alterações de agentes somente leitura) MUST acontecer na cópia do job.
- **FR-005**: Nenhum job de card ou de fase MUST alterar o branch ou os arquivos do clone indicado pelo usuário, que passa a servir só de origem. A única exceção é o desanexo automático da FR-007.
- **FR-006**: O runner MUST recriar sem intervenção do usuário uma cópia que sumiu do disco ou ficou com registro órfão.
- **FR-007**: Quando o branch do card estiver em checkout no clone do usuário, o runner MUST desanexar o clone do branch e registrar isso no log do card, se o clone não tiver mudanças pendentes; com mudanças pendentes, o job MUST falhar antes dos agentes, com uma mensagem que explica o motivo e o que fazer.
- **FR-008**: Quando o branch do card estiver em checkout em outra cópia de trabalho do usuário, o job MUST falhar antes dos agentes, com uma mensagem que cita o caminho dessa cópia.
- **FR-009**: Falhas ao preparar a cópia MUST encerrar o job como falho, com o motivo legível no card, sem iniciar nenhum agente.
- **FR-010**: O comportamento dos quadros e das colunas (026) e do handoff entre colunas (027) MUST continuar o mesmo com os jobs isolados: agentes da coluna do quadro do card, instrução e validação do handoff produzido, entrega do handoff consumido ao primeiro agente e auto-avanço para a próxima coluna do mesmo quadro.
- **FR-011**: O Discover MUST continuar como está: com sua própria cópia de leitura, fora do limite de paralelismo e sem fila.

**Paralelismo (US2)**

- **FR-012**: O projeto MUST ter um limite de jobs simultâneos por runner, inteiro de 1 a 8, com valor padrão 2, editável na tela de configurações do projeto, na API e no MCP.
- **FR-013**: O sistema MUST recusar com erro de validação qualquer limite fora da faixa de 1 a 8, ou vazio.
- **FR-014**: O runner MUST receber o limite do projeto ao conectar e sempre que o valor mudar, e passar a respeitá-lo sem ser reiniciado.
- **FR-015**: O limite MUST valer por runner e contar só jobs de card e de fase. Com vários runners online, o sistema MUST despachar para um runner que tenha vaga, preferindo o menos ocupado.
- **FR-016**: Ao reduzir o limite, os jobs em andamento MUST terminar normalmente, e nenhum job novo MUST começar até haver vaga dentro do novo limite.
- **FR-017**: O sistema MUST recusar, ao conectar, runners que não suportam cópias isoladas, com a mensagem de runner desatualizado que já existe.

**Fila (US3)**

- **FR-018**: Cards e fases MUST ter um novo status "Aguardando vaga", usado quando há runner online mas nenhuma vaga livre. "Aguardando runner" MUST continuar valendo só para quando não há nenhum runner online.
- **FR-019**: Sem vaga, mandar rodar uma fase MUST colocá-la em "Aguardando vaga" em vez de dar erro. Sem nenhum runner online, o comportamento atual continua (erro de sem runner).
- **FR-020**: Os itens esperando vaga MUST formar uma única fila por projeto, com cards de todos os quadros e fases juntos, ordenada pelo momento em que cada item entrou na espera. Um item novo disparado enquanto há itens esperando MUST entrar no fim da fila. A única exceção é o card que avança por auto-avanço, que MUST usar a vaga que ele mesmo acabou de liberar.
- **FR-021**: O sistema MUST despachar os itens da fila, em ordem, enquanto houver vaga, quando um job de card ou de fase termina, quando um runner conecta e quando o limite aumenta. Ao conectar um runner, os itens "Aguardando runner" entram no mesmo despacho, na mesma ordem.
- **FR-022**: O sistema MUST garantir que nenhum item seja despachado duas vezes e que o limite nunca seja ultrapassado, mesmo com eventos simultâneos.
- **FR-023**: O despacho de um item que esperou vaga MUST usar a configuração do momento do despacho: agentes, handoff e auto-avanço da coluna do card; pipeline e conteúdos aprovados da fase.
- **FR-024**: A interface MUST mostrar "Aguardando vaga (Nº)" nos cards de qualquer quadro e "Aguardando vaga — posição N na fila" nas fases, com uma explicação ao passar o mouse, e atualizar as posições em tempo real.
- **FR-025**: Mover, cancelar ou arquivar um card que espera vaga MUST tirá-lo da fila. Retry e reinício de agente MUST seguir as regras normais de despacho e podem entrar na fila.
- **FR-026**: *Tentar novamente* MUST ficar indisponível para um card que espera vaga, e mandar rodar de novo uma fase que espera vaga MUST resultar num aviso de que ela já está na fila.
- **FR-027**: Um card ou uma fase esperando vaga MUST contar como trabalho ativo da entrega, bloqueando o arquivamento e a exclusão da entrega como um item rodando.
- **FR-028**: Uma fase esperando vaga MUST ficar com o editor bloqueado e o botão de executar agentes indisponível, como quando está rodando.
- **FR-029**: A fila e as posições MUST poder ser consultadas pela API, e o status "Aguardando vaga" MUST ser explicado nas instruções do MCP.

**Comando de setup (US4)**

- **FR-030**: O projeto MUST ter um campo opcional "Comando de setup da cópia de trabalho", editável nas configurações do projeto, na API e no MCP, com até 2.000 caracteres; em branco equivale a não ter setup.
- **FR-031**: O runner MUST executar o setup dentro da cópia, depois de criá-la ou atualizá-la e antes dos agentes, ocupando a vaga do job, com a saída transmitida em tempo real para o log do card ou da fase.
- **FR-032**: O setup MUST ter acesso ao caminho da cópia e ao caminho do clone de origem, para permitir, por exemplo, copiar um arquivo de ambiente do clone.
- **FR-033**: Um setup que termina com erro ou passa de 30 minutos MUST fazer o job falhar, sem rodar agentes, e marcar a cópia como não preparada. Nenhum agente MUST rodar numa cópia não preparada.
- **FR-034**: O runner MUST rodar o setup de novo no próximo job quando a cópia estiver marcada como não preparada ou quando o comando de setup tiver mudado desde a última execução bem-sucedida, e MUST pular o setup quando a cópia já estiver preparada com o comando atual.
- **FR-035**: Cancelar o job MUST interromper o setup em andamento.

**Limpeza (US5)**

- **FR-036**: O sistema MUST pedir ao runner a remoção da cópia de um card quando o card for arquivado (ao chegar em produção ou junto com a entrega) ou excluído, e a remoção da cópia de uma entrega, e das cópias dos cards dela, quando a entrega for arquivada ou excluída.
- **FR-037**: O sistema MUST manter a cópia do card quando um job é cancelado ou um agente é parado.
- **FR-038**: Ao remover uma cópia, o runner MUST manter o branch local, esperar o fim de um job em andamento nela e não fazer nada se a cópia não existir.
- **FR-039**: Ao conectar, o runner MUST receber a lista de cards e entregas ativos do projeto e remover as cópias que não estão nela, sem tocar em cópias com job rodando nem na cópia do Discover.
- **FR-040**: Ao subir, o runner MUST limpar registros de cópias que não existem mais no disco.
- **FR-041**: O runner MUST registrar no log de cada job o caminho da cópia usada.

### Key Entities

- **Cópia de trabalho de card**: cópia exclusiva de um card num runner, no branch do card, reaproveitada em todas as colunas. Pertence a um projeto e a um card; existe enquanto o card está ativo.
- **Cópia de trabalho de entrega**: cópia exclusiva de uma entrega num runner, na versão mais recente do branch base, usada pelas fases. Pertence a um projeto e a uma entrega.
- **Estado de preparo da cópia**: informação local do runner sobre cada cópia (preparada ou não, e qual comando de setup rodou com sucesso). Fica fora da cópia e some junto com ela.
- **Configuração de execução do projeto**: limite de jobs simultâneos por runner (1 a 8, padrão 2) e comando de setup opcional.
- **Item da fila de vagas**: card ou fase em "Aguardando vaga", com o momento de entrada na fila; a posição é calculada pela ordem de entrada entre os itens esperando do projeto.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% das execuções de cards e fases, o branch e os arquivos do clone do usuário ficam iguais antes e depois, salvo o desanexo automático registrado no log.
- **SC-002**: Com limite N, até N jobs do projeto rodam ao mesmo tempo em cada runner online. Com limite 2 e dois runners, quatro jobs rodam juntos.
- **SC-003**: Quando uma vaga libera, o próximo item da fila começa em até 5 segundos, sem ação do usuário.
- **SC-004**: Uma mudança de limite passa a valer nos runners conectados em até 5 segundos, sem reiniciá-los.
- **SC-005**: Um turno de Discover começa na hora mesmo com todas as vagas ocupadas.
- **SC-006**: A posição de cada item esperando aparece na tela e se atualiza em até 2 segundos depois de qualquer mudança na fila, sem recarregar a página.
- **SC-007**: Nenhum item da fila é despachado duas vezes, e o limite nunca é ultrapassado, inclusive com vários jobs terminando ao mesmo tempo.
- **SC-008**: Depois de arquivar ou excluir cards e entregas, nenhuma cópia deles sobra no disco do runner, seja ele online no momento ou depois que reconectar.
- **SC-009**: Com um setup que falha, nenhum agente roda; depois de corrigir o comando, um único *Tentar novamente* leva o card a rodar os agentes.
- **SC-010**: Colunas com handoff (027) e cards de quadros não padrão (026) se comportam igual antes e depois da mudança, verificado pelos cenários de aceite dessas features.

## Assumptions

- Esta spec substitui a 025, que não foi implementada nem commitada. As decisões do research da 025 (R1–R8) que respondiam às questões em aberto foram incorporadas aqui como requisitos.
- Cancelar um job não remove a cópia do card, porque um job cancelado ainda pode ser retomado com *Tentar novamente* (research R4 da 025). A remoção acontece só ao arquivar ou excluir o card.
- Cards e fases dividem uma única fila FIFO, sem prioridade para fases. Se for preciso priorizar fases depois, a mudança é localizada na ordem da fila.
- O timeout do setup é fixo em 30 minutos, sem configuração por projeto.
- Runners que não suportam cópias isoladas são recusados, em vez de rodarem com limite 1, porque continuariam alterando o clone do usuário. O runner fica no mesmo repositório e é atualizado junto.
- O backend roda num único processo, então a garantia de não despachar duas vezes vale dentro desse processo.
- Uso de disco (teto ou alerta) fica fora desta entrega. A limpeza no fim do ciclo e na reconexão já limita o crescimento ao número de cards e entregas ativos.
- Fora de escopo: mudanças no Discover; afinidade de card com runner; compartilhar dependências entre cópias; clone dedicado do runner; limite global entre projetos ou entre runners; limpeza automática por tempo sem uso.
- Cada projeto continua tendo um único clone de origem por runner, indicado ao subir o runner.
