# Feature Specification: Texto de contexto na página do Board

**Feature Branch**: `feature/71d91131-alinhar-o-bot-o-novo-card-com-descri-o`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Alinhar o botão '+ Novo Card' com descrição. Hoje, o botão '+ Novo card' aparece alinhado à direita na rota /board. Como não há nenhum texto à esquerda, o botão é exibido isoladamente, e fica parecendo que ele está desalinhado na tela com o título e descrição do projeto (que aparecem no header da página). Criar um texto contextualizando a página de board."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Entender a página do Board ao abri-la (Priority: P1)

Ao abrir a página do Board de um projeto, o usuário vê, acima das colunas do Kanban, um texto curto explicando o que é a página (o quadro de execução, onde os cards percorrem as colunas e cada mudança de coluna aciona os agentes configurados). O botão "+ Novo card" fica na mesma linha, à direita do texto, e a linha passa a ler como um cabeçalho de seção, não como um botão solto.

**Why this priority**: É o problema descrito no pedido. Hoje o botão aparece sozinho à direita e parece desalinhado em relação ao título e à descrição do projeto no header. O texto ancora o lado esquerdo da linha e ajuda quem ainda não conhece a página.

**Independent Test**: Abrir `/board` de qualquer projeto e verificar que o texto aparece à esquerda, o botão "+ Novo card" aparece à direita na mesma linha, e os dois ficam alinhados verticalmente entre si.

**Acceptance Scenarios**:

1. **Given** um usuário autenticado com um projeto selecionado, **When** ele abre a página do Board, **Then** um texto de contexto aparece acima das colunas, alinhado à esquerda com o conteúdo da página.
2. **Given** a página do Board aberta, **When** o usuário olha a linha acima do Kanban, **Then** o texto fica à esquerda e o botão "+ Novo card" à direita, na mesma linha e centralizados verticalmente entre si.
3. **Given** a página do Board aberta, **When** o usuário clica em "+ Novo card", **Then** o diálogo de criação de card abre exatamente como hoje.

---

### User Story 2 - Layout legível em telas estreitas (Priority: P2)

Em larguras menores (janela reduzida, notebook pequeno), o texto e o botão continuam legíveis: o texto quebra em várias linhas ou o botão desce para baixo do texto, sem sobreposição nem corte.

**Why this priority**: Evita regressão visual. O alinhamento principal (P1) vale para desktop, mas a página não pode quebrar em telas estreitas.

**Independent Test**: Reduzir a largura da janela com o Board aberto e confirmar que texto e botão nunca se sobrepõem nem ficam cortados.

**Acceptance Scenarios**:

1. **Given** a página do Board numa janela estreita, **When** o espaço horizontal não comporta texto e botão lado a lado, **Then** o texto quebra linha ou o botão passa para baixo do texto, e ambos continuam totalmente visíveis e clicáveis.

---

### Edge Cases

- Board sem nenhum card: o texto de contexto e o botão continuam aparecendo da mesma forma.
- Projeto sem descrição no header: o texto de contexto do Board continua aparecendo, porque não depende dos dados do projeto.
- Leitores de tela: o texto é lido como conteúdo comum da página, antes do botão, e não substitui o título da página.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A página do Board MUST exibir, acima das colunas do Kanban, um texto curto (uma ou duas frases) explicando o propósito da página.
- **FR-002**: O texto MUST explicar, em português e em linguagem simples, que o Board é onde os cards do projeto são executados, que cada coluna representa uma etapa e que mover um card de coluna aciona os agentes daquela coluna.
- **FR-003**: O texto MUST ficar à esquerda e o botão "+ Novo card" à direita, na mesma linha, centralizados verticalmente entre si.
- **FR-004**: A borda esquerda do texto MUST ficar alinhada com a borda esquerda do conteúdo da página (as colunas do Kanban) e, por consequência, com o título e a descrição do projeto no header.
- **FR-005**: O texto MUST usar o estilo visual de texto secundário já usado na aplicação (por exemplo, o mesmo tom da descrição do projeto no header), sem competir visualmente com o título do projeto.
- **FR-006**: Em larguras que não comportam texto e botão lado a lado, o layout MUST se ajustar sem sobreposição nem corte de conteúdo.
- **FR-007**: O comportamento do botão "+ Novo card" (abrir o diálogo de criação de card) MUST continuar o mesmo.
- **FR-008**: O texto MUST ser fixo (igual para todos os projetos) e MUST NOT depender de dados do projeto.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% dos carregamentos da página do Board, o texto de contexto e o botão "+ Novo card" aparecem na mesma linha em larguras de desktop (≥ 1024px).
- **SC-002**: A borda esquerda do texto de contexto fica alinhada com a borda esquerda das colunas do Kanban, com diferença de 0px.
- **SC-003**: Um usuário que nunca viu a página consegue descrever, depois de ler só o texto de contexto, para que serve o Board (executar cards em colunas que acionam agentes).
- **SC-004**: Nenhuma largura de janela entre 360px e 1920px produz sobreposição ou corte do texto ou do botão.
- **SC-005**: Os testes existentes da página do Board continuam passando, e o fluxo de criar card pelo botão continua igual.

## Assumptions

- O texto é fixo, escrito em português (pt-BR) como o resto da interface, e não é configurável por projeto nem por usuário.
- Texto sugerido (o redator pode ajustar, mantendo o sentido): "Acompanhe a execução dos cards do projeto. Cada coluna é uma etapa: ao mover um card, os agentes daquela coluna entram em ação."
- O título e a descrição do projeto continuam no header global; esta feature não muda o header.
- Nenhuma outra página (Entregas, Pipelines, Agentes etc.) faz parte do escopo. Padronizar textos de contexto nessas páginas fica para uma feature futura.
- Não há mudança de dados, de backend nem de permissões; a mudança é só de apresentação na página do Board.
