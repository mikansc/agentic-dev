# Feature Specification: Login via GitHub

**Feature Branch**: `012-github-login`

**Created**: 2026-10-26

**Status**: Draft

**Input**: User description: "Login via GitHub (GitHub App) substituindo o basic auth, com identidade e acesso de
leitura a repositórios. Usuários pré-cadastrados por email pelo admin; admin root definido por configuração; sessão
por cookie no servidor; seletor e validação de repositório na criação de projeto; PATs e /mcp ligados ao usuário;
corte em produção num único deploy." (decisões fechadas em sessão de grilling, Q1–Q29)

---

## Contexto atual

Hoje o Agentic Dev não tem contas de usuário. A identidade é apenas um nome:

- na instância hospedada, um **único login compartilhado** (usuário e senha definidos na configuração) é pedido
  pelo diálogo nativo do navegador;
- sem esse login configurado, todo mundo vira o usuário fixo `local`;
- tokens de acesso pessoal (`agd_pat_…`) e o endpoint MCP remoto identificam o usuário pelo nome do dono do token;
- quem é administrador é definido por uma lista de nomes na configuração.

Consequências: não há como saber qual pessoa fez cada ação, dar ou tirar acesso de alguém sem trocar a senha de
todos, nem saber se quem cria um projeto tem acesso ao repositório dele no GitHub.

Esta feature troca esse modelo por **contas individuais autenticadas pelo GitHub**, cadastradas previamente por um
administrador, e usa a autorização do GitHub para ajudar a escolher e validar o repositório de cada projeto.

---

## Clarifications

### Session 2026-10-26

- Q: Eventos de segurança (logins, recusas de login, cadastro, mudança de papel, desativação/reativação) devem ficar
  registrados de forma consultável por um administrador? → A: Sim — trilha de auditoria persistida (quem fez, o quê,
  sobre quem, quando), visível ao administrador na área de usuários; logins recusados também são registrados com o
  login do GitHub e o motivo.
- Q: No primeiro login, o que fazer quando os emails verificados de uma conta GitHub correspondem a mais de um
  usuário pendente? → A: Recusar o login sem vincular nenhum cadastro, com a mensagem "Há mais de um cadastro para
  esta conta GitHub. Procure um administrador.", e registrar a recusa na auditoria.
- Q: O administrador pode corrigir o email de um usuário ainda pendente? → A: Sim, apenas enquanto o usuário estiver
  pendente, com a mesma validação de duplicidade e registro na auditoria; após o vínculo com o GitHub o email não é
  mais editável.
- Q: Registros antigos com autor em texto livre (quem arquivou/excluiu entregas) devem ser convertidos para usuários?
  → A: Não. Registros novos referenciam o usuário; os antigos preservam o texto original, exibido como
  "<nome> (legado)".

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Entrar no Agentic Dev com a conta do GitHub (Priority: P1)

Uma pessoa cadastrada por um administrador abre o Agentic Dev, clica em "Entrar com GitHub", autoriza o aplicativo
no GitHub e volta já autenticada, com seu nome e avatar visíveis. Nas próximas visitas continua autenticada sem
repetir o processo, até sair ou ficar 14 dias sem usar.

**Why this priority**: É a porta de entrada: sem login individual nenhuma outra parte da feature funciona, e o login
compartilhado atual deixa de existir.

**Independent Test**: Com um usuário pré-cadastrado pelo email de uma conta GitHub de teste, fazer o login, navegar
pela aplicação, fechar e reabrir o navegador (continua autenticado), sair (volta para a tela de login).

**Acceptance Scenarios**:

1. **Given** um usuário cadastrado com status pendente cujo email é um email verificado da conta GitHub, **When**
   ele entra com o GitHub pela primeira vez, **Then** a conta GitHub fica vinculada ao usuário, o status passa a
   ativo e ele chega à aplicação autenticado.
2. **Given** um usuário já vinculado, **When** ele entra de novo com a mesma conta GitHub (mesmo que tenha trocado
   o email ou o nome de usuário no GitHub), **Then** é reconhecido pela conta vinculada e entra normalmente.
