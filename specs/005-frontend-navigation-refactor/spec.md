# Feature Specification: Refatoração da Navegação do Frontend

**Feature Branch**: `005-frontend-navigation-refactor`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Refatorar o frontend e expandir as funcionalidades existentes. Gestão de projetos: criar uma navbar superior; criar um seletor de projeto; exibir os últimos 5 projetos acessados e um botão de 'visualizar todos' dentro do dropdown do seletor de projeto. Ao clicar em 'visualizar todos', abrir uma modal com a lista de todos os projetos em uma tabela; exibir um campo de busca por nome; exibir, ao lado do campo de busca, um botão de criação de novo projeto. Ao lado do seletor de projeto, exibir um botão de criação de novo projeto. Ao lado do botão, exibir o status do runner do projeto; esse status deve ser em formato de botão; clicar no botão de status leva à página de configuração do runner. Ao clicar em qualquer um dos botões de criação de projeto, abrir a modal de criação de projeto (já existente). As abas do projeto devem ser exibidas na sidebar (com exceção da aba de configuração do runner, que será acessível pela navbar superior). A sidebar passa a ser colapsável; o conteúdo da página expande quando a sidebar está fechada; ao fechar a sidebar, os botões laterais passam a exibir somente o ícone e um tooltip no mouseover (usar o tooltip padrão do HTML). Cada aba passa a ser uma página. Na página de Entregas, os botões 'ativas' e 'arquivo' passam a ser abas. Na página de Pipelines, as seções 'Fases da entrega' e 'Colunas do Kanban' passam a ser abas."

---

## Contexto atual

Hoje a interface tem uma sidebar fixa com a lista completa de projetos e um botão "Novo projeto". A área principal mostra o cabeçalho do projeto selecionado (nome, repositório, indicador de runner online/offline e indicador de conexão em tempo real) e uma barra de abas — Kanban, Entregas, Pipelines, Agentes, Runner — que troca o conteúdo sem mudar o endereço da página. Recarregar a página sempre volta para o primeiro projeto e a aba Kanban. Na aba Entregas há dois botões, "Ativas" e "Arquivo", que alternam a lista; na aba Pipelines as seções "Fases da entrega" e "Colunas do Kanban" aparecem empilhadas na mesma tela, com um único botão "Salvar pipeline".

Esta feature reorganiza essa navegação sem alterar as regras de negócio de entregas, cards, pipelines, agentes ou runner.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Trocar de projeto pela navbar superior (Priority: P1)

Como desenvolvedor que trabalha em vários projetos, quero uma navbar superior com um seletor de projeto que mostre os projetos que acessei por último, para alternar rapidamente entre eles sem procurar numa lista longa.

**Why this priority**: É a base estrutural da nova navegação: sem a navbar e o seletor, a lista de projetos não pode sair da sidebar e a sidebar não pode passar a conter as seções do projeto. Também resolve a dor principal de quem tem muitos projetos.

**Independent Test**: Com 8 projetos cadastrados, acessar 6 deles em sequência e abrir o seletor: devem aparecer exatamente os 5 últimos acessados, do mais recente para o mais antigo, e o botão "Visualizar todos". Escolher um deles troca o projeto exibido.

**Acceptance Scenarios**:

1. **Given** o usuário em qualquer página de um projeto, **When** olha para o topo da tela, **Then** vê uma navbar com o nome do produto, o seletor de projeto mostrando o projeto atual, um botão de criação de projeto ao lado do seletor e, ao lado desse botão, o botão de status do runner do projeto atual.
2. **Given** o usuário já acessou 6 projetos diferentes, **When** abre o seletor de projeto, **Then** o dropdown lista os 5 projetos acessados mais recentemente, ordenados do mais recente para o mais antigo, seguidos do botão "Visualizar todos".
3. **Given** o dropdown do seletor aberto, **When** o usuário escolhe um projeto da lista, **Then** o dropdown fecha, o projeto escolhido passa a ser o atual, a mesma seção (Kanban, Entregas etc.) é exibida para o novo projeto, e esse projeto passa para o topo da lista de recentes.
4. **Given** o usuário acessou menos de 5 projetos (ou existem menos de 5 projetos), **When** abre o seletor, **Then** vê apenas os projetos acessados até então, sem espaços vazios, e o botão "Visualizar todos".
5. **Given** o dropdown aberto, **When** o usuário pressiona Esc ou clica fora dele, **Then** o dropdown fecha sem trocar de projeto.

