# Feature Specification: Simulador Local do GitHub para Autenticação e Automação por IA

**Feature Branch**: `036-local-github-mock`

**Created**: 2026-12-08

**Status**: Draft

**Input**: User description: "Permitir que ferramentas de IA consigam abrir o aplicativo rodando localmente e realizar tarefas sem depender da autenticação externa no GitHub, por meio de um simulador local do GitHub integrado opcionalmente à própria instância para manter o menor número possível de intervenções na base de código." (decisões fechadas em sessão de grilling)

## Clarifications

### Session 2026-12-08

- Q1: Como abstrair a autenticação via GitHub localmente com a menor intervenção possível nas regras existentes da plataforma? → A: Por meio de um simulador local das respostas do GitHub integrado opcionalmente à própria instância, mantendo intactos os fluxos reais de login, sessão, permissões, auditoria e interface.
- Q2: Como o simulador local deve ser ativado e protegido para nunca ser habilitado fora do ambiente local? → A: Desligado por padrão, ativado apenas por configuração explícita da instância, recusando a inicialização da aplicação caso o endereço público configurado não aponte estritamente para um endereço local de loopback (`localhost`, `127.0.0.1` ou `::1`).
- Q3: Como deve funcionar a entrada no aplicativo para uma ferramenta de IA quando o simulador estiver ativo? → A: Ao abrir o aplicativo e acionar "Entrar com GitHub" na tela de login, o simulador aprova e redireciona instantaneamente de volta para a plataforma sem exibir tela intermediária nem exigir credenciais externas, concluindo o fluxo real de criação de sessão em um único clique.
- Q4: Qual identidade de usuário o simulador deve representar? → A: O administrador raiz já cadastrado na instância (ou outro usuário pré-cadastrado indicado por configuração opcional), reaproveitando o identificador de conta GitHub já vinculado quando existir — para preservar máquinas de execução local (Runners), tokens e preferências da pessoa usuária — e evitando conflito futuro de vínculo caso o usuário ainda nunca tenha entrado pelo GitHub real.
- Q5: De onde o simulador deve obter dados de repositórios, permissões de acesso, rótulos e issues? → A: Automaticamente a partir dos projetos já cadastrados na instância somados a um arquivo opcional de dados simulados, aprovando consultas de acesso a qualquer repositório válido e respondendo listas vazias por padrão para rótulos e issues quando não houver dados simulados configurados.
- Q6: As configurações obrigatórias existentes da instância ou a interface visual devem mudar quando o simulador estiver ativo? → A: Não — todas as configurações obrigatórias atuais permanecem exigidas, e a interface web não sofre nenhuma alteração visual (sem selos extras, alterações no menu de usuário ou mudanças no formulário de novo projeto).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Autenticar ferramentas de IA localmente em um clique sem depender do GitHub externo (Priority: P1)

Uma pessoa desenvolvedora executando a plataforma em sua máquina local ativa o modo de simulação local do GitHub para que um agente ou ferramenta automatizada de navegação possa abrir o aplicativo, autenticar-se e inspecionar ou operar funcionalidades. A ferramenta de IA abre o endereço local da plataforma, é direcionada normalmente à tela de login, aciona o botão "Entrar com GitHub" e entra imediatamente na aplicação autenticada como o usuário local alvo — sem sair para a internet, sem enfrentar desafios de autenticação multifator ou CAPTCHA do provedor externo e exercitando exatamente o mesmo ciclo de sessão, cookies e auditoria usado em produção.

**Why this priority**: É a porta de entrada indispensável da feature: sem concluir o login localmente sem intervenção humana no provedor externo, ferramentas automatizadas de IA ficam bloqueadas na tela inicial e não conseguem acessar a aplicação.

**Independent Test**: Subir a instância localmente com o simulador habilitado, abrir o aplicativo em uma sessão limpa de navegador (ou ferramenta automatizada), clicar em "Entrar com GitHub" e verificar que o usuário entra imediatamente autenticado na página inicial com sessão válida, podendo navegar, recarregar a página e encerrar a sessão normalmente.