3. **Given** uma conta GitHub sem nenhum email verificado que corresponda a um usuário cadastrado, **When** ela
   tenta entrar, **Then** o acesso é recusado com a mensagem "Seu email do GitHub não está autorizado. Peça acesso a
   um administrador." e nenhuma conta é criada.
4. **Given** um email cadastrado que só aparece como **não verificado** na conta GitHub, **When** essa conta tenta
   entrar, **Then** o acesso é recusado como no cenário 3.
5. **Given** um usuário já vinculado à conta GitHub A, **When** uma conta GitHub B com o mesmo email verificado
   tenta entrar, **Then** o acesso é recusado com uma mensagem que explica que o email já está vinculado a outra
   conta GitHub.
6. **Given** um usuário desativado, **When** ele tenta entrar, **Then** o acesso é recusado com uma mensagem própria
   de conta desativada.
7. **Given** um usuário autenticado, **When** ele sai, **Then** a sessão é encerrada no servidor e qualquer nova
   requisição exige login.
8. **Given** uma pessoa não autenticada, **When** ela abre qualquer página da aplicação, **Then** é levada à tela de
   login e, depois de entrar, volta à página que tentou abrir.

---

### User Story 2 - Administrador gerencia quem tem acesso (Priority: P1)

Um administrador abre a área de usuários nas configurações, cadastra pessoas pelo email que elas usam no GitHub,
define se cada uma é administradora ou membro e pode desativar ou reativar contas. A pessoa cadastrada não recebe
email do sistema; o administrador a avisa por fora e ela simplesmente entra com o GitHub.

**Why this priority**: Sem cadastro prévio ninguém além do administrador inicial consegue entrar; desativar é o
mecanismo de tirar acesso.

**Independent Test**: Como administrador, cadastrar um email, ver o usuário como pendente, fazê-lo entrar (vira
ativo), promovê-lo a administrador, rebaixá-lo, desativá-lo (sessões e tokens dele param de funcionar na hora) e
reativá-lo.

**Acceptance Scenarios**:

1. **Given** um administrador, **When** ele cadastra um email novo com um papel, **Then** o usuário aparece na lista
   como pendente, com quem o cadastrou e quando.
2. **Given** um email já cadastrado (comparação sem diferenciar maiúsculas/minúsculas), **When** o administrador tenta
   cadastrá-lo de novo, **Then** o cadastro é recusado com mensagem de duplicidade.
3. **Given** um usuário pendente cadastrado com email errado, **When** o administrador corrige o email, **Then** o
   cadastro passa a valer para o novo email; para usuários ativos ou desativados o email não pode ser alterado.
4. **Given** um usuário ativo com sessões abertas e tokens de acesso pessoal, **When** um administrador o desativa,
   **Then** todas as sessões dele são encerradas e todos os tokens dele são revogados imediatamente, e as próximas
   requisições dele são recusadas.
5. **Given** um usuário desativado, **When** um administrador o reativa, **Then** ele pode entrar de novo com a mesma
   conta GitHub vinculada; os tokens revogados continuam revogados. Se ele nunca tinha entrado (sem conta GitHub
   vinculada), volta a pendente.
6. **Given** um membro, **When** ele tenta acessar a gestão de usuários (pela interface ou pela API), **Then** o
   acesso é negado.
7. **Given** o administrador inicial (root), **When** qualquer administrador tenta rebaixá-lo ou desativá-lo,
   **Then** a ação é recusada.
8. **Given** um usuário com histórico (entregas, cards, ações), **When** ele é desativado, **Then** o histórico
   permanece e continua mostrando esse usuário como autor.
9. **Given** um administrador, **When** ele abre a trilha de auditoria na área de usuários, **Then** vê os logins
   (aceitos e recusados, com motivo) e todas as ações de gestão de usuários, com autor, alvo e data.

---

### User Story 3 - Primeiro acesso numa instância nova ou migrada (Priority: P1)

O operador define na configuração da instância o email do administrador inicial (root) e as credenciais do
aplicativo GitHub. Ao subir, a instância cria esse administrador se ainda não houver nenhum; o root entra com o
GitHub e passa a cadastrar os demais. Numa instância que já usava o login compartilhado, a migração acontece num
único deploy.

