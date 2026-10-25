# Feature Specification: Configuração Global do Aplicativo

**Feature Branch**: `009-global-app-settings`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Configuração global do app: Criar uma tela de configuração global do aplicativo"

---

## Contexto atual

Hoje todas as configurações da aplicação estão presas a um projeto: nome e descrição (página de Configurações do projeto, na sidebar), fases da entrega e pipelines (Pipelines), agentes (Agentes) e o runner (botão de status na navbar). O que vale para a aplicação inteira — nome da instância, administradores, valores padrão para novos projetos — é definido só por variáveis de ambiente no servidor, e as preferências de interface (sidebar recolhida, projetos recentes) são guardadas silenciosamente no navegador, sem um lugar para vê-las ou alterá-las.

Esta feature cria uma tela de Configurações globais, independente de projeto, acessível de qualquer ponto da aplicação, que reúne as configurações que valem para todos os projetos.

---

## Clarifications

### Session 2026-10-25

- Q: Quais configurações entram na primeira versão da página? → A: Nome da instância (exibido na marca da navbar e no título da aba) + avanço automático (`auto_advance`) padrão para novos projetos.
- Q: Quem pode alterar as configurações globais? → A: Somente administradores (nova permissão `settings.manage`); os demais veem a página somente para leitura; com a lista de administradores vazia, ninguém altera.
- Q: A página deve mostrar quem alterou por último e quando, e manter histórico? → A: Não; autor e data das alterações não são registrados nem exibidos, e não há histórico.
- Q: O avanço automático padrão é um único liga/desliga ou um por coluna do Kanban? → A: Um por coluna que tem coluna seguinte (Backlog, To Do, Doing, Review, Staging), todos desligados por padrão.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Acessar as Configurações globais (Priority: P1)

Como usuário, quero um ponto de entrada fixo na navbar que me leve a uma página de Configurações globais, separada das configurações de projeto, para encontrar num só lugar o que vale para a aplicação inteira.

**Why this priority**: Sem ponto de entrada e página própria, nenhuma configuração global fica acessível. É a base das demais histórias.

**Independent Test**: Clicar no botão de Configurações globais na navbar, verificar que a página abre com endereço próprio (sem identificador de projeto), recarregar o navegador e copiar o endereço para outra aba, verificando que a mesma página aparece.

**Acceptance Scenarios**:

1. **Given** qualquer página da aplicação (com ou sem projeto aberto), **When** o usuário olha para a navbar, **Then** vê um botão com ícone e nome acessível "Configurações globais".
2. **Given** a navbar, **When** o usuário aciona o botão, **Then** a página de Configurações globais é exibida e o endereço do navegador passa a identificá-la, sem referência a projeto.
3. **Given** a página de Configurações globais, **When** o usuário recarrega o navegador ou abre o endereço em outra aba, **Then** vê a mesma página.
4. **Given** a página de Configurações globais, **When** o usuário olha para a tela, **Then** a sidebar de seções do projeto não aparece e fica claro, pelo título, que as configurações valem para toda a aplicação e não para um projeto específico.
5. **Given** a página de Configurações globais, **When** o usuário quer voltar ao trabalho, **Then** consegue voltar ao último projeto aberto com 1 clique (marca da aplicação, seletor de projeto ou voltar do navegador).
6. **Given** a página de Configurações globais aberta, **When** o usuário olha para o título da aba do navegador, **Then** vê "Configurações globais" seguido do nome da instância.

---

### User Story 2 - Alterar e salvar configurações globais (Priority: P1)

Como usuário, quero ver as configurações globais organizadas em seções, alterar os valores e salvar, para ajustar o comportamento da aplicação sem editar variáveis de ambiente nem repetir a configuração em cada projeto.

**Why this priority**: É o valor central da feature: a tela existe para que as configurações possam ser alteradas.

**Independent Test**: Abrir a página, alterar um valor de cada seção, salvar, recarregar o navegador e verificar que os valores salvos continuam lá e passam a valer onde se aplicam.

**Acceptance Scenarios**:

1. **Given** a página de Configurações globais, **When** carrega, **Then** exibe as configurações agrupadas em seções com títulos, cada campo com rótulo, valor atual e, quando útil, um texto curto explicando o efeito.
2. **Given** o formulário sem alterações, **When** o usuário olha para o botão de salvar, **Then** o botão está desabilitado.
3. **Given** o usuário alterou um ou mais valores, **When** salva, **Then** as alterações são gravadas, o usuário vê uma confirmação de sucesso e o botão de salvar volta a ficar desabilitado.
4. **Given** valores salvos, **When** o usuário recarrega o navegador, **Then** a página exibe os valores salvos e eles estão em vigor na aplicação.
5. **Given** um valor inválido (fora dos limites ou em formato incorreto), **When** o usuário tenta salvar, **Then** o salvamento é impedido e uma mensagem junto ao campo explica o problema.
6. **Given** alterações não salvas, **When** o usuário aciona "Descartar alterações", **Then** os campos voltam aos valores salvos.
7. **Given** o salvamento falhou (sem conexão ou erro do servidor), **When** o erro acontece, **Then** o usuário vê uma mensagem de erro, os valores digitados continuam no formulário e ele pode tentar de novo.
8. **Given** uma configuração que serve de padrão para novos projetos, **When** o usuário a altera e depois cria um projeto, **Then** o novo projeto nasce com o novo valor, e os projetos existentes não mudam.

---

### User Story 3 - Restaurar valores padrão (Priority: P3)

Como usuário, quero restaurar os valores padrão de fábrica, para desfazer uma configuração que deixou a aplicação num estado ruim sem precisar lembrar o valor original.

**Why this priority**: É uma conveniência de recuperação; o fluxo principal funciona sem ela.

**Independent Test**: Alterar e salvar valores, acionar "Restaurar padrões", confirmar e verificar que os campos voltam aos valores padrão e que isso fica salvo.

**Acceptance Scenarios**:

1. **Given** a página de Configurações globais, **When** o usuário aciona "Restaurar padrões", **Then** o sistema pede confirmação antes de alterar qualquer valor.
2. **Given** a confirmação, **When** o usuário confirma, **Then** todas as configurações globais voltam aos valores padrão, o resultado é salvo e o usuário vê uma confirmação.
3. **Given** a confirmação, **When** o usuário cancela, **Then** nada muda.

---

### Edge Cases

- **Dados ainda carregando**: o formulário só fica editável depois que os valores atuais chegam, para não salvar campos vazios por engano.
- **Clique duplo em salvar**: só uma gravação acontece; o botão fica desabilitado enquanto a gravação está em andamento.
- **Sair da página com alterações não salvas**: as alterações são descartadas sem aviso, seguindo o padrão das páginas de Pipelines e Configurações do projeto.
- **Duas pessoas (ou duas abas) editando ao mesmo tempo**: vale a última gravação; a outra aba passa a exibir os valores novos ao recarregar.
- **Configuração definida também por variável de ambiente no servidor**: a tela mostra o valor em vigor; a regra de precedência entre o valor da tela e o do ambiente é a descrita em FR-012.
- **Usuário sem permissão para alterar** (FR-009): vê os valores somente para leitura, sem os botões de salvar, descartar e restaurar padrões, com uma explicação de que só administradores podem alterá-los. Isso inclui todos os usuários quando nenhum administrador está configurado.
- **Nenhum projeto cadastrado**: a página de Configurações globais continua acessível.
- **Projeto existente sem configuração de alguma coluna** (criada depois sob demanda): a coluna nasce com avanço automático desligado, como hoje; o padrão global vale só para projetos novos.
- **Campos de texto com espaços nas pontas**: os espaços são removidos antes de salvar.

## Requirements *(mandatory)*

### Functional Requirements

**Acesso e navegação**

- **FR-001**: A navbar MUST exibir, em todas as páginas, um botão de Configurações globais com ícone e nome acessível, distinto do item "Configurações" da sidebar do projeto.
- **FR-002**: Configurações globais MUST ser uma página com endereço próprio, sem identificador de projeto; abrir ou recarregar esse endereço MUST exibir a página.
- **FR-003**: A página MUST deixar explícito que as configurações valem para a aplicação inteira, e MUST NOT exibir a sidebar de seções do projeto.
- **FR-004**: O título da aba do navegador MUST começar com "Configurações globais", seguido do nome da instância (FR-005).

**Conteúdo e edição**