---

### User Story 2 - Navegar pelas seções do projeto na sidebar colapsável (Priority: P1)

Como usuário, quero que as seções do projeto (Kanban, Entregas, Pipelines, Agentes) fiquem na sidebar e que cada uma seja uma página própria, com endereço próprio, para que eu possa recarregar, compartilhar um link ou usar o voltar/avançar do navegador e cair exatamente onde estava; e quero poder recolher a sidebar para ganhar espaço, principalmente no Kanban.

**Why this priority**: Junto com a navbar, é o núcleo da refatoração. Páginas endereçáveis eliminam a perda de contexto ao recarregar, e a sidebar recolhível devolve espaço horizontal para o Kanban e as entregas.

**Independent Test**: Abrir a página de Pipelines de um projeto, copiar o endereço, abrir em outra aba do navegador e verificar que a mesma página do mesmo projeto aparece; recolher a sidebar e verificar que o conteúdo ocupa a largura liberada e que cada item mostra só o ícone, com o nome da seção aparecendo ao passar o mouse.

**Acceptance Scenarios**:

1. **Given** um projeto aberto, **When** o usuário olha para a sidebar, **Then** vê os itens Kanban, Entregas, Pipelines e Agentes, cada um com ícone e nome, com o item da página atual destacado; não há item de Runner na sidebar.
2. **Given** a sidebar, **When** o usuário clica em um item, **Then** a página correspondente é exibida e o endereço do navegador muda para um endereço próprio daquela página daquele projeto.
3. **Given** o usuário na página de Entregas de um projeto, **When** recarrega o navegador ou abre o mesmo endereço em outra aba, **Then** vê a página de Entregas do mesmo projeto.
4. **Given** o usuário navegou Kanban → Entregas → Pipelines, **When** usa o botão voltar do navegador, **Then** volta para Entregas, e depois para Kanban.
5. **Given** a sidebar expandida, **When** o usuário aciona o controle de recolher, **Then** a sidebar fica estreita, cada item mostra apenas o ícone, o conteúdo da página se expande para ocupar o espaço liberado, e ao passar o mouse sobre um item aparece o tooltip nativo do navegador com o nome da seção.
6. **Given** a sidebar recolhida, **When** o usuário aciona o controle de expandir, **Then** os itens voltam a mostrar ícone e nome e o conteúdo volta à largura anterior.
7. **Given** o usuário recolheu a sidebar, **When** recarrega a página ou troca de projeto, **Then** a sidebar continua recolhida.

---

### User Story 3 - Ver o status do runner e chegar à configuração dele pela navbar (Priority: P2)

Como desenvolvedor, quero ver na navbar se o runner do projeto atual está online e, ao clicar nesse status, ir direto para a página de configuração do runner, para diagnosticar rapidamente por que meus cards não estão rodando.

**Why this priority**: O status do runner já existe; o ganho é deixá-lo sempre visível e transformá-lo no único ponto de entrada para a configuração do runner, que sai da barra de seções.

**Independent Test**: Com o runner desconectado, verificar que o botão na navbar indica "offline"; clicar nele e verificar que abre a página de configuração do runner do projeto; conectar o runner e verificar que o botão passa a indicar "online" sem recarregar a página.

**Acceptance Scenarios**:

1. **Given** um projeto cujo runner está conectado, **When** o usuário olha para a navbar, **Then** o botão de status indica "Runner online" com destaque visual de sucesso.
2. **Given** um projeto cujo runner está desconectado, **When** o usuário olha para a navbar, **Then** o botão de status indica "Runner offline" com destaque visual neutro/de alerta.
3. **Given** o botão de status na navbar, **When** o usuário clica nele, **Then** é levado à página de configuração do runner do projeto atual, que tem endereço próprio.
4. **Given** o usuário em qualquer página do projeto, **When** o runner conecta ou desconecta, **Then** o botão de status na navbar se atualiza em tempo real, sem recarregar a página.
5. **Given** o usuário na página de configuração do runner, **When** olha para a sidebar, **Then** nenhum item da sidebar aparece destacado como página atual.