**Why this priority**: Sem o root ninguém consegue entrar depois da troca; é o caminho da virada em produção.

**Independent Test**: Subir uma instância com banco vazio e o email do root configurado; conferir que o root existe
como administrador pendente, que ele entra com o GitHub e que reiniciar a instância não cria duplicatas. Subir sem o
email do root ou sem as credenciais do aplicativo e conferir que a instância se recusa a iniciar.

**Acceptance Scenarios**:

1. **Given** uma instância sem nenhum administrador e com o email do root configurado, **When** ela inicia, **Then**
   cria o usuário root como administrador pendente.
2. **Given** uma instância que já tem administrador, **When** ela reinicia (com o mesmo ou outro email de root
   configurado), **Then** nenhum usuário é criado ou alterado.
3. **Given** a configuração sem email do root ou sem as credenciais do aplicativo GitHub, **When** a instância tenta
   iniciar, **Then** ela não inicia e informa claramente o que falta.
4. **Given** uma instância que usava o login compartilhado e tinha tokens de acesso pessoal, **When** a nova versão é
   implantada, **Then** todos os tokens antigos deixam de funcionar, o login compartilhado deixa de ser aceito e o modo
   sem autenticação deixa de existir.

---

### User Story 4 - Escolher o repositório do projeto a partir do GitHub (Priority: P2)

Ao criar um projeto, em vez de digitar o endereço do repositório, o usuário escolhe numa lista os repositórios a que
tem acesso no GitHub e que estão liberados para o aplicativo do Agentic Dev. Se o repositório desejado não aparece,
a tela oferece um link para instalar ou configurar o aplicativo no GitHub. Só é possível criar o projeto com um
repositório ao qual o usuário tem acesso.

**Why this priority**: Elimina erros de digitação e garante que quem cria o projeto tem acesso ao repositório, mas o
login (US1–US3) entrega valor sem isso.

**Independent Test**: Com o aplicativo instalado em uma conta/organização de teste com alguns repositórios, abrir a
criação de projeto, ver a lista, buscar por nome, escolher um e criar o projeto; repetir com um usuário sem acesso
a um repositório e conferir a recusa.

**Acceptance Scenarios**:

1. **Given** um usuário autenticado e o aplicativo instalado em contas/organizações com repositórios a que ele tem
   acesso, **When** ele abre a criação de projeto, **Then** vê a lista desses repositórios e pode filtrar por nome.
2. **Given** que o repositório desejado não aparece, **When** o usuário procura uma saída, **Then** a tela mostra um
   link para instalar ou configurar o aplicativo no GitHub e, ao voltar, a lista pode ser atualizada.
3. **Given** um repositório escolhido, **When** o projeto é criado, **Then** o sistema confirma no momento da criação
   que o usuário tem acesso a ele; se não tiver (inclusive em chamadas diretas à API ou via MCP), a criação é recusada.
4. **Given** que a autorização do usuário no GitHub expirou e não pôde ser renovada, **When** ele abre a criação de
   projeto, **Then** a tela pede para "reautorizar GitHub", sem encerrar a sessão no Agentic Dev.
5. **Given** a criação de projeto, **When** o usuário procura um campo para digitar o endereço manualmente, **Then**
   esse campo não existe.

---

### User Story 5 - Aviso ao abrir projeto sem acesso ao repositório (Priority: P3)

Todos os usuários ativos veem todos os projetos. Ao abrir um projeto cujo repositório o usuário não consegue acessar
pelo GitHub, ele vê um aviso "você não tem acesso a este repositório no GitHub", mas continua podendo usar o projeto.

**Why this priority**: Informativo; ajuda a entender por que agentes ou PRs podem falhar para aquele usuário, sem
bloquear ninguém.

**Independent Test**: Abrir um projeto com repositório acessível (sem aviso) e outro com repositório inacessível
(com aviso); conferir que todas as telas do segundo continuam funcionando.

**Acceptance Scenarios**:

1. **Given** um projeto cujo repositório o usuário acessa, **When** ele abre o projeto, **Then** nenhum aviso aparece.
2. **Given** um projeto cujo repositório o usuário não acessa (ou que o aplicativo não enxerga), **When** ele abre o
   projeto, **Then** vê o aviso e continua com acesso total ao projeto no Agentic Dev.
3. **Given** um projeto criado antes desta feature, **When** ele é aberto, **Then** recebe o mesmo tratamento (aviso
   ou não), sem migração nem revalidação do cadastro.
4. **Given** que a verificação no GitHub falha temporariamente, **When** o usuário abre o projeto, **Then** a página
   abre normalmente, sem aviso de falta de acesso.

---

### User Story 6 - Tokens de acesso pessoal e MCP continuam funcionando, agora por usuário (Priority: P2)

Depois de entrar com o GitHub, o usuário gera tokens de acesso pessoal como antes e os usa na API e no endpoint MCP.
As ações feitas com o token aparecem como feitas por ele. O runner local continua conectando com o token do projeto
e criando PRs com as credenciais do GitHub da própria máquina.

**Why this priority**: Mantém as integrações existentes (MCP, automações) após a troca do login.

**Independent Test**: Logar, gerar um token, usá-lo num cliente MCP para consultar o usuário atual (retorna a conta
do GitHub vinculada) e criar um card; desativar o usuário e conferir que o token deixa de funcionar.

**Acceptance Scenarios**:

1. **Given** um usuário autenticado, **When** ele gera um token, **Then** o token pertence a ele e as ações feitas com
   ele são atribuídas a ele.
2. **Given** uma consulta ao usuário atual (pela interface, API ou MCP), **When** ela é feita, **Then** retorna a
   identidade do usuário (nome, login do GitHub, avatar, papel, permissões e forma de autenticação).
3. **Given** um runner conectado com o token do projeto, **When** a nova versão é implantada, **Then** ele continua
   conectando e executando como antes.

---

### Edge Cases

- **Email com maiúsculas/minúsculas diferentes**: o cadastro e a comparação com os emails do GitHub ignoram
  maiúsculas/minúsculas e espaços nas pontas.
- **Dois usuários cadastrados cujos emails pertencem à mesma conta GitHub**: no primeiro login, se mais de um usuário
  pendente corresponder aos emails verificados da conta, o login é recusado com "Há mais de um cadastro para esta
  conta GitHub. Procure um administrador.", nenhum vínculo é feito e a recusa vai para a auditoria; o administrador
  resolve desativando o cadastro excedente.
- **Conta GitHub já vinculada a outro usuário**: uma conta GitHub vincula-se a no máximo um usuário; tentativas de
  usá-la para outro usuário são recusadas.
- **Usuário desativado com o fluxo de login em andamento**: a verificação de status acontece na volta do GitHub; a
  sessão não é criada.
- **Fluxo de login adulterado ou expirado** (parâmetro de estado ausente, diferente ou reutilizado): recusado com
  mensagem genérica e opção de tentar de novo.
- **Usuário cancela a autorização no GitHub**: volta para a tela de login com mensagem neutra.
- **Usuário revoga a autorização do aplicativo no GitHub**: a sessão no Agentic Dev continua; o seletor e a
  verificação de repositório pedem "reautorizar GitHub".
- **GitHub indisponível**: o login novo falha com mensagem de indisponibilidade; sessões existentes continuam
  funcionando; o seletor mostra erro com opção de tentar de novo; o aviso de acesso ao abrir projeto simplesmente
  não aparece.
- **Sessão expirada ou encerrada no meio do uso**: a próxima ação leva à tela de login e, após entrar, volta à
  página em que o usuário estava.
- **Requisição de alteração vinda de outro site** usando o cookie do usuário: recusada.
- **Rebaixar o último administrador**: o root nunca pode ser rebaixado ou desativado, então sempre há ao menos um
  administrador.
- **Administrador desativa a si mesmo**: recusado (evita perda acidental de acesso).
- **Email do root alterado na configuração depois do primeiro boot**: ignorado; o root continua sendo o usuário
  criado originalmente.