- **FR-005**: A primeira versão da página MUST conter exatamente estas configurações, em duas seções:
  - **Instância → Nome da instância**: texto, obrigatório, 1 a 60 caracteres após remover espaços das pontas; padrão "Agentic Dev Control Plane" (ou o valor de `AGENTIC_APP_NAME`, se definido). Exibido na marca da navbar e como sufixo do título da aba em todas as páginas.
  - **Novos projetos → Avanço automático padrão**: um liga/desliga por coluna do Kanban que tem coluna seguinte (Backlog, To Do, Doing, Review, Staging; Production não tem); todos desligados por padrão. Cada um define o valor inicial de `auto_advance` da respectiva coluna em todo projeto criado depois da alteração.
  - Fora do escopo desta versão: fases padrão de novos projetos, preferências de interface do usuário e edição da lista de administradores (que continua definida por variável de ambiente).
- **FR-006**: As configurações MUST ser agrupadas em seções com título; cada campo MUST ter rótulo visível e valor atual, e pode ter um texto de ajuda.
- **FR-007**: Cada configuração MUST ter um valor padrão e regras de validação; valores inválidos MUST impedir o salvamento e exibir mensagem junto ao campo.
- **FR-008**: O botão de salvar MUST ficar desabilitado sem alterações e durante uma gravação; salvar MUST gravar todas as alterações da página de uma vez.
- **FR-009**: As configurações globais são um conjunto único para toda a instância, igual para todos os usuários. Qualquer usuário autenticado MUST poder visualizá-las; somente usuários com a permissão `settings.manage` (concedida a administradores pela regra de permissões existente) MUST poder alterá-las, salvar, descartar ou restaurar padrões. O servidor MUST recusar (403) gravações de quem não tem a permissão. Se a lista de administradores estiver vazia, ninguém pode alterar.
- **FR-010**: Após salvar com sucesso, o sistema MUST exibir uma confirmação e aplicar os novos valores em toda a aplicação sem exigir recarregar a página.
- **FR-011**: Em caso de falha ao salvar, o sistema MUST exibir uma mensagem de erro compreensível e manter os valores digitados.
- **FR-012**: Configurações usadas como padrão de novos projetos MUST valer apenas para projetos criados depois da alteração; projetos existentes MUST permanecer inalterados. Quando uma configuração também puder ser definida no ambiente do servidor, o valor salvo na tela MUST prevalecer, e o ambiente só define o valor inicial.
- **FR-013**: A página MUST oferecer "Descartar alterações", indisponível quando não houver alterações, e "Restaurar padrões", que exige confirmação.

**Acessibilidade e regressão**

- **FR-014**: Todos os campos MUST ter rótulos acessíveis; campos somente leitura MUST ser anunciados como tal; mensagens de sucesso e erro MUST ser anunciadas por tecnologias assistivas.
- **FR-015**: A feature MUST preservar a navegação existente: a página de Configurações do projeto, a página do Runner e os demais itens da sidebar mantêm endereço, ordem e comportamento.

### Key Entities

- **Configuração global**: conjunto único de valores que vale para toda a aplicação (não pertence a projeto). Cada item tem chave, valor atual, valor padrão, regras de validação e seção a que pertence. Não registra autor nem data das alterações, e não mantém histórico.
- **Projeto**: já existente. Pode ler configurações globais como valores iniciais na criação; depois de criado, não acompanha mudanças nas configurações globais.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: A partir de qualquer página da aplicação, o usuário chega às Configurações globais com 1 clique.
- **SC-002**: Um usuário altera e salva uma configuração em menos de 30 segundos a partir da abertura da página.
- **SC-003**: Depois de salvar, o novo valor está em vigor na aplicação em até 2 segundos, sem recarregar a página.
- **SC-004**: 100% das tentativas de salvar valores inválidos são bloqueadas com mensagem junto ao campo.
- **SC-005**: Em 100% dos casos, alterar uma configuração de padrão de novos projetos deixa os projetos existentes inalterados.
- **SC-006**: Os valores salvos continuam em vigor após recarregar o navegador e após reiniciar o servidor.

## Assumptions

- A página segue os padrões visuais e de interação das páginas de Configurações do projeto e de Pipelines (formulário com salvar/descartar, mensagens junto ao campo, sem aviso de saída).
- O botão de Configurações globais fica na navbar, ao lado dos controles existentes, com ícone de engrenagem.
- Configurações de projeto (nome, descrição, fases, pipelines, agentes, runner) continuam onde estão; esta tela não as duplica.
- Os rótulos da interface ficam em português, e a implementação segue as restrições de stack da constituição do projeto.
- Mudanças no modelo de dados exigidas pela feature serão registradas em ADR, conforme a governança da constituição.
