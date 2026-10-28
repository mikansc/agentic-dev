# Feature Specification: Área de Configurações da Conta

**Feature Branch**: `013-settings-shell`

**Created**: 2026-10-27

**Status**: Draft

**Input**: User description: "Refatoração de front end. A tela de geração de tokens (\"/tokens\") e a tela de configurações globais (\"/settings\") vão ser movidas para dentro de uma tela de configurações, juntamente com a tela de usuários (\"/settings/users\"). No menu contextual, ao invés de exibir \"Usuários\", exibir um botão de \"Configurações\". /tokens -> /settings/tokens; /settings -> /settings/globals. A tela em \"/settings\" será um app shell similar à home do app, porém o menu da sidebar refletirá os itens de configuração global, sendo o primeiro item do menu um \"Voltar ao dashboard\", que retorna à visualização padrão do app. Na tela de configuração, a navbar superior deve manter o estado exibindo qual projeto está selecionado, mesmo que estas configurações não sejam relacionadas ao projeto, e sim, à conta. Hoje, quando acesso qualquer uma dessas telas de configurações, o seletor de projeto fica com a label \"Nenhum projeto\"."

---

## Contexto atual

Hoje existem três telas que não pertencem a nenhum projeto, cada uma com uma porta de entrada diferente:

- **Configurações globais** (`/settings`): aberta pelo ícone de engrenagem da navbar. Mostra no topo um link para a tela de Usuários.
- **Tokens de acesso** (`/tokens`): aberta pelo ícone de chave da navbar.
- **Usuários** (`/settings/users`): aberta pelo item "Usuários" do menu do avatar, visível só para quem pode gerenciar usuários.

Nenhuma delas tem sidebar: a área à esquerda fica vazia. Como o projeto atual é deduzido do endereço da página, o seletor de projeto da navbar mostra "Nenhum projeto" nessas telas, e o botão de status do runner e o indicador "Tempo real" somem. Para voltar ao trabalho, o usuário precisa escolher de novo um projeto no seletor ou clicar no nome do produto.

Esta feature reúne as três telas numa área única de **Configurações**, com sidebar própria e porta de entrada única, e faz a navbar continuar mostrando o projeto em que o usuário estava. Não muda o que cada tela faz nem quem pode alterar o quê.

---

## Clarifications

### Session 2026-10-27

Decisões tomadas em sessão de levantamento antes da especificação:

- Q: O que abre em `/settings`? → A: Redireciona para Configurações globais (`/settings/globals`), substituindo a entrada do histórico.
- Q: Itens e ordem da sidebar de Configurações? → A: "Voltar ao dashboard", "Configurações globais", "Tokens de acesso", "Usuários". "Usuários" só aparece para quem pode gerenciar usuários (oculto, não desabilitado).
- Q: Para onde "Voltar ao dashboard" leva? → A: Ao Kanban do projeto selecionado; sem projeto selecionado, à página inicial.
- Q: Os ícones de chave e de engrenagem da navbar continuam? → A: Não; a entrada passa a ser só o item "Configurações" do menu do avatar.
- Q: Qual projeto a navbar mostra nas Configurações? → A: O projeto acessado mais recentemente pelo usuário, sem fallback: se não houver um recente válido, "Nenhum projeto".
- Q: O que a navbar mostra além do nome? → A: Tudo como nas telas de projeto: nome, botão de status do runner e indicador "Tempo real" (a conexão em tempo real do projeto continua aberta).
- Q: Trocar de projeto (seletor ou "Visualizar todos") estando nas Configurações? → A: O usuário permanece nas Configurações; só muda o projeto selecionado.
- Q: "Novo projeto" estando nas Configurações? → A: Comportamento atual: abre a página do runner do novo projeto, para exibir o token uma única vez.
- Q: Os endereços antigos redirecionam? → A: Não. `/tokens` deixa de existir e cai no tratamento de endereço desconhecido (vai para a página inicial).
- Q: A seção "Configurações" do projeto colide com o novo item da conta? → A: A seção do projeto passa a se chamar "Propriedades"; o endereço `/projects/<id>/settings` não muda.
- Q: A sidebar de Configurações é recolhível? → A: Sim, compartilhando a preferência recolhida/expandida da sidebar do projeto.
- Q: O link "Usuários" no topo de Configurações globais? → A: Removido; a navegação entre seções fica só na sidebar.
- Q: `/settings/users` sem permissão? → A: Continua exibindo a mensagem de falta de permissão, sem redirecionar.
- Q: Quem vê o item "Configurações" no menu do avatar? → A: Todos os usuários, acima de "Sair".

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Entrar e navegar na área de Configurações (Priority: P1)

