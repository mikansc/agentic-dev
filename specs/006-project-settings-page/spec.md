# Feature Specification: Página de Configurações do Projeto

**Feature Branch**: `006-project-settings-page`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Criar fluxo de edição dos dados do projeto. Permite alterar o nome e descrição. Exibe, de forma bloqueada, o input com a URL do repositório e um botão de link para abrir em nova aba. Estas informações devem ser acessíveis através de um link "Configurações" na sidebar lateral. Deve ser uma página."

---

## Contexto atual

Hoje o nome, a descrição e o repositório de um projeto são definidos apenas na criação, pela modal de criação de projeto. Depois disso não há como corrigir um nome digitado errado ou completar a descrição pela interface. A sidebar lista as seções do projeto (Kanban, Entregas, Pipelines e Agentes), cada uma como página com endereço próprio. A configuração do runner é acessada pelo botão de status na navbar e não aparece na sidebar.

Esta feature adiciona uma página de Configurações do projeto, acessível pela sidebar, para editar nome e descrição e consultar o repositório vinculado.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Editar nome e descrição do projeto (Priority: P1)

Como dono de um projeto, quero abrir as Configurações do projeto e alterar o nome e a descrição, para corrigir erros e manter o projeto bem identificado sem precisar recriá-lo.

**Why this priority**: É o objetivo central da feature. Sem a edição, a página não entrega valor.

**Independent Test**: Abrir a página de Configurações de um projeto, trocar o nome e a descrição, salvar e verificar que os novos valores aparecem na página, no seletor de projeto da navbar e no cabeçalho do projeto, inclusive depois de recarregar o navegador.

**Acceptance Scenarios**:

1. **Given** o usuário na página de Configurações de um projeto, **When** a página carrega, **Then** vê um formulário com os campos Nome e Descrição preenchidos com os valores atuais do projeto.
2. **Given** o formulário sem alterações, **When** o usuário olha para o botão de salvar, **Then** o botão está desabilitado.
3. **Given** o usuário alterou o nome e/ou a descrição, **When** clica em salvar, **Then** as alterações são gravadas, o usuário vê uma confirmação de sucesso, o formulário passa a refletir os valores salvos e o botão de salvar volta a ficar desabilitado.
4. **Given** o nome foi alterado e salvo, **When** o usuário olha para a navbar, a lista de projetos recentes, a tabela de todos os projetos, o cabeçalho do projeto e o título da aba do navegador, **Then** todos exibem o novo nome, sem precisar recarregar a página.
5. **Given** o usuário apagou todo o texto do campo Nome (ou deixou só espaços), **When** tenta salvar, **Then** o salvamento é impedido e uma mensagem junto ao campo informa que o nome é obrigatório.
6. **Given** o usuário apagou toda a descrição, **When** salva, **Then** o projeto passa a não ter descrição, sem erro.
7. **Given** o usuário fez alterações não salvas, **When** aciona "Descartar alterações", **Then** os campos voltam aos valores salvos.
8. **Given** o salvamento falhou (por exemplo, sem conexão ou erro do servidor), **When** o erro acontece, **Then** o usuário vê uma mensagem de erro, os valores digitados continuam no formulário e ele pode tentar de novo.

---

### User Story 2 - Acessar as Configurações pela sidebar (Priority: P1)

Como usuário, quero um item "Configurações" na sidebar do projeto que me leve a uma página própria, para encontrar facilmente onde editar os dados do projeto e poder recarregar ou compartilhar o endereço.

**Why this priority**: A página precisa de um ponto de entrada. O item na sidebar e o endereço próprio seguem o padrão de navegação já adotado para as outras seções.

**Independent Test**: Clicar em "Configurações" na sidebar, verificar que a página abre com endereço próprio e o item destacado, copiar o endereço, abrir em outra aba e verificar que a mesma página do mesmo projeto aparece.

**Acceptance Scenarios**:

1. **Given** um projeto aberto, **When** o usuário olha para a sidebar, **Then** vê o item "Configurações", com ícone e nome, depois dos itens Kanban, Entregas, Pipelines e Agentes.
2. **Given** a sidebar, **When** o usuário clica em "Configurações", **Then** a página de Configurações do projeto atual é exibida, o endereço do navegador passa a identificar essa página desse projeto e o item fica destacado como página atual.
3. **Given** a sidebar recolhida, **When** o usuário passa o mouse sobre o item, **Then** vê só o ícone e o tooltip nativo "Configurações", como nos demais itens.
4. **Given** o usuário na página de Configurações, **When** recarrega o navegador ou abre o mesmo endereço em outra aba, **Then** vê a página de Configurações do mesmo projeto.
5. **Given** o usuário na página de Configurações, **When** troca de projeto pelo seletor da navbar, **Then** passa a ver a página de Configurações do novo projeto, com os dados dele.