---

## Requirements *(mandatory)*

### Functional Requirements

**Usuários e papéis**

- **FR-001**: O sistema MUST manter um cadastro de usuários com: email (único, sem diferenciar maiúsculas/minúsculas),
  conta GitHub vinculada (identificador imutável, único, vazio até o primeiro login), login do GitHub, nome, avatar,
  papel (administrador ou membro), status (pendente, ativo, desativado), quem cadastrou, data de cadastro e data do
  último login.
- **FR-002**: A identidade de todas as ações (interface, API, tokens, MCP) MUST passar a ser o usuário cadastrado,
  não mais um nome livre.
- **FR-003**: O sistema MUST ter os papéis administrador e membro. Administradores têm as permissões existentes de
  excluir entregas e gerenciar configurações e a nova permissão de gerenciar usuários; membros não têm nenhuma dessas.
- **FR-004**: A lista de administradores definida por configuração MUST deixar de existir; o papel passa a ser
  definido no cadastro do usuário.

**Administrador inicial (root)**

- **FR-005**: Ao iniciar, se não existir nenhum administrador, o sistema MUST criar um usuário administrador pendente
  com o email configurado para o root. A operação MUST ser idempotente.
- **FR-006**: O root MUST NOT poder ser rebaixado nem desativado por ninguém.
- **FR-007**: O sistema MUST se recusar a iniciar, com mensagem clara, se o email do root ou as credenciais do
  aplicativo GitHub não estiverem configurados.

**Login com GitHub**

- **FR-008**: O sistema MUST oferecer uma tela de login com a opção "Entrar com GitHub" e MUST levar à tela de login
  qualquer acesso não autenticado a páginas da aplicação, voltando à página original após o login.
- **FR-009**: O fluxo de autorização com o GitHub MUST ser protegido contra falsificação e interceptação (parâmetro de
  estado de uso único e verificador de código), e MUST recusar retornos com estado ausente, diferente, reutilizado
  ou expirado.
- **FR-010**: No primeiro login, o sistema MUST vincular a conta GitHub ao usuário pendente cujo email corresponda a
  **qualquer email verificado** da conta GitHub, e MUST mudar seu status para ativo. Emails não verificados MUST
  NOT ser considerados.
- **FR-011**: Após o vínculo, o sistema MUST reconhecer o usuário exclusivamente pela conta GitHub vinculada,
  independentemente de mudanças de email ou de login no GitHub, e MUST atualizar login, nome e avatar a cada login.
- **FR-012**: O sistema MUST recusar o login, com mensagens distintas, quando: nenhum usuário corresponde
  ("Seu email do GitHub não está autorizado. Peça acesso a um administrador."); o usuário está desativado; o email
  corresponde a um usuário já vinculado a outra conta GitHub; mais de um usuário pendente corresponde à conta
  ("Há mais de um cadastro para esta conta GitHub. Procure um administrador."). Em todos esses casos nenhum vínculo
  é feito e a recusa é registrada na auditoria (FR-024a).
- **FR-013**: O sistema MUST NOT criar usuários automaticamente no login.

**Sessão**

- **FR-014**: Um login bem-sucedido MUST criar uma sessão no servidor, identificada por um valor aleatório opaco
  num cookie inacessível a scripts, enviado só por conexão segura e não enviado em requisições de outros sites
  que alteram dados.
- **FR-015**: A sessão MUST expirar após 14 dias sem uso; cada uso renova o prazo.
- **FR-016**: O usuário MUST poder sair, o que encerra a sessão no servidor.
- **FR-017**: Requisições que alteram dados autenticadas por sessão MUST ser recusadas se não vierem da própria
  origem da aplicação (endereço público da instância ou origens de desenvolvimento configuradas). Requisições autenticadas por token de acesso pessoal ficam isentas dessa verificação.
- **FR-018**: O sistema MUST validar o status do usuário a cada requisição: sessões e tokens de usuários desativados
  MUST ser recusados.

**Gestão de usuários**