**Acceptance Scenarios**:

1. **Given** a instância local iniciada com o simulador do GitHub habilitado e um administrador raiz existente, **When** uma ferramenta de IA abre a aplicação sem sessão ativa e aciona "Entrar com GitHub" na tela de login, **Then** o fluxo de autorização redireciona instantaneamente de volta à aplicação e estabelece uma sessão autenticada real para o administrador raiz, levando-o à tela solicitada sem exigir credenciais externas.
2. **Given** uma configuração opcional indicando o email de outro usuário ativo ou pendente pré-cadastrado na instância, **When** o login é realizado com o simulador habilitado, **Then** a sessão autenticada é aberta em nome desse usuário específico, respeitando seu papel (administrador ou membro) e suas permissões na plataforma.
3. **Given** um usuário local que já havia feito login anteriormente com sua conta real do GitHub (possuindo máquinas de Runner, tokens pessoais e histórico associados ao seu cadastro), **When** o login ocorre pelo simulador local para esse mesmo usuário, **Then** a plataforma reconhece o mesmo cadastro existente sem erro de divergência de conta e mantém visíveis todas as máquinas de Runner e recursos pertencentes a ele.
4. **Given** uma sessão aberta por meio do simulador local, **When** a ferramenta de IA ou pessoa usuária aciona a opção "Sair" no menu da conta, **Then** a sessão atual é encerrada normalmente e a aplicação retorna à tela de login padrão, mantendo a interface idêntica ao comportamento de produção.

---

### User Story 2 - Operar tarefas, projetos, repositórios e issues localmente pelo fluxo real da plataforma (Priority: P1)

Depois de entrar no aplicativo local, a ferramenta de IA precisa executar tarefas reais dentro da plataforma: abrir projetos existentes, criar e mover cards no Kanban, disparar execuções de agentes em cards, conversas de Discover e etapas de Épicos, além de abrir fluxos de criação de projeto ou consulta de issues. Como todas essas ações validam acesso ao repositório ou consultam dados do GitHub em nome do usuário logado, o simulador local responde a essas verificações de forma transparente e consistente com os projetos cadastrados na instância, permitindo que a IA execute fluxos completos de ponta a ponta até mesmo sem conexão externa.

**Why this priority**: Entrar na aplicação não basta se as ações principais (como disparar agentes em cards, refinar épicos ou abrir seletores dependentes do GitHub) falharem logo em seguida por falta de autorização válida no GitHub.

**Independent Test**: Autenticar-se via simulador local em uma instância sem acesso à internet (ou sem autorização real do GitHub), disparar a execução de um card/turno de Discover em um projeto existente, abrir o modal "Novo projeto" verificando a listagem dos repositórios conhecidos localmente e abrir a tela de importação de issues verificando resposta limpa sem erro de autorização.

**Acceptance Scenarios**:

1. **Given** uma ferramenta de IA autenticada via simulador local e um projeto cadastrado com um Runner disponível, **When** a IA dispara um agente (movendo ou executando um card no Kanban, iniciando uma ideia no Discover ou executando etapas de um Épico), **Then** a verificação de permissão sobre o repositório do projeto é aprovada pelo simulador local e o trabalho é despachado normalmente sem solicitar reautorização do GitHub.
2. **Given** uma instância local com projetos já cadastrados (e opcionalmente repositórios adicionais definidos em arquivo de dados simulados), **When** o usuário ou ferramenta de IA abre o seletor de repositórios no modal "Novo projeto" ou cria/atualiza um projeto via API, **Then** o simulador lista esses repositórios como acessíveis e confirma o acesso a qualquer endereço de repositório GitHub válido.
3. **Given** uma autorização simulada cuja validade inicial expirou durante o uso prolongado da instância local, **When** a plataforma solicita a renovação automática da autorização ao simulador, **Then** o simulador emite novos tokens válidos de forma transparente sem interromper a operação nem exigir novo login.
4. **Given** um projeto aberto com o simulador habilitado sem arquivo de dados simulados configurado, **When** a ferramenta de IA acessa a listagem de rótulos ou busca de issues do GitHub daquele projeto, **Then** a consulta conclui com sucesso retornando listas vazias (ou retorna os rótulos e issues correspondentes quando houver arquivo de dados simulados configurado), sem erro de permissão ou indisponibilidade.

