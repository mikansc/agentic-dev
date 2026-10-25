# Feature Specification: Descrição do Projeto no Header

**Feature Branch**: `008-header-project-description`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Ajuste no header: Esta entrega remove o link do repositório e substitui pela descrição do projeto no header das páginas do sistema."

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Ver a descrição do projeto no header (Priority: P1)

Como membro do time, ao abrir qualquer página de um projeto (Kanban, Entregas, Pipelines, Configurações etc.), quero ver logo abaixo do nome do projeto a sua descrição, em vez da URL do repositório, para entender rapidamente do que se trata o projeto em que estou trabalhando.

**Why this priority**: É o objetivo central da entrega. A URL do repositório é informação técnica de pouco valor no topo de toda página; a descrição comunica o propósito do projeto.

**Independent Test**: Em um projeto com descrição cadastrada, navegar por todas as páginas do projeto e verificar que o header mostra o nome e a descrição do projeto, e que nenhum link para o repositório aparece no header.

**Acceptance Scenarios**:

1. **Given** um projeto com a descrição "Plataforma de orquestração de agentes", **When** o usuário abre qualquer página desse projeto, **Then** o header exibe o nome do projeto e, abaixo dele, o texto "Plataforma de orquestração de agentes".
2. **Given** um projeto com URL de repositório cadastrada, **When** o usuário abre qualquer página desse projeto, **Then** o header não exibe a URL do repositório nem um link para ele.
3. **Given** o usuário está vendo uma página do projeto, **When** a descrição do projeto é alterada na página de Configurações e salva, **Then** o header passa a exibir a nova descrição sem que o usuário precise recarregar a página.

---

### User Story 2 - Projeto sem descrição (Priority: P2)

Como membro do time, ao abrir um projeto que não tem descrição cadastrada, quero que o header continue limpo e legível, mostrando apenas o nome do projeto.

**Why this priority**: A descrição é opcional; muitos projetos existentes não a têm. O header não pode ficar quebrado ou com espaço vazio estranho nesses casos.

**Independent Test**: Abrir um projeto sem descrição e verificar que o header mostra apenas o nome, sem texto de placeholder, espaço reservado vazio ou link de repositório.

**Acceptance Scenarios**:

1. **Given** um projeto sem descrição, **When** o usuário abre qualquer página desse projeto, **Then** o header exibe apenas o nome do projeto, sem linha vazia nem texto substituto.
2. **Given** um projeto sem descrição, **When** o usuário cadastra uma descrição em Configurações e salva, **Then** a descrição passa a aparecer no header.

---

### Edge Cases

- Descrição muito longa: o texto quebra em várias linhas dentro da largura do header, sem sair da tela nem sobrepor outros elementos.
- Descrição com quebras de linha ou espaços extras: é exibida como texto simples, sem interpretar marcação nem executar conteúdo (sem HTML/links ativos).
- Descrição removida (apagada) em Configurações: o header volta a mostrar apenas o nome do projeto.
- Projeto carregando ou não encontrado: o comportamento atual (mensagem de carregamento / página de projeto não encontrado) não muda.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: O header das páginas de projeto MUST deixar de exibir a URL do repositório e o link para o repositório.
- **FR-002**: O header das páginas de projeto MUST exibir a descrição do projeto logo abaixo do nome do projeto, quando houver descrição cadastrada.
- **FR-003**: Quando o projeto não tiver descrição, o header MUST exibir apenas o nome do projeto, sem placeholder nem espaço vazio reservado.
- **FR-004**: A descrição no header MUST ser exibida como texto simples, preservando o conteúdo cadastrado sem interpretá-lo como marcação.
- **FR-005**: O header MUST refletir alterações na descrição do projeto assim que forem salvas, sem exigir recarregar a página.
- **FR-006**: A mudança MUST valer para todas as páginas que compartilham o header do projeto.
- **FR-007**: A URL do repositório MUST continuar acessível na página de Configurações do projeto (comportamento atual mantido).

### Key Entities

- **Projeto**: já possui nome, URL do repositório e uma descrição opcional (texto livre). Nenhum atributo novo é necessário.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% das páginas de projeto, o header não exibe a URL nem link do repositório.
- **SC-002**: Em 100% das páginas de projeto com descrição cadastrada, a descrição aparece no header abaixo do nome.
- **SC-003**: Após salvar uma nova descrição, ela aparece no header em até 2 segundos, sem recarregar a página.
- **SC-004**: Projetos sem descrição exibem um header contendo apenas o nome, sem elementos vazios visíveis.

## Assumptions

- "Header das páginas do sistema" refere-se ao cabeçalho compartilhado pelas páginas de um projeto (nome do projeto no topo); a barra de navegação global e a barra lateral não mudam.
- A descrição do projeto já existe como campo opcional e já é editável em Configurações; esta entrega não altera o cadastro nem a edição da descrição.
- A URL do repositório continua sendo usada e exibida em outros lugares (Configurações, setup do runner, lista de projetos); só o header muda.
- Descrições longas são exibidas por completo com quebra de linha; não há truncamento.
