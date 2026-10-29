# Feature Specification: Layout em duas colunas na tela de discover

**Feature Branch**: `feature/96f72912-ajuste-de-ui-na-tela-de-discover`

**Created**: 2026-10-29

**Status**: Draft

**Input**: User description: "Ajuste de UI na tela de discover. Hoje, a tela de discover de uma ideia em refinamento apresenta um heading, os botões de ação (fechar ideia e descartar) e o chat, todos em um mesmo fluxo. O chat expande indefinidamente até o fim da página. Os botões de fechar ideia ficam no topo, obrigando o usuário a rolar a página. Sugestão de mudança de UI: a tela ser quebrada em duas colunas. A primeira, maior e compreendendo o chat. A segunda, com um card com os botões de ação que ficam stick na rolagem da tela. Neste card também pode ser exibido o status da ideia, data de criação e data de atualização."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ações da ideia sempre ao alcance durante a conversa (Priority: P1)

Durante o refinamento de uma ideia, a conversa com o agente cresce e a página fica longa. O usuário quer fechar a ideia (gerar o PRD) ou descartá-la sem precisar rolar de volta ao topo. A tela passa a ter duas colunas: à esquerda, maior, o chat; à direita, um card de ações que permanece visível enquanto o usuário rola a conversa.

**Why this priority**: É a dor principal relatada: os botões ficam no topo e somem quando a conversa cresce, obrigando a rolar a página para agir.

**Independent Test**: Abrir uma ideia em refinamento com conversa longa, rolar até a última mensagem e acionar "Fechar ideia" e "Descartar" sem rolar para cima.

**Acceptance Scenarios**:

1. **Given** uma ideia em refinamento com conversa maior que a altura da janela, **When** o usuário rola até o fim da conversa, **Then** o card de ações continua visível na coluna lateral, com "Fechar ideia" e "Descartar" acessíveis.
2. **Given** a tela em largura de desktop, **When** o usuário abre uma ideia, **Then** o chat ocupa a coluna principal (mais larga) e o card de ações ocupa a coluna lateral (mais estreita), lado a lado.
3. **Given** o card visível após rolagem, **When** o usuário aciona "Fechar ideia" ou "Descartar", **Then** o comportamento é o mesmo de hoje (geração do PRD; confirmação antes de descartar) e as mesmas regras de habilitação valem (runner offline, agente respondendo).
4. **Given** uma ideia com PRD já gerado, **When** o usuário vê o card, **Then** a ação "Revisar PRD" aparece no card junto às demais.

---

### User Story 2 - Contexto da ideia no card lateral (Priority: P2)

O usuário quer ver, sem procurar, em que situação está a ideia: o status (em refinamento, fechada, descartada), quando foi criada e quando foi atualizada pela última vez.

**Why this priority**: Dá contexto útil, mas a tela já funciona sem as datas; o ganho principal é o da história 1.

**Independent Test**: Abrir ideias em cada status e verificar que o card mostra status, data de criação e data de última atualização corretos.

**Acceptance Scenarios**:

1. **Given** uma ideia em refinamento, **When** o usuário abre a tela, **Then** o card mostra o status "em refinamento", a data de criação e a data da última atualização.
2. **Given** a ideia recebe uma nova mensagem ou muda de status com a tela aberta, **When** a tela se atualiza, **Then** a data de última atualização e o status no card refletem o novo estado sem recarregar a página.
3. **Given** uma ideia fechada, **When** o usuário abre a tela, **Then** o card mostra o status "fechada", as datas e a ação "Ver Entrega" (quando houver entrega), sem "Fechar ideia" nem "Descartar".
4. **Given** uma ideia descartada, **When** o usuário abre a tela, **Then** o card mostra o status "descartada" e as datas, sem ações de refinamento.

---

### User Story 3 - Uso em telas estreitas (Priority: P3)

Em janelas estreitas (tablet, celular ou janela redimensionada), duas colunas não cabem. O usuário continua conseguindo ler a conversa e usar as ações.

**Why this priority**: O uso principal é em desktop; telas estreitas precisam apenas continuar funcionais.

**Independent Test**: Reduzir a janela abaixo da largura de quebra e verificar que o card e o chat ficam empilhados, sem rolagem horizontal e com todas as ações acessíveis.

**Acceptance Scenarios**:

1. **Given** uma janela estreita, **When** o usuário abre uma ideia, **Then** o card aparece acima do chat em uma única coluna, sem rolagem horizontal.
2. **Given** a janela é redimensionada de larga para estreita (ou vice-versa), **When** a largura cruza o ponto de quebra, **Then** o layout se ajusta sem perder o texto digitado no campo do chat nem o estado da conversa.

---