---

### User Story 4 - Ver todos os projetos, buscar por nome e criar projeto (Priority: P2)

Como usuário com muitos projetos, quero abrir uma lista completa de projetos em uma tabela, filtrar por nome e criar um projeto novo a partir dali ou da navbar, para encontrar projetos que não estão entre os recentes e começar novos sem sair do fluxo.

**Why this priority**: Complementa o seletor de recentes: sem ela, projetos fora dos 5 últimos ficariam inacessíveis. A criação de projeto reaproveita a modal já existente.

**Independent Test**: Com 12 projetos, abrir "Visualizar todos", digitar parte do nome de um projeto, verificar que só os projetos correspondentes aparecem, abrir um deles; depois clicar no botão de criação ao lado da busca e verificar que a modal de criação de projeto existente abre.

**Acceptance Scenarios**:

1. **Given** o dropdown do seletor aberto, **When** o usuário clica em "Visualizar todos", **Then** o dropdown fecha e abre uma modal com uma tabela de todos os projetos, um campo de busca por nome e, ao lado do campo, um botão de criação de projeto.
2. **Given** a modal de todos os projetos, **When** o usuário olha para a tabela, **Then** cada linha mostra pelo menos o nome do projeto, o repositório vinculado e o status do runner, e o projeto atual aparece identificado.
3. **Given** a modal aberta, **When** o usuário digita no campo de busca, **Then** a tabela passa a mostrar apenas os projetos cujo nome contém o texto digitado, sem diferenciar maiúsculas/minúsculas nem acentos, atualizando a cada tecla.
4. **Given** uma busca sem resultados, **When** a tabela fica vazia, **Then** é exibida uma mensagem informando que nenhum projeto corresponde à busca.
5. **Given** a modal aberta, **When** o usuário clica em uma linha da tabela, **Then** a modal fecha, o projeto escolhido passa a ser o atual e entra no topo da lista de recentes.
6. **Given** a navbar ou a modal de todos os projetos, **When** o usuário clica em qualquer um dos botões de criação de projeto, **Then** abre a modal de criação de projeto já existente (a modal de todos os projetos, se aberta, fecha antes).
7. **Given** o usuário criou um projeto com sucesso pela modal de criação, **When** a criação termina, **Then** o novo projeto passa a ser o atual, entra no topo da lista de recentes e o usuário é levado à página de configuração do runner com o token recém-gerado visível, como acontece hoje.

---

### User Story 5 - Abas nas páginas de Entregas e Pipelines (Priority: P3)

Como usuário, quero que "Ativas" e "Arquivo" na página de Entregas, e "Fases da entrega" e "Colunas do Kanban" na página de Pipelines, sejam abas, para ver uma coisa de cada vez numa tela mais limpa.

**Why this priority**: Melhoria de organização dentro de páginas que já funcionam; depende de as páginas existirem, mas não bloqueia nada.

**Independent Test**: Na página de Pipelines, editar um passo na aba "Fases da entrega", trocar para "Colunas do Kanban", voltar e verificar que a edição não salva continua lá e que o salvamento grava as duas abas.

**Acceptance Scenarios**:

1. **Given** a página de Entregas, **When** o usuário a abre, **Then** vê as abas "Ativas" e "Arquivo", com "Ativas" selecionada por padrão e a lista de entregas ativas exibida.
2. **Given** a página de Entregas, **When** o usuário seleciona a aba "Arquivo", **Then** vê a lista de entregas arquivadas e o relatório da entrega selecionada, com o mesmo comportamento de hoje.
3. **Given** a página de Pipelines, **When** o usuário a abre, **Then** vê as abas "Fases da entrega" e "Colunas do Kanban", com "Fases da entrega" selecionada por padrão, e só o conteúdo da aba selecionada é exibido.
4. **Given** alterações não salvas em uma aba de Pipelines, **When** o usuário troca de aba, **Then** as alterações são preservadas, e o botão de salvar continua acessível e grava as alterações das duas abas de uma vez.
5. **Given** o usuário selecionou a aba "Arquivo" (ou "Colunas do Kanban"), **When** recarrega a página ou volta para ela pelo histórico do navegador, **Then** a mesma aba continua selecionada.
6. **Given** as abas dessas páginas, **When** o usuário as navega pelo teclado, **Then** consegue focar e ativar cada aba, e a aba ativa é anunciada como selecionada por tecnologias assistivas.