Como usuário, quero um único ponto de entrada "Configurações" no menu do meu avatar que me leve a uma área com sidebar própria, onde encontro Configurações globais, Tokens de acesso e (se eu for administrador) Usuários, para não precisar lembrar onde fica cada tela.

**Why this priority**: É o núcleo da feature: sem a área e a porta de entrada, as telas continuam espalhadas. Entrega valor sozinha mesmo sem as melhorias da navbar.

**Independent Test**: Com um usuário administrador, abrir o menu do avatar, clicar em "Configurações" e verificar que abre Configurações globais com a sidebar listando os quatro itens na ordem; clicar em "Tokens de acesso" e em "Usuários" e verificar o endereço e o item destacado. Repetir com um usuário sem permissão de gerenciar usuários e verificar que "Usuários" não aparece.

**Acceptance Scenarios**:

1. **Given** qualquer usuário autenticado, **When** abre o menu do avatar, **Then** vê o item "Configurações" (com ícone de engrenagem) logo acima de "Sair", e não vê mais o item "Usuários".
2. **Given** o menu do avatar aberto, **When** o usuário clica em "Configurações", **Then** o menu fecha e é exibida a tela Configurações globais no endereço `/settings/globals`.
3. **Given** o usuário digita `/settings` no navegador, **When** a página carrega, **Then** é levado a `/settings/globals`, e o botão voltar do navegador não retorna a `/settings`.
4. **Given** um usuário que pode gerenciar usuários em qualquer tela de Configurações, **When** olha a sidebar, **Then** vê, nesta ordem: "Voltar ao dashboard", "Configurações globais", "Tokens de acesso", "Usuários", com o item da tela atual destacado.
5. **Given** um usuário que não pode gerenciar usuários, **When** olha a sidebar, **Then** vê os mesmos itens exceto "Usuários", que não aparece de forma alguma.
6. **Given** a sidebar de Configurações, **When** o usuário clica em "Tokens de acesso", **Then** é exibida a tela de tokens em `/settings/tokens`, com o mesmo conteúdo e comportamento da antiga tela `/tokens`.
7. **Given** a sidebar de Configurações, **When** o usuário clica em "Usuários", **Then** é exibida a tela de usuários em `/settings/users`.
8. **Given** a navbar em qualquer tela, **When** o usuário a observa, **Then** não há mais o ícone de chave (tokens) nem o ícone de engrenagem (configurações globais).
9. **Given** a tela Configurações globais, **When** o usuário a observa, **Then** não há mais o link "Usuários: quem pode entrar e a auditoria" no topo.
10. **Given** a sidebar de Configurações expandida, **When** o usuário a recolhe, **Then** os itens passam a exibir só o ícone, com o nome no tooltip nativo, e ao abrir um projeto a sidebar do projeto também aparece recolhida (e vice-versa).

---

### User Story 2 - Navbar mantém o projeto selecionado nas Configurações (Priority: P1)

Como usuário que estava trabalhando num projeto, quero que, ao entrar nas Configurações, a navbar continue mostrando esse projeto, com o status do runner e da conexão em tempo real, para não perder o contexto e não ver "Nenhum projeto".

**Why this priority**: É o problema relatado hoje (o seletor mostra "Nenhum projeto"). Corrigi-lo é parte central do pedido.

**Independent Test**: Abrir o Kanban do projeto A, entrar em Configurações pelo menu do avatar e verificar que o seletor mostra "A", que o botão de status do runner de A aparece e que o indicador "Tempo real" está presente; recarregar a página e verificar que continua igual.

**Acceptance Scenarios**:

1. **Given** o usuário estava no projeto A, **When** entra em qualquer tela de Configurações, **Then** o seletor de projeto mostra o nome de A, o botão de status do runner de A aparece e o indicador "Tempo real" aparece como nas telas de projeto.
2. **Given** o usuário em uma tela de Configurações com o projeto A selecionado, **When** recarrega a página, **Then** a navbar continua mostrando A, com runner e indicador.
3. **Given** o usuário nunca abriu um projeto (ou nenhum projeto recente dele existe mais), **When** entra nas Configurações, **Then** o seletor mostra "Nenhum projeto" e não aparecem o botão do runner nem o indicador "Tempo real", mesmo que existam projetos cadastrados.
4. **Given** o projeto A selecionado nas Configurações, **When** o runner de A conecta ou desconecta, **Then** o botão de status do runner reflete a mudança sem recarregar a página.
5. **Given** o projeto A selecionado nas Configurações, **When** a conexão em tempo real cai e volta, **Then** o indicador mostra "Reconectando…" e depois "Tempo real", como nas telas de projeto.

---

### User Story 3 - Voltar ao dashboard e trocar de projeto sem sair das Configurações (Priority: P2)

Como usuário, quero um item "Voltar ao dashboard" no topo da sidebar de Configurações que me devolva ao projeto selecionado, e quero poder trocar o projeto selecionado sem ser tirado das Configurações.

**Why this priority**: Fecha o ciclo de navegação da área, mas a área já é útil sem ele (o usuário pode sair pelo nome do produto ou pelo seletor).

**Independent Test**: Nas Configurações com o projeto A selecionado, trocar para B pelo seletor e verificar que a tela de Configurações continua aberta e a navbar mostra B; clicar em "Voltar ao dashboard" e verificar que abre o Kanban de B.

**Acceptance Scenarios**:

1. **Given** o projeto A selecionado e o usuário em qualquer tela de Configurações, **When** clica em "Voltar ao dashboard", **Then** é exibido o Kanban de A (`/projects/<A>/board`) com a sidebar de seções do projeto.
2. **Given** nenhum projeto selecionado, **When** o usuário clica em "Voltar ao dashboard", **Then** é levado à página inicial, que segue a regra atual (abre o projeto mais recente ou o primeiro, ou orienta a criar um projeto).
3. **Given** o usuário em `/settings/tokens` com A selecionado, **When** escolhe o projeto B no seletor de projeto, **Then** continua em `/settings/tokens`, o seletor passa a mostrar B, o botão do runner e o indicador "Tempo real" passam a refletir B, e B vai para o topo da lista de recentes.
4. **Given** o usuário nas Configurações, **When** escolhe um projeto no modal "Visualizar todos", **Then** o comportamento é o mesmo do cenário anterior: permanece na tela de Configurações e o projeto escolhido passa a ser o selecionado.
5. **Given** o usuário trocou de A para B nas Configurações, **When** clica em "Voltar ao dashboard", **Then** é exibido o Kanban de B.
6. **Given** o usuário numa tela de projeto (fora das Configurações), **When** troca de projeto pelo seletor ou pelo modal, **Then** o comportamento atual é mantido: navega para a mesma seção do novo projeto.
7. **Given** o usuário nas Configurações, **When** cria um projeto pelo botão "Novo projeto", **Then** é levado à página do runner do novo projeto, onde o token do runner é exibido uma única vez (comportamento atual).

---

### User Story 4 - Seção do projeto renomeada para "Propriedades" (Priority: P3)

Como usuário, quero que a seção do projeto que hoje se chama "Configurações" passe a se chamar "Propriedades", para não confundi-la com as Configurações da conta.

**Why this priority**: Ajuste de nomenclatura de baixo risco, decorrente da nova área.

**Independent Test**: Abrir um projeto e verificar que a sidebar mostra "Propriedades" no lugar de "Configurações", que o endereço continua `/projects/<id>/settings` e que o título da aba do navegador usa "Propriedades".

**Acceptance Scenarios**:

1. **Given** um projeto aberto, **When** o usuário olha a sidebar do projeto, **Then** o último item se chama "Propriedades", com o mesmo ícone de antes.
2. **Given** o usuário clica em "Propriedades", **When** a página abre, **Then** o endereço é `/projects/<id>/settings` (inalterado) e o título da aba do navegador usa "Propriedades".

---

### Edge Cases