- **FR-019**: Administradores MUST poder listar usuários (com email, nome, login do GitHub, avatar, papel, status,
  quem cadastrou, data de cadastro e último login), cadastrar por email com papel, alterar o papel, desativar e
  reativar.
- **FR-019a**: Administradores MUST poder corrigir o email de um usuário **somente enquanto ele estiver pendente**,
  com a mesma validação de duplicidade do cadastro. Para usuários ativos ou desativados o email MUST NOT ser
  editável.
- **FR-020**: O sistema MUST NOT enviar email ao cadastrar usuários.
- **FR-021**: Desativar um usuário MUST encerrar imediatamente todas as suas sessões e revogar todos os seus tokens
  de acesso pessoal. Reativar MUST NOT restaurar tokens revogados.
- **FR-022**: Usuários MUST NOT ser excluídos; o histórico de ações MUST continuar atribuído a eles.
- **FR-023**: Um administrador MUST NOT poder desativar a si mesmo.
- **FR-024**: Membros MUST receber recusa por falta de permissão em qualquer operação de gestão de usuários.
- **FR-024a**: O sistema MUST registrar numa trilha de auditoria persistida, com autor, ação, usuário afetado, data
  e detalhes: logins bem-sucedidos, vínculo da conta GitHub no primeiro login, logins recusados (com o login do GitHub tentado e o motivo), saídas, cadastro de
  usuário, correção de email, mudança de papel, desativação, reativação e a criação automática do root. A trilha MUST ser somente
  leitura e MUST ficar visível apenas a administradores, na área de usuários, da mais recente para a mais antiga.

**Acesso a repositórios do GitHub**

- **FR-025**: O aplicativo GitHub MUST pedir apenas leitura dos emails da conta e leitura de metadados de
  repositórios; MUST NOT pedir acesso a conteúdo, pull requests nem receber eventos do GitHub.
- **FR-026**: O sistema MUST guardar a autorização do usuário no GitHub de forma criptografada, renová-la
  automaticamente quando expirar e, se a renovação falhar, manter a sessão no Agentic Dev e pedir "reautorizar
  GitHub" apenas onde o acesso a repositórios é necessário.
- **FR-027**: A criação de projeto MUST apresentar um seletor com os repositórios acessíveis ao usuário dentro das
  instalações do aplicativo, com filtro por nome e link para instalar/configurar o aplicativo no GitHub. A
  criação MUST NOT aceitar endereço digitado manualmente.
- **FR-028**: A criação de projeto (por interface, API ou MCP) MUST ser recusada se, no momento da criação, o usuário
  não tiver acesso ao repositório escolhido pelo GitHub.
- **FR-029**: Ao abrir um projeto, o sistema MUST mostrar o aviso "você não tem acesso a este repositório no GitHub"
  quando o usuário não tiver acesso, sem bloquear o uso. O resultado da verificação MAY ser reaproveitado por
  alguns minutos. Falhas na verificação MUST NOT gerar o aviso.
- **FR-030**: Todos os usuários ativos MUST continuar vendo todos os projetos, independentemente de acesso no GitHub.
- **FR-031**: Projetos existentes MUST NOT ser migrados nem revalidados.

**Compatibilidade e migração**

- **FR-032**: Tokens de acesso pessoal e o endpoint MCP MUST continuar funcionando como hoje, agora pertencendo a um
  usuário cadastrado.
- **FR-033**: A conexão do runner com o token do projeto e a criação de PRs pelas credenciais locais do runner MUST
  permanecer inalteradas.
- **FR-033a**: Registros de autoria criados a partir desta feature (ex.: quem arquivou ou excluiu uma entrega) MUST
  referenciar o usuário. Registros anteriores MUST preservar o nome original em texto, sem conversão nem atribuição
  a usuários, e a interface MUST exibi-los como "<nome> (legado)".
- **FR-034**: A migração MUST invalidar todos os tokens de acesso pessoal existentes (eles são apagados, pois não
  pertencem a nenhum usuário), porque o login compartilhado não permite saber a qual pessoa cada um pertence.
- **FR-035**: O login compartilhado por usuário e senha e o modo sem autenticação (usuário fixo `local`) MUST deixar
  de existir, sem nenhuma forma de contorno ativável por configuração.