---

### User Story 3 - Bloquear ativação fora de ambiente local e preservar integridade de contas ao alternar modos (Priority: P1)

Uma equipe mantém a mesma base de código tanto para desenvolvimento local quanto para ambientes compartilhados ou de produção, e desenvolvedores alternam localmente entre o uso normal conectado ao GitHub real e o uso com o simulador local habilitado. A plataforma impede que o simulador suba por engano em qualquer ambiente cujo endereço público não seja estritamente local, mantém desativada qualquer rota de simulação quando o modo está desligado e garante que usar o simulador em um banco local recém-criado não impeça a pessoa desenvolvedora de vincular sua conta real do GitHub posteriormente ao desligar o simulador.

**Why this priority**: Protege a segurança da plataforma contra exposição acidental de autenticação simulada em ambientes remotos e evita que o desenvolvedor corrompa seu cadastro local ao alternar entre o modo simulado e o GitHub real.

**Independent Test**: Tentar iniciar a instância com o simulador habilitado apontando o endereço público para um domínio remoto (confirmando falha imediata na inicialização), verificar que com o simulador desligado as rotas de simulação não existem, e realizar um login simulado em um usuário pendente seguido de reinicialização sem simulador e login real via GitHub (confirmando vínculo bem-sucedido sem erro de conta divergente).

**Acceptance Scenarios**:

1. **Given** o modo de simulação do GitHub habilitado na configuração, **When** a instância tenta iniciar com um endereço público cujo host não seja `localhost`, `127.0.0.1` ou `::1`, **Then** a aplicação recusa a inicialização imediatamente com mensagem de erro explícita indicando que o simulador só é permitido em execução local.
2. **Given** o modo de simulação do GitHub desabilitado (valor padrão), **When** a instância é iniciada em qualquer ambiente, **Then** nenhum endpoint do simulador fica acessível e todo o fluxo de autenticação e consulta ao GitHub opera exclusivamente contra o provedor oficial.
3. **Given** um banco local novo onde um usuário ainda pendente (nunca vinculado ao GitHub real) entrou pela primeira vez usando o simulador local, **When** a pessoa desenvolvedora desliga o simulador, reinicia a instância e realiza o login com sua conta real do GitHub correspondente ao mesmo email, **Then** a conta real do GitHub é vinculada normalmente ao usuário sem ser bloqueada por conflito de conta vinculada anteriormente.
4. **Given** uma pessoa desenvolvedora que utilizou o simulador local (gravando uma autorização simulada) e depois desligou o simulador mantendo a sessão aberta, **When** a plataforma consulta o GitHub real e a autorização simulada é recusada pelo provedor oficial, **Then** a plataforma descarta a autorização inválida conforme o comportamento padrão existente e solicita apenas a reautorização com o GitHub real quando necessário, sem falhas inesperadas.

---

### Edge Cases