---

### Edge Cases

- **Nenhum projeto cadastrado**: a navbar mostra o seletor sem projeto atual (com um texto como "Nenhum projeto") e o botão de criação; o botão de status do runner e os itens da sidebar não são exibidos (ou ficam desabilitados); a área principal convida a criar o primeiro projeto.
- **Primeiro acesso, sem histórico de recentes**: o projeto aberto inicialmente é o primeiro da lista de projetos (comportamento atual), e ele entra como o primeiro recente.
- **Endereço de um projeto que não existe mais (ou link inválido)**: o usuário vê uma mensagem de "projeto não encontrado" com acesso ao seletor e à lista de todos os projetos; o projeto inexistente é removido da lista de recentes.
- **Projeto da lista de recentes foi removido por outra pessoa**: ele deixa de aparecer no dropdown na próxima vez que a lista de projetos é atualizada.
- **Endereço de uma seção desconhecida dentro de um projeto válido**: o usuário é levado à página padrão do projeto (Kanban).
- **Abrir a raiz da aplicação sem projeto no endereço**: o usuário é levado ao projeto acessado mais recentemente (ou ao primeiro projeto, sem histórico), na página Kanban.
- **Nome de projeto muito longo**: é truncado com reticências no seletor, no dropdown e na tabela, com o nome completo disponível no tooltip.
- **Card aberto (visualizador de logs) ao trocar de projeto ou de página**: o visualizador fecha, pois pertence ao projeto/página anterior.
- **Alterações não salvas em Pipelines ao sair da página ou trocar de projeto**: comportamento igual ao de hoje (as alterações não salvas são descartadas); a feature não introduz aviso de saída.
- **Telas estreitas (largura de celular)**: a sidebar começa recolhida e a navbar não provoca rolagem horizontal; o seletor e os botões continuam utilizáveis.
- **Conexão em tempo real caída**: o indicador de conexão em tempo real que hoje fica no cabeçalho do projeto continua visível na navbar; o botão de status do runner mostra o último estado conhecido.

## Requirements *(mandatory)*

### Functional Requirements

**Navbar e seletor de projeto**

- **FR-001**: O sistema MUST exibir uma navbar superior fixa em todas as páginas, contendo, nesta ordem: identidade do produto, seletor de projeto, botão de criação de projeto e botão de status do runner do projeto atual.
- **FR-002**: O seletor de projeto MUST exibir o nome do projeto atual e, ao ser acionado, abrir um dropdown com até 5 projetos acessados mais recentemente, do mais recente para o mais antigo, seguido do botão "Visualizar todos".
- **FR-003**: O sistema MUST considerar "acessado" um projeto toda vez que ele se torna o projeto atual (por seletor, tabela, link direto, criação ou carregamento inicial) e MUST mantê-lo no topo da lista de recentes, sem duplicatas.
- **FR-004**: A lista de recentes MUST persistir entre recarregamentos e novas sessões do mesmo usuário no mesmo navegador.
- **FR-005**: A lista de recentes MUST omitir projetos que não existem mais.
- **FR-006**: O dropdown MUST fechar ao selecionar um item, ao pressionar Esc ou ao clicar fora dele, e MUST ser operável por teclado.
- **FR-007**: Ao trocar de projeto, o sistema MUST manter o usuário na mesma seção (Kanban, Entregas, Pipelines, Agentes ou Runner) do novo projeto.

**Modal de todos os projetos**

- **FR-008**: O botão "Visualizar todos" MUST abrir uma modal com uma tabela de todos os projetos, exibindo nome, repositório vinculado e status do runner de cada um, e identificando o projeto atual.
- **FR-009**: A modal MUST oferecer um campo de busca que filtra a tabela por nome do projeto (correspondência parcial, sem diferenciar maiúsculas/minúsculas e acentos) enquanto o usuário digita.
- **FR-010**: A modal MUST exibir uma mensagem quando a busca não retornar projetos.
- **FR-011**: Selecionar uma linha da tabela MUST tornar aquele projeto o atual e fechar a modal.
- **FR-012**: A modal MUST exibir, ao lado do campo de busca, um botão de criação de projeto.