- **FR-036**: A consulta ao usuário atual MUST retornar o usuário cadastrado (identificador, nome, login do GitHub,
  avatar, email, papel, permissões e forma de autenticação).

### Key Entities *(include if feature involves data)*

- **Usuário**: pessoa autorizada a usar a instância. Email único, vínculo opcional com uma conta GitHub (imutável
  após o primeiro login), papel, status, quem cadastrou e datas. Nunca é excluído.
- **Sessão**: login ativo de um usuário num navegador. Pertence a um usuário, tem validade deslizante de 14 dias e
  pode ser encerrada pelo próprio usuário (sair) ou pelo sistema (desativação).
- **Autorização GitHub do usuário**: credenciais de acesso ao GitHub em nome do usuário, guardadas criptografadas,
  com validade curta e renovação automática. Usadas só para listar e verificar repositórios.
- **Evento de auditoria**: registro imutável de um evento de segurança — tipo, autor (usuário ou sistema), usuário
  afetado (quando houver), login do GitHub tentado e motivo (em recusas) e data. Mantido indefinidamente.
- **Token de acesso pessoal** (existente): passa a pertencer a um Usuário em vez de a um nome livre.
- **Projeto** (existente): continua com o endereço do repositório; projetos novos só com repositório verificado.

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um usuário pré-cadastrado conclui o primeiro login em menos de 1 minuto, sem ajuda.
- **SC-002**: 100% das tentativas de login de contas GitHub sem email verificado cadastrado são recusadas, e nenhuma
  conta é criada por elas.
- **SC-003**: Após desativar um usuário, 100% das requisições seguintes dele (sessão ou token) são recusadas, já na
  primeira tentativa.
- **SC-004**: Um administrador cadastra um novo usuário em menos de 30 segundos.
- **SC-005**: 100% das ações registradas a partir da virada identificam a pessoa real que as executou.
- **SC-006**: Nenhum projeto novo é criado com repositório ao qual o criador não tem acesso no GitHub.
- **SC-007**: A virada em produção é feita num único deploy, e o root consegue entrar em até 5 minutos após o deploy.
- **SC-008**: Uma falha de renovação da autorização GitHub nunca encerra a sessão do usuário no Agentic Dev.
- **SC-009**: Integrações existentes (cliente MCP, runner) voltam a funcionar após a virada só com a geração de um
  novo token pessoal (MCP) ou sem nenhuma ação (runner).

---

## Assumptions

- O GitHub é o único provedor de identidade; não há login por senha, Google ou outros.
- Haverá dois aplicativos GitHub: um para produção (instância no Render) e outro para desenvolvimento local, com
  retorno apenas para `localhost`. Um ambiente de desenvolvimento hospedado fica para uma próxima entrega.
- Produção e desenvolvimento usam bancos separados. No banco de desenvolvimento só o root é criado automaticamente;
  os demais usuários são cadastrados manualmente. A mesma conta GitHub pode estar vinculada nos dois ambientes.
- Os testes automatizados autenticam criando usuário e sessão diretamente no banco de teste e simulam o GitHub; não
  existe atalho de autenticação ativável por configuração.
- A interface web é servida pela mesma origem da API, então o cookie de sessão não depende de configuração entre
  origens.
- Quem cria e configura os aplicativos GitHub e os instala nas contas/organizações é o operador da instância.
- O volume é de uma equipe pequena (dezenas de usuários); não há requisitos especiais de escala.
- As mensagens e a interface seguem em português, como o resto da aplicação.

## Out of Scope

- Ações do servidor no GitHub em nome do usuário (abrir PRs, comentar, ler código).
- Entregar credenciais do GitHub ao runner; o runner continua usando as credenciais locais.
- Restringir a visibilidade de projetos pelo acesso no GitHub.
- Autorização OAuth para o endpoint MCP (continua só com token pessoal).
- Controle de acesso fino (além de administrador/membro).
- Ambiente de desenvolvimento hospedado.
- Envio de email (convites, notificações).
- Exclusão de usuários.