- **Usuário alvo desativado na instância**: se o email configurado para o simulador corresponder a um usuário com status desativado, o fluxo real de login da plataforma recusa a entrada com a mensagem padrão de conta desativada, preservando as regras de controle de acesso existentes.
- **Email configurado no simulador inexistente no cadastro de usuários**: se o email opcional configurado para o simulador não corresponder a nenhum usuário pré-cadastrado na instância, a tentativa de login é recusada pelo fluxo padrão de email não autorizado, sem criar usuários automaticamente.
- **Parâmetros de segurança OAuth inválidos ou ausentes**: mesmo em modo simulado, o retorno do login continua validando estado de proteção contra falsificação e prova de troca de código (PKCE); callbacks adulterados ou sem cookie de fluxo válido continuam sendo recusados normalmente.
- **Projeto com URL de repositório em formato SSH ou com sufixo `.git`**: ao derivar a lista de repositórios disponíveis a partir dos projetos locais ou responder consultas de acesso a um repositório específico, o simulador interpreta corretamente tanto URLs HTTPS quanto SSH do GitHub, expondo metadados canônicos consistentes.
- **Arquivo opcional de dados simulados ausente ou malformado**: se um caminho de arquivo opcional de dados simulados for configurado mas o arquivo não existir ou contiver estrutura inválida, a instância falha de forma clara na inicialização (ou informa erro legível de configuração) em vez de falhar silenciosamente durante o uso.
- **Interface visual inalterada**: páginas, barra de navegação, menu do usuário e modal de criação de projeto não exibem selos extras, botões paralelos de login nem campos adicionais exclusivos do modo simulado, garantindo que ferramentas de IA interajam exatamente com a mesma interface de produção.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A plataforma MUST oferecer uma configuração explícita, desabilitada por padrão, para ativar um simulador local do GitHub integrado à própria instância sem exigir a execução de processos ou serviços auxiliares externos.
- **FR-002**: Na inicialização, quando o simulador local do GitHub estiver habilitado, a plataforma MUST validar que o host do endereço público configurado da instância seja estritamente local (`localhost`, `127.0.0.1` ou `::1`), abortando a inicialização imediatamente caso contrário e emitindo um aviso explícito nos registros de inicialização quando ativo.
- **FR-003**: Quando o simulador local do GitHub estiver desabilitado, a plataforma MUST manter todas as rotas do simulador inexistentes/inacessíveis e direcionar 100% das operações de autenticação e consulta de dados ao provedor oficial do GitHub.
- **FR-004**: A ativação do simulador local MUST manter inalteradas todas as exigências atuais das demais configurações obrigatórias da instância, bem como preservar integralmente a interface web existente sem introduzir elementos visuais, botões alternativos de login ou campos exclusivos de desenvolvimento.
- **FR-005**: Com o simulador habilitado, o fluxo padrão de "Entrar com GitHub" MUST redirecionar ao endpoint local de autorização do simulador, que MUST aprovar automaticamente a solicitação e redirecionar imediatamente de volta ao callback padrão da plataforma preservando o parâmetro de estado e o vínculo com o desafio de segurança do fluxo.
- **FR-006**: O simulador local MUST suportar a troca de código de autorização por tokens de acesso e de renovação (validando o verificador PKCE quando um desafio tiver sido enviado na autorização) e MUST suportar a renovação de tokens expirados, permitindo que a plataforma crie sessões e armazene autorizações pelo mesmo fluxo utilizado em produção.
- **FR-007**: Ao responder consultas de perfil e emails do usuário autenticado, o simulador local MUST representar o administrador raiz da instância por padrão — ou o usuário correspondente a um email opcional configurado — retornando o email do usuário como primário e verificado.
- **FR-008**: Quando o usuário representado pelo simulador já possuir um identificador de conta GitHub real vinculado no cadastro da instância, o simulador MUST reutilizar esse mesmo identificador (e seus dados básicos de perfil existentes) para evitar conflito de conta e preservar o vínculo com suas máquinas de Runner e tokens; quando o usuário ainda não possuir conta GitHub real vinculada, o vínculo temporário usado durante a simulação MUST ser limpo ao iniciar a instância com o simulador desabilitado, garantindo que um login real futuro no GitHub possa vincular a conta oficial sem bloqueio.
- **FR-009**: O simulador local MUST responder às consultas de detalhes de repositório aprovando o acesso a qualquer combinação válida de proprietário e repositório consultada pela plataforma, utilizando o branch padrão do projeto correspondente cadastrado localmente quando existir (ou `main` como padrão), de modo que verificações de acesso na criação/edição de projetos e no despacho de agentes sejam aprovadas sem chamadas externas.
- **FR-010**: O simulador local MUST responder às consultas de instalações e repositórios acessíveis listando automaticamente os repositórios derivados dos projetos já cadastrados na instância, deduplicados por nome completo do repositório.
- **FR-011**: O simulador local MUST responder às consultas de rótulos de repositório e busca de issues do GitHub retornando coleções vazias válidas por padrão, evitando erros de permissão ou indisponibilidade durante a navegação por ferramentas de IA.
- **FR-012**: A plataforma MUST aceitar opcionalmente a indicação de um arquivo local de dados simulados capaz de complementar ou sobrescrever repositórios, rótulos e issues retornados pelo simulador local, validando sua leitura de forma clara caso configurado.