**Criação de projeto**

- **FR-013**: Os dois botões de criação de projeto (navbar e modal de todos os projetos) MUST abrir a modal de criação de projeto já existente, sem alterar os campos ou regras dela.
- **FR-014**: Após uma criação bem-sucedida, o sistema MUST tornar o novo projeto o atual, registrá-lo como recente e levar o usuário à página de configuração do runner exibindo o token recém-gerado, preservando o comportamento atual de exibição única do token.

**Status do runner**

- **FR-015**: O botão de status do runner MUST indicar se o runner do projeto atual está online ou offline, com texto e diferenciação visual (não apenas cor).
- **FR-016**: O botão de status MUST se atualizar em tempo real quando o runner conectar ou desconectar.
- **FR-017**: Clicar no botão de status MUST levar à página de configuração do runner do projeto atual.
- **FR-018**: A configuração do runner MUST ser acessível apenas pela navbar (botão de status), e não pela sidebar.
- **FR-019**: O indicador de conexão em tempo real com o backend, que hoje existe no cabeçalho do projeto, MUST continuar visível na navbar.

**Sidebar**

- **FR-020**: A sidebar MUST listar as seções do projeto — Kanban, Entregas, Pipelines e Agentes — cada uma com ícone e nome, destacando a seção da página atual.
- **FR-021**: A sidebar MUST deixar de exibir a lista de projetos e o botão "Novo projeto".
- **FR-022**: A sidebar MUST ser recolhível e expansível por um controle visível nela; recolhida, cada item MUST exibir somente o ícone, com o nome da seção exibido como tooltip nativo do navegador ao passar o mouse, e o item MUST continuar com nome acessível para leitores de tela.
- **FR-023**: Quando a sidebar é recolhida, o conteúdo da página MUST se expandir para ocupar a largura liberada; quando expandida, MUST voltar à largura anterior.
- **FR-024**: O estado recolhido/expandido da sidebar MUST persistir entre páginas, troca de projeto e recarregamentos no mesmo navegador.
- **FR-025**: Em telas estreitas, a sidebar MUST iniciar recolhida, e a página MUST não ter rolagem horizontal causada pela navbar ou pela sidebar.

**Páginas e endereços**

- **FR-026**: Cada seção do projeto (Kanban, Entregas, Pipelines, Agentes e configuração do runner) MUST ser uma página com endereço próprio que identifica o projeto e a seção.
- **FR-027**: Abrir ou recarregar o endereço de uma página MUST exibir aquela página daquele projeto.
- **FR-028**: A navegação entre páginas e projetos MUST registrar entradas no histórico do navegador, de modo que voltar/avançar percorra as páginas visitadas.
- **FR-029**: Abrir a raiz da aplicação MUST levar ao projeto acessado mais recentemente (ou, sem histórico, ao primeiro projeto), na página Kanban; endereços de seção desconhecida MUST levar à página Kanban do projeto; endereços de projeto inexistente MUST exibir uma mensagem de "projeto não encontrado" com acesso ao seletor e à lista de todos os projetos.
- **FR-030**: O título da aba do navegador MUST refletir o projeto e a página atuais.
- **FR-031**: O cabeçalho do projeto (nome e link do repositório) MUST continuar acessível nas páginas do projeto.

**Abas internas**

- **FR-032**: A página de Entregas MUST apresentar "Ativas" e "Arquivo" como abas, com "Ativas" selecionada por padrão, mantendo o conteúdo e o comportamento atuais de cada lista (incluindo o relatório de entregas arquivadas e a volta para "Ativas" ao desarquivar).
- **FR-033**: A página de Pipelines MUST apresentar "Fases da entrega" e "Colunas do Kanban" como abas, com "Fases da entrega" selecionada por padrão, exibindo apenas o conteúdo da aba selecionada.
- **FR-034**: Na página de Pipelines, alterações não salvas MUST ser preservadas ao trocar de aba, e o botão de salvar MUST ficar visível nas duas abas e gravar as alterações de ambas.
- **FR-035**: A aba selecionada nas páginas de Entregas e Pipelines MUST fazer parte do endereço da página, sobrevivendo a recarregamento e ao histórico do navegador.
- **FR-036**: As abas MUST ser operáveis por teclado e expor qual aba está selecionada para tecnologias assistivas.