- **Endereço antigo `/tokens`**: não existe mais; cai no tratamento de endereço desconhecido e leva à página inicial (sem redirecionar para `/settings/tokens`).
- **Endereço desconhecido dentro de `/settings/`** (ex.: `/settings/foo`): segue o tratamento de endereço desconhecido do app (página inicial).
- **Usuário sem permissão acessa `/settings/users` pelo endereço**: a tela abre dentro da área de Configurações e exibe a mensagem de falta de permissão; a sidebar não mostra o item "Usuários".
- **Usuário sem permissão de alterar configurações globais**: a tela continua visível em modo somente leitura, como hoje.
- **Projeto selecionado excluído em outra aba/por outro usuário**: ao deixar de constar na lista de projetos, deixa de ser um recente válido; a navbar passa a mostrar o próximo recente válido, ou "Nenhum projeto" se não houver.
- **Armazenamento local indisponível** (navegação privada, bloqueio): não há recentes; a navbar mostra "Nenhum projeto" nas Configurações e "Voltar ao dashboard" leva à página inicial.
- **Projeto selecionado sem runner conectado**: o botão de status do runner mostra offline, como nas telas de projeto.
- **Recentes alterados em outra aba do navegador** (ex.: o usuário abre outro projeto em outra aba): a navbar das Configurações acompanha a mudança, como já acontece com a lista de recentes.
- **Usuário sem nenhum projeto cadastrado**: "Nenhum projeto"; o seletor mostra apenas "Visualizar todos".
- **Página inicial (`/`)**: mantém a regra atual (abre o recente mais recente ou o primeiro projeto); a regra "sem fallback" vale só para a navbar dentro das Configurações.

## Requirements *(mandatory)*

### Functional Requirements

**Rotas e estrutura**

- **FR-001**: O sistema MUST oferecer uma área de Configurações em `/settings`, com navbar, sidebar própria e conteúdo, no mesmo arranjo visual das telas de projeto.
- **FR-002**: O endereço `/settings` MUST redirecionar para `/settings/globals`, substituindo a entrada do histórico do navegador.
- **FR-003**: A tela de Configurações globais MUST ficar em `/settings/globals`, com o mesmo conteúdo e comportamento atuais, exceto pelo FR-012.
- **FR-004**: A tela de Tokens de acesso MUST ficar em `/settings/tokens`, com o mesmo conteúdo e comportamento atuais.
- **FR-005**: A tela de Usuários MUST continuar em `/settings/users`, agora dentro da área de Configurações, com o mesmo conteúdo e comportamento atuais (inclusive a mensagem de falta de permissão para quem não pode gerenciar usuários).
- **FR-006**: O endereço `/tokens` MUST deixar de existir, sem redirecionamento, caindo no tratamento de endereço desconhecido.

**Sidebar de Configurações**

- **FR-007**: A sidebar de Configurações MUST exibir, nesta ordem: "Voltar ao dashboard", "Configurações globais", "Tokens de acesso", "Usuários", cada um com ícone e nome, com o item da tela atual destacado.
- **FR-008**: O item "Usuários" MUST aparecer apenas para usuários com permissão de gerenciar usuários; para os demais MUST estar ausente (não desabilitado).
- **FR-009**: "Voltar ao dashboard" MUST levar ao Kanban do projeto selecionado (`/projects/<id>/board`); sem projeto selecionado, MUST levar à página inicial (`/`).
- **FR-010**: A sidebar de Configurações MUST ser recolhível com o mesmo comportamento da sidebar do projeto (só ícones, nome em tooltip nativo, conteúdo se expande).
- **FR-011**: A preferência recolhida/expandida MUST ser a mesma da sidebar do projeto: recolher uma recolhe a outra.
- **FR-012**: A tela Configurações globais MUST deixar de exibir o link para Usuários no topo.

**Navbar e menu do avatar**