### Edge Cases

- Conversa curta (menor que a altura da janela): o layout em duas colunas se mantém e o card fica alinhado ao topo da área de conteúdo, sem saltos.
- Título da ideia muito longo: quebra em várias linhas sem empurrar o card nem gerar rolagem horizontal.
- Card mais alto que a janela (por exemplo, com mensagem de erro de descarte): o conteúdo do card continua alcançável; ele não pode ficar cortado sem forma de acesso.
- Diálogo de confirmação de descarte aberto: continua sobreposto à tela inteira, independentemente da coluna onde está o botão.
- Banner "PRD gerado", erros de ação e aviso de somente leitura continuam visíveis e associados ao chat.
- Ideia que nunca foi atualizada após a criação: as duas datas podem coincidir; ambas são exibidas.
- Carregamento, ideia não encontrada e erro de carregamento mantêm as mensagens atuais.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A tela de uma ideia MUST ser dividida em duas colunas em larguras de desktop: uma coluna principal com a conversa (mensagens, indicador de "pensando", banners, erros e campo de envio) e uma coluna lateral, mais estreita, com o card da ideia.
- **FR-002**: A coluna principal MUST ser visivelmente mais larga que a coluna lateral e aproveitar a largura disponível da área de conteúdo.
- **FR-003**: O card lateral MUST permanecer visível (fixo na viewport) enquanto o usuário rola a conversa, em larguras de desktop.
- **FR-004**: O card MUST conter as ações da ideia hoje exibidas no cabeçalho, conforme o status: "Fechar ideia", "Descartar" e "Revisar PRD" (em refinamento, com PRD gerado), e "Ver Entrega" (fechada com entrega).
- **FR-005**: As ações no card MUST manter as regras atuais de habilitação, confirmação e mensagens de erro (por exemplo: "Fechar ideia" desabilitado com runner offline ou agente respondendo; confirmação antes de descartar).
- **FR-006**: O card MUST exibir o status da ideia, a data de criação e a data da última atualização.
- **FR-007**: Status e datas no card MUST se atualizar junto com a ideia (novas mensagens, mudança de status) sem recarregar a página.
- **FR-008**: As datas MUST ser exibidas no fuso horário e formato de data/hora já usados no restante do app.
- **FR-009**: O título da ideia e o link de volta para a lista de ideias MUST continuar visíveis no topo da tela.
- **FR-010**: Os botões de ação MUST deixar de aparecer no cabeçalho do topo, existindo em um único lugar (o card), para evitar duplicidade.
- **FR-011**: Abaixo de um ponto de quebra de largura, o layout MUST passar a uma única coluna, com o card acima do chat, sem rolagem horizontal e sem perder estado da conversa ou do campo de texto.
- **FR-012**: Em ideias fechadas ou descartadas, o card MUST mostrar status e datas, sem ações de refinamento; o aviso de somente leitura continua na coluna do chat.

### Key Entities

- **Ideia**: já existente. Atributos exibidos no card: título (no topo), status (em refinamento, fechada, descartada), data de criação, data de última atualização, existência de PRD rascunho e de entrega vinculada. Nenhum dado novo é criado.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em uma conversa de qualquer tamanho, em desktop, o usuário aciona "Fechar ideia" ou "Descartar" com 0 rolagens até o topo da página.
- **SC-002**: Em 100% dos status de ideia (em refinamento, fechada, descartada), o card mostra status, data de criação e data de última atualização corretos.
- **SC-003**: Após uma nova mensagem, a data de última atualização no card reflete a mudança em até o mesmo tempo em que a mensagem aparece no chat.
- **SC-004**: Em larguras de 360 px a 1920 px, a tela não apresenta rolagem horizontal e todas as ações continuam acessíveis.
- **SC-005**: Nenhuma regressão nas ações existentes: fechar, descartar, revisar PRD, ver entrega, responder perguntas, reenviar e cancelar continuam funcionando como antes.

## Assumptions

- A rolagem continua sendo a da página (não há rolagem interna no chat); o card fica fixo na coluna lateral durante essa rolagem. Manter o campo de envio fixo no rodapé fica fora do escopo.
- O ponto de quebra para uma coluna segue o padrão responsivo já usado no app; na ausência de um, adota-se uma largura de tablet.
- A largura máxima atual da página de ideia (estreita, de coluna única) é revista para acomodar as duas colunas.
- Status e datas já existem nos dados da ideia retornados hoje; nenhuma mudança de backend ou de API é necessária.
- O badge de status existente é reaproveitado no card.
- A data de última atualização é a da própria ideia, conforme já registrada pelo sistema.
- A tela de revisão do PRD e a lista de ideias não mudam nesta entrega.