---

### User Story 3 - Consultar e abrir o repositório vinculado (Priority: P2)

Como usuário, quero ver na página de Configurações a URL do repositório do projeto, sem poder alterá-la, e um botão para abri-lo numa nova aba, para conferir rapidamente a qual repositório o projeto está ligado.

**Why this priority**: É informativo e complementa a edição, mas o fluxo principal funciona sem ele.

**Independent Test**: Na página de Configurações, verificar que o campo de repositório mostra a URL do projeto, não aceita edição, e que o botão ao lado abre o repositório numa nova aba, deixando a aplicação aberta na aba original.

**Acceptance Scenarios**:

1. **Given** a página de Configurações, **When** carrega, **Then** exibe um campo "Repositório" com a URL do repositório vinculado, visivelmente bloqueado para edição.
2. **Given** o campo de repositório, **When** o usuário tenta digitar nele, **Then** o valor não muda, mas o usuário consegue selecionar e copiar o texto.
3. **Given** o campo de repositório, **When** o usuário olha ao lado dele, **Then** vê um botão de link com nome acessível indicando que abre o repositório numa nova aba.
4. **Given** o botão de link, **When** o usuário o aciona, **Then** o repositório abre numa nova aba do navegador e a aplicação continua aberta na aba atual.
5. **Given** um projeto cujo repositório foi cadastrado no formato SSH (`git@github.com:dono/repo.git`), **When** o usuário aciona o botão de link, **Then** abre a página web equivalente do repositório (`https://github.com/dono/repo`); o campo continua mostrando a URL como foi cadastrada.

---

### Edge Cases

- **Nome com espaços no início/fim**: os espaços são removidos antes de salvar; um nome só de espaços conta como vazio.
- **Nome acima do tamanho máximo (200 caracteres)**: o campo não aceita mais caracteres que o limite, ou o salvamento é impedido com mensagem junto ao campo.
- **Nome igual ao de outro projeto**: é permitido, como na criação; nomes não precisam ser únicos.
- **Clique duplo em salvar**: só uma gravação acontece; o botão fica desabilitado enquanto a gravação está em andamento.
- **Sair da página com alterações não salvas** (outro item da sidebar, troca de projeto, voltar do navegador): as alterações são descartadas sem aviso, como na página de Pipelines.
- **Dois usuários editando o mesmo projeto ao mesmo tempo**: vale a última gravação; não há detecção de conflito.
- **Projeto removido enquanto a página está aberta / endereço de projeto inexistente**: a página mostra a mensagem de "projeto não encontrado" já usada nas outras páginas do projeto.
- **Dados do projeto ainda carregando**: o formulário só é exibido, ou só fica editável, depois que os valores atuais chegam, para não salvar campos vazios por engano.
- **Descrição longa ou com várias linhas**: o campo aceita múltiplas linhas e preserva as quebras ao salvar.
- **Nome longo após salvar**: aparece truncado com reticências na navbar e no seletor, conforme a regra já existente.

## Requirements *(mandatory)*

### Functional Requirements

**Acesso e navegação**

- **FR-001**: A sidebar MUST exibir o item "Configurações", com ícone e nome, como último item da lista de seções do projeto, seguindo o mesmo comportamento dos demais itens (destaque da página atual, modo recolhido com só ícone e tooltip nativo, nome acessível).
- **FR-002**: Configurações MUST ser uma página com endereço próprio que identifica o projeto e a seção; abrir ou recarregar esse endereço MUST exibir a página de Configurações daquele projeto.
- **FR-003**: Ao trocar de projeto estando na página de Configurações, o sistema MUST manter o usuário na página de Configurações do novo projeto.
- **FR-004**: O título da aba do navegador MUST refletir o projeto e a página de Configurações.

**Edição de nome e descrição**