- **FR-013**: A navbar MUST deixar de exibir o ícone de Tokens de acesso e o ícone de Configurações globais, em todas as telas.
- **FR-014**: O menu do avatar MUST exibir, para todos os usuários, o item "Configurações" com ícone de engrenagem, imediatamente acima de "Sair", levando a `/settings`.
- **FR-015**: O menu do avatar MUST deixar de exibir o item "Usuários".
- **FR-016**: Nas telas de Configurações, o projeto selecionado MUST ser o projeto acessado mais recentemente pelo usuário atual que ainda exista; se não houver, nenhum projeto é selecionado (sem fallback para o primeiro projeto da lista).
- **FR-017**: Nas telas de Configurações com projeto selecionado, a navbar MUST exibir o nome do projeto no seletor, o botão de status do runner desse projeto e o indicador de conexão em tempo real, com o mesmo comportamento das telas de projeto (atualizações ao vivo de runner e de conexão).
- **FR-018**: Nas telas de Configurações sem projeto selecionado, o seletor MUST mostrar "Nenhum projeto" e o botão do runner e o indicador de tempo real MUST estar ocultos.
- **FR-019**: Nas telas de Configurações, escolher um projeto no seletor ou no modal "Visualizar todos" MUST manter o usuário na tela atual, tornar o projeto escolhido o selecionado (topo da lista de recentes) e atualizar nome, status do runner e indicador de tempo real para ele.
- **FR-020**: Nas telas de projeto, escolher um projeto no seletor ou no modal MUST manter o comportamento atual (navegar para a mesma seção do novo projeto).
- **FR-021**: Criar um projeto pelo botão "Novo projeto" MUST manter o comportamento atual em qualquer tela, inclusive nas Configurações: levar à página do runner do novo projeto exibindo o token uma única vez.

**Seção do projeto**

- **FR-022**: A seção do projeto hoje chamada "Configurações" MUST passar a se chamar "Propriedades" na sidebar do projeto e no título da aba do navegador, mantendo o endereço `/projects/<id>/settings` e o ícone.

**Qualidade**

- **FR-023**: Os testes automatizados existentes de rotas, navbar, sidebar e menu do avatar MUST ser atualizados para o novo comportamento, e a área de Configurações MUST ter testes automatizados cobrindo os FR-002, FR-007 a FR-009, FR-016 a FR-019.
- **FR-024**: A documentação do projeto que orienta o usuário a gerar tokens MUST indicar o novo caminho (menu do avatar → Configurações → Tokens de acesso).

### Key Entities

- **Projeto selecionado**: o projeto que a navbar exibe. Nas telas de projeto é o do endereço; nas Configurações é o primeiro da lista de recentes do usuário que ainda exista. Não é um dado novo: deriva da lista de projetos recentes já mantida por usuário no navegador.
- **Item de navegação de Configurações**: rótulo, ícone, destino e condição de visibilidade (permissão exigida, quando houver).

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% das visitas às telas de Configurações por um usuário que já abriu algum projeto ainda existente, a navbar mostra esse projeto em vez de "Nenhum projeto".
- **SC-002**: A partir de qualquer tela do app, o usuário chega a qualquer uma das três telas de Configurações em no máximo 2 cliques (avatar → Configurações → item da sidebar).
- **SC-003**: A partir de qualquer tela de Configurações, o usuário volta ao Kanban do projeto em que estava com 1 clique.
- **SC-004**: A navbar passa a ter uma única porta de entrada para as telas da conta (o menu do avatar), em vez de três (chave, engrenagem e menu do avatar).
- **SC-005**: Nenhuma regressão nas funcionalidades de Configurações globais, Tokens de acesso e Usuários: todos os testes automatizados dessas telas continuam passando após a mudança de endereço.

## Assumptions

- O usuário que mais se beneficia é o desenvolvedor que alterna entre trabalho no projeto e ajustes da conta (tokens para o servidor MCP, configurações da instância, usuários).
- "Projeto acessado mais recentemente" usa a lista de projetos recentes por usuário que o app já mantém no navegador; esta feature não cria armazenamento novo nem altera o backend.
- Trocar de projeto nas Configurações atualiza essa mesma lista de recentes, de modo que o projeto escolhido continua selecionado ao recarregar e ao voltar ao dashboard.
- As permissões existentes (gerenciar usuários, alterar configurações globais) não mudam; só muda onde as telas ficam.
- A documentação que aponta para `/tokens` ou para o ícone de chave da navbar (`README.md`, seção do servidor MCP, e `mcp-server/README.md`) será atualizada nesta entrega para o novo caminho (menu do avatar → Configurações → Tokens de acesso, `/settings/tokens`), já que não haverá redirecionamento.
- O comportamento da página inicial (`/`) e das telas de projeto, exceto o rótulo "Propriedades", permanece igual.
- Depende da feature 012 (login com GitHub e tela de Usuários), da qual esta branch parte; o PR vai para `main` depois que a 012 for incorporada.