**Escopo e regressão**

- **FR-037**: A refatoração MUST preservar todas as funcionalidades existentes das seções (Kanban, entregas, arquivamento e exclusão, pipelines, catálogo de agentes, configuração do runner e visualizador de logs) sem mudanças nas regras de negócio.
- **FR-038**: Atalhos entre seções que existem hoje (por exemplo, ir de Pipelines para o catálogo de Agentes) MUST passar a navegar para a página correspondente.

### Key Entities

- **Projeto**: já existente; nome, repositório vinculado e status do runner (online/offline) são os atributos exibidos no seletor, na tabela e na navbar.
- **Projetos recentes**: lista ordenada de até 5 referências a projetos, por usuário e navegador, atualizada a cada acesso; é uma preferência de interface, não um dado de negócio.
- **Preferência da sidebar**: estado recolhido/expandido, por usuário e navegador.
- **Página do projeto**: combinação de projeto + seção (+ aba interna, quando houver) que forma um endereço navegável.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário troca para qualquer um dos seus 5 projetos mais recentes com no máximo 2 cliques a partir de qualquer página.
- **SC-002**: Um usuário encontra e abre um projeto fora dos recentes, numa lista de 50 projetos, em menos de 15 segundos usando a busca por nome.
- **SC-003**: 100% das páginas e abas internas (Kanban, Entregas/Ativas, Entregas/Arquivo, Pipelines/Fases, Pipelines/Colunas, Agentes, Runner) reabrem exatamente no mesmo projeto, página e aba após recarregar o navegador ou abrir o endereço copiado.
- **SC-004**: Com a sidebar recolhida, a área de conteúdo ganha pelo menos 150 px de largura em relação à sidebar expandida, permitindo ver mais colunas do Kanban sem rolagem horizontal.
- **SC-005**: Uma mudança no status do runner aparece na navbar em até 3 segundos, sem recarregar a página.
- **SC-006**: A partir de qualquer página do projeto, o usuário chega à configuração do runner com 1 clique.
- **SC-007**: Nenhuma funcionalidade existente é perdida: todos os fluxos cobertos hoje pelos testes automatizados do frontend continuam passando após a refatoração (ajustando apenas a forma de navegar até eles).
- **SC-008**: Filtrar a tabela de projetos atualiza o resultado de forma perceptivelmente instantânea (abaixo de 200 ms) para até 500 projetos.

## Assumptions

- A lista de projetos recentes e o estado da sidebar são preferências de interface guardadas no navegador do usuário (por usuário e navegador); não sincronizam entre dispositivos. Não há mudança no backend para isso.
- Projetos são visíveis para todos os usuários, como hoje; a modal de todos os projetos lista todos os projetos que a API já retorna, sem paginação no servidor (a busca é feita sobre a lista carregada).
- "Visualizar todos" é sempre exibido no dropdown, mesmo quando existem 5 projetos ou menos.
- A modal de criação de projeto, seus campos, validações e o fluxo de exibição única do token do runner permanecem inalterados.
- O indicador de conexão em tempo real com o backend continua existindo e muda para a navbar; o nome do projeto e o link do repositório continuam no topo da área de conteúdo das páginas do projeto.
- A página padrão de um projeto é o Kanban; a aba padrão de Entregas é "Ativas" e a de Pipelines é "Fases da entrega".
- Mantém-se o comportamento atual de descartar alterações não salvas em Pipelines ao sair da página; um aviso de saída fica fora do escopo.
- Os rótulos da interface continuam em português, e os ícones das seções são os já usados hoje.
- Fora do escopo: favoritar/fixar projetos, ordenar ou paginar a tabela de projetos, editar/excluir projetos a partir da tabela, e mudanças visuais no conteúdo interno das páginas além das abas descritas.
- A refatoração segue as restrições de stack do frontend definidas na constituição do projeto.