- **FR-005**: A página MUST exibir um formulário com os campos editáveis Nome (uma linha) e Descrição (múltiplas linhas), preenchidos com os valores atuais do projeto.
- **FR-006**: O Nome MUST ser obrigatório, ter os espaços das pontas removidos antes de salvar e ter no máximo 200 caracteres; violações MUST impedir o salvamento e exibir mensagem junto ao campo.
- **FR-007**: A Descrição MUST ser opcional; salvá-la vazia MUST deixar o projeto sem descrição.
- **FR-008**: O botão de salvar MUST ficar desabilitado quando não houver alterações em relação aos valores salvos e enquanto uma gravação estiver em andamento.
- **FR-009**: Salvar MUST gravar apenas nome e descrição, sem alterar repositório, branch padrão, token do runner nem qualquer outro dado do projeto.
- **FR-010**: Após salvar com sucesso, o sistema MUST exibir uma confirmação e atualizar o nome do projeto em todos os lugares onde ele aparece (navbar, seletor, recentes, tabela de todos os projetos, cabeçalho do projeto, título da aba) sem recarregar a página.
- **FR-011**: Em caso de falha ao salvar, o sistema MUST exibir uma mensagem de erro compreensível e manter os valores digitados no formulário.
- **FR-012**: A página MUST oferecer uma ação para descartar as alterações não salvas, restaurando os valores salvos; a ação MUST ficar indisponível quando não houver alterações.

**Repositório**

- **FR-013**: A página MUST exibir a URL do repositório vinculado num campo bloqueado para edição, cujo texto possa ser selecionado e copiado.
- **FR-014**: Ao lado do campo de repositório, a página MUST exibir um botão de link que abre o repositório numa nova aba do navegador, sem dar à página aberta acesso à aba da aplicação.
- **FR-015**: Quando a URL cadastrada estiver no formato SSH, o botão de link MUST abrir a URL web equivalente do repositório; o campo MUST continuar mostrando a URL como foi cadastrada.

**Acessibilidade e regressão**

- **FR-016**: Todos os campos MUST ter rótulos visíveis e acessíveis; o campo bloqueado MUST ser anunciado como somente leitura; o botão de link MUST ter nome acessível que indique a abertura em nova aba; mensagens de sucesso e erro MUST ser anunciadas por tecnologias assistivas.
- **FR-017**: A feature MUST preservar a navegação existente: o Runner continua acessível só pela navbar, e as demais seções da sidebar mantêm ordem e comportamento.

### Key Entities

- **Projeto**: já existente. Nesta feature, nome e descrição passam a ser editáveis após a criação; a URL do repositório é exibida somente para leitura. Branch padrão e token do runner não são exibidos nem alterados.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A partir de qualquer página do projeto, o usuário chega às Configurações com 1 clique.
- **SC-002**: Um usuário altera o nome de um projeto e salva em menos de 30 segundos, contados a partir da abertura da página.
- **SC-003**: Depois de salvar, o novo nome aparece na navbar e no cabeçalho do projeto em até 2 segundos, sem recarregar a página.
- **SC-004**: 100% das tentativas de salvar com nome vazio ou só com espaços são bloqueadas com mensagem junto ao campo.
- **SC-005**: Em 100% dos casos, salvar nome e descrição deixa repositório, branch padrão e token do runner inalterados.
- **SC-006**: A página de Configurações reabre no mesmo projeto após recarregar o navegador ou abrir o endereço copiado.
- **SC-007**: O botão de link abre o repositório correto numa nova aba, tanto para URLs cadastradas no formato HTTPS quanto no formato SSH.

## Assumptions

- O backend já permite atualizar nome e descrição de um projeto com as mesmas regras de validação da criação; a feature não exige mudanças no modelo de dados.
- Como hoje, não há controle de permissão por usuário: quem acessa o projeto pode editá-lo.
- Apenas nome e descrição são editáveis. Editar a URL do repositório e a branch padrão, rotacionar o token do runner (já disponível na página do Runner), arquivar ou excluir o projeto estão fora do escopo.
- O item "Configurações" fica na lista de seções da sidebar, logo depois de Agentes, usando um ícone de engrenagem distinto do já usado em Pipelines.
- Alterações não salvas são descartadas sem aviso ao sair da página, seguindo o padrão atual da página de Pipelines; um aviso de saída fica fora do escopo.
- Os repositórios cadastrados são do GitHub (regra já aplicada na criação), o que torna determinística a conversão de SSH para a URL web.
- Os rótulos da interface ficam em português, e a página segue as restrições de stack do frontend definidas na constituição do projeto.