### Key Entities *(include if feature involves data)*

- **Configuração de Simulação Local do GitHub**: Conjunto de parâmetros opcionais de execução local que governa se o simulador está ativo, qual email de usuário cadastrado deve ser representado no login simulado (padrão: administrador raiz) e, opcionalmente, qual arquivo local fornece dados extras de repositórios, rótulos e issues.
- **Identidade Simulada de Usuário GitHub**: Representação derivada de um usuário existente na instância (id da conta GitHub real já vinculada ou identificador sintético temporário de simulação, login, nome, avatar e email verificado) entregue pelo simulador durante o fluxo de autenticação.
- **Catálogo Simulado de Repositórios e Issues**: Visão combinada dos repositórios extraídos dos projetos já existentes na instância com eventuais repositórios, rótulos e issues declarados em arquivo opcional de dados simulados.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Uma ferramenta automatizada de IA consegue abrir a aplicação local em uma sessão limpa, autenticar-se clicando em "Entrar com GitHub" e chegar à tela principal autenticada em menos de 3 segundos e com apenas 1 clique, sem qualquer interação com serviços externos na internet.
- **SC-002**: 100% dos fluxos locais que dependem de verificação de acesso ou consulta ao GitHub (despacho de cards no Kanban, conversas no Discover, etapas de Épicos, listagem de repositórios no modal de novo projeto e abertura da busca de issues) executam sem erros de autorização do GitHub com o simulador ativo, mesmo com a máquina totalmente desconectada da internet.
- **SC-003**: 100% das tentativas de iniciar a aplicação com o simulador habilitado apontando para um endereço público não local falham imediatamente antes de aceitar conexões, garantindo zero risco de ativação acidental em produção.
- **SC-004**: 100% dos usuários locais — tanto os que já haviam vinculado sua conta real do GitHub antes quanto os que usaram primeiro o simulador em banco novo — conseguem alternar entre o modo simulado e o login oficial do GitHub sem perder acesso às suas máquinas de Runner e sem sofrer bloqueio permanente por divergência de conta vinculada.
- **SC-005**: Nenhuma diferença visual ou estrutural é introduzida nas telas da interface web entre a execução com o simulador ativo e a execução padrão conectada ao GitHub oficial.

## Assumptions

- A ferramenta de IA utilizada localmente (como agentes com automação de navegador) é capaz de seguir redirecionamentos padrão do navegador e clicar no botão "Entrar com GitHub" exibido na tela de login quando ainda não possui cookie de sessão.
- O usuário que será representado pelo simulador local (por padrão o administrador raiz criado automaticamente na subida da instância, ou outro usuário indicado por email) já existe como cadastro ativo ou pendente na instância; o simulador não altera a regra de negócio da plataforma que exige pré-cadastro de usuários.
- Operações realizadas diretamente pelas máquinas do Local Runner sobre repositórios Git (como clonar código, criar branches ou abrir/verificar pull requests via ferramentas locais instaladas na máquina do desenvolvedor) continuam utilizando as credenciais Git/GitHub locais da própria máquina do Runner e estão fora do escopo do simulador da aplicação central.
