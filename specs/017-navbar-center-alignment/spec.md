# Feature Specification: Ajustes nos elementos da Navbar

**Feature Branch**: `feature/1cb5008e-ajustes-nos-elementos-da-navbar`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Ajustes nos elementos da Navbar. Na navbar, o seletor de projeto, botão de 'novo projeto' e o status do runner são exibidos alinhados à esquerda. Alinhar este conteúdo ao centro da navbar (manter visual em todas as telas). Aumentar o tamanho do seletor do projeto para 180px (se o texto interno for maior, deve ser exibido concatenado)."

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Controles de projeto centralizados na navbar (Priority: P1)

Ao abrir qualquer página da aplicação, o usuário vê na navbar a marca à esquerda, o menu do usuário (e o indicador de conexão em tempo real) à direita e, no centro, o grupo de controles do projeto: seletor de projeto, botão "Novo projeto" e status do runner. Hoje esse grupo fica colado à marca, à esquerda; passa a ficar centralizado na largura da navbar.

**Why this priority**: É o pedido principal. O grupo de controles do projeto é o foco da navbar e, centralizado, fica visualmente equilibrado entre a marca e o menu do usuário.

**Independent Test**: Abrir qualquer página com um projeto selecionado e verificar que o centro do grupo (seletor + botão + status do runner) coincide com o centro horizontal da navbar, em telas largas e estreitas.

**Acceptance Scenarios**:

1. **Given** um usuário em tela de desktop com um projeto selecionado, **When** a página carrega, **Then** seletor de projeto, botão "Novo projeto" e status do runner aparecem juntos, na mesma ordem de hoje, centralizados horizontalmente na navbar.
2. **Given** um usuário em tela estreita (celular, até 760px), **When** a página carrega, **Then** o grupo continua centralizado na navbar, sem sobrepor a marca nem o menu do usuário.
3. **Given** um usuário sem projeto selecionado (status do runner ausente), **When** a página carrega, **Then** o grupo restante (seletor + botão) continua centralizado.
4. **Given** o indicador de conexão em tempo real alterna entre "Tempo real" e "Reconectando…", **When** o texto muda de tamanho, **Then** o grupo central não se desloca.

---

### User Story 2 - Seletor de projeto com largura fixa e nome truncado (Priority: P2)

O seletor de projeto passa a ter largura de 180px. Nomes de projeto que cabem nessa largura aparecem por completo; nomes maiores aparecem cortados com reticências ("…"), e o nome completo continua acessível ao passar o mouse.

**Why this priority**: Uma largura fixa deixa o grupo central estável (não "pula" ao trocar de projeto) e evita que nomes longos empurrem os demais controles.

**Independent Test**: Selecionar um projeto de nome curto e um de nome longo; verificar que o seletor mede 180px nos dois casos e que o nome longo termina em reticências.

**Acceptance Scenarios**:

1. **Given** um projeto com nome curto (ex.: "API"), **When** ele está selecionado, **Then** o seletor mede 180px de largura e mostra o nome inteiro.
2. **Given** um projeto com nome maior do que cabe em 180px, **When** ele está selecionado, **Then** o nome aparece truncado com reticências, em uma única linha, sem aumentar a largura do seletor.
3. **Given** um nome truncado, **When** o usuário passa o mouse sobre o seletor, **Then** o nome completo do projeto é exibido (dica de ferramenta).
4. **Given** o usuário troca de projeto, **When** o novo nome tem comprimento diferente, **Then** a largura do seletor e a posição do grupo central não mudam.

---

### Edge Cases

- Tela muito estreita (ex.: 320px): o grupo central não pode sobrepor a marca nem o menu do usuário; os elementos que já se reduzem a ícone em telas estreitas (rótulo "Novo projeto", nome da instância, rótulo do indicador de conexão) continuam reduzidos.
- Enquanto a lista de projetos carrega, o seletor já ocupa os 180px, evitando deslocamento do grupo quando o nome aparece.
- Nome da instância (marca) longo: o grupo central continua centralizado e não é sobreposto.
- O menu suspenso do seletor de projeto continua abrindo alinhado ao seletor, sem sair da tela.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A navbar MUST exibir o grupo formado por seletor de projeto, botão "Novo projeto" e status do runner centralizado horizontalmente em relação à largura total da navbar.
- **FR-002**: A marca MUST permanecer à esquerda, e o indicador de conexão em tempo real e o menu do usuário MUST permanecer à direita.
- **FR-003**: A centralização MUST valer em todas as larguras de tela suportadas (desktop, tablet e celular), sem que o grupo central se sobreponha aos elementos das extremidades.
- **FR-004**: A posição do grupo central MUST independer da largura do conteúdo das laterais (nome da instância, texto do indicador de conexão).
- **FR-005**: O seletor de projeto MUST ter largura de 180px em todas as larguras de tela.
- **FR-006**: Quando o nome do projeto não couber em 180px, o seletor MUST exibi-lo em uma única linha, truncado com reticências.
- **FR-007**: O seletor MUST exibir o nome completo do projeto como dica ao passar o mouse quando o nome estiver truncado.
- **FR-008**: A ordem e o comportamento dos três controles (abrir lista de projetos, criar projeto, ver status do runner) MUST permanecer inalterados.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em larguras de 320px, 768px, 1280px e 1920px, o centro do grupo de controles do projeto fica a no máximo 2px do centro horizontal da navbar.
- **SC-002**: Em 100% das larguras testadas, nenhum elemento da navbar se sobrepõe a outro.
- **SC-003**: O seletor de projeto mede 180px para qualquer nome de projeto, inclusive nomes com 100+ caracteres.
- **SC-004**: Trocar de projeto ou alternar o estado de conexão não desloca o grupo central (deslocamento de 0px).

## Assumptions

- "Concatenado" no pedido significa truncado com reticências ("…") no final do nome.
- 180px é a largura fixa do seletor (não apenas máxima) em todas as telas, inclusive no celular; hoje o limite no celular é 160px.
- "Centro da navbar" é o centro da largura total da barra, não o centro do espaço entre marca e menu do usuário.
- O indicador "Tempo real/Reconectando…" faz parte da área direita, não do grupo central.
- A dica de ferramenta com o nome completo pode ser a nativa do navegador.
- Nenhuma mudança de dados ou de backend é necessária; a alteração é apenas visual no frontend.
