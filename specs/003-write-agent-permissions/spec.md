# Feature Specification: Agentes com Escrita Conseguem Gravar no Repositório

**Feature Branch**: `003-write-agent-permissions`

**Created**: 2026-10-24

**Status**: Ready for Planning

**Input**: User description: "Agentes com permissão de escrita (can_write) devem conseguir efetivamente escrever no repositório quando executados pelo runner em modo headless (claude -p). Hoje o comando padrão do runner só adiciona flags para bloquear ferramentas de edição em agentes sem escrita; para agentes com can_write nenhum modo de permissão é passado, então o Claude Code nega Write/Edit e a maioria dos comandos Bash, pois não há ninguém para aprovar. Evidência em produção: execução de 2026-10-24 22:38 do agente "Definição técnica" (can_write=true, command=NULL) terminou com status success mas relatou que a escrita de specs/003-github-oauth-login/spec.md e comandos de shell (ls specs, mkdir) foram negados. A mudança deve: (1) conceder permissão de edição a agentes com can_write e definir como comandos de shell necessários são liberados; (2) manter o comportamento atual de agentes sem escrita (bloqueio + WorkspaceGuard revertendo alterações); (3) tornar visível quando um agente teve pedidos de permissão negados, em vez de marcar a execução como sucesso silencioso; (4) continuar respeitando comandos customizados por agente e AGENTIC_AGENT_COMMAND."

---

## Contexto

A feature 002 (catálogo de agentes) criou a opção "pode gravar no repositório" e prometeu, no FR-013a, que um agente com essa opção ligada PODE alterar o repositório. Na prática isso não acontece. O runner executa os agentes sem ninguém para aprovar pedidos de permissão. Por isso, toda escrita de arquivo e quase todo comando de shell é negado, mesmo para agentes com a opção ligada.

O problema apareceu em produção em 2026-10-24. O agente "Definição técnica", com escrita ligada e sem comando personalizado, rodou na fase Technical Decisions. Ele não conseguiu criar a spec nem rodar comandos simples como listar uma pasta, e a execução foi registrada como **sucesso** sem nenhum aviso.

Esta feature corrige a lacuna entre o que o cadastro do agente promete e o que o runner entrega.

## Clarifications

### Session 2026-10-24

- Q: Quais comandos de shell um agente com escrita pode executar sem aprovação? → A: Só uma lista fixa de comandos seguros, igual para todos os agentes com escrita: git local, gerenciadores de pacote e testes do projeto (FR-003).
- Q: Qual o status de uma execução com escrita que teve ações negadas? → A: Falha. A execução não avança o card nem a fase (FR-007).

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Agente com escrita grava arquivos de fato (Priority: P1)

Como tech lead, quando ligo "pode gravar no repositório" em um agente, quero que ele consiga criar, alterar e apagar arquivos no meu repositório local durante a execução, sem que eu precise aprovar nada manualmente.

**Why this priority**: É o defeito relatado. Sem isso, nenhum agente de implementação (coluna `Doing`) nem de geração de artefatos (specs, ADRs) funciona, e a opção do cadastro não tem efeito.

**Independent Test**: Executar uma fase com um agente com escrita ligada cujo prompt peça para criar um arquivo novo em uma pasta nova. Ao final, o arquivo existe no repositório local com o conteúdo pedido.

**Acceptance Scenarios**:

1. **Given** um agente com "pode gravar no repositório" ligado e sem comando personalizado, **When** ele é executado e pede para criar `specs/<nova-pasta>/spec.md`, **Then** a pasta e o arquivo existem no repositório ao final da execução.
2. **Given** o mesmo agente, **When** ele pede para alterar um arquivo existente, **Then** a alteração permanece no repositório ao final.
3. **Given** o mesmo agente, **When** ele precisa de comandos de shell para trabalhar (listar pastas, criar diretórios, consultar o histórico do git, fazer commit local, instalar dependências, rodar os testes do projeto), **Then** esses comandos são executados sem aprovação manual (FR-002 e FR-003).
5. **Given** o mesmo agente, **When** ele tenta um comando fora da lista de comandos seguros (ex.: push do git ou um comando arbitrário), **Then** o comando é negado e a execução falha com o aviso de permissão negada (FR-003 e FR-007).
4. **Given** um agente com escrita ligada, **When** ele termina, **Then** sua resposta final é enviada ao app como a de qualquer outro agente (mantém o FR-013a da 002).

---

### User Story 2 - Negação de permissão fica visível (Priority: P1)

Como desenvolvedor, quando um agente tem um pedido de permissão negado durante a execução, quero ver isso no histórico da execução, com quais ações foram negadas, em vez de a execução aparecer como um sucesso comum.

**Why this priority**: O defeito só foi descoberto lendo o texto da resposta do agente. Uma execução marcada como sucesso que não fez o trabalho pode avançar o card no Kanban (`auto_advance`) e esconder o erro.

**Independent Test**: Executar um agente cujo prompt peça uma ação que a regra de permissões não libera. A execução mostra um aviso de "permissão negada" que lista a ação negada.

**Acceptance Scenarios**:

1. **Given** um agente qualquer, **When** uma ou mais ações dele são negadas por falta de permissão, **Then** a execução registra um aviso de permissão negada com a lista das ações negadas (ferramenta e alvo, ex.: "Write specs/003-x/spec.md", "Bash mkdir specs/003-x").
2. **Given** uma execução com ações negadas, **When** o usuário abre o histórico da execução no app, **Then** o aviso aparece junto da resposta do agente, no mesmo lugar dos avisos já existentes (tentativa de escrita, entrada truncada).
3. **Given** um agente **com** escrita ligada que teve ações negadas, **When** a execução termina, **Then** a execução fica com status de falha, os passos seguintes não rodam e o card ou a fase não avança automaticamente (FR-007).
4. **Given** um agente **sem** escrita que tentou gravar e teve a ação negada, **When** a execução termina, **Then** isso aparece como aviso, sem mudar o status da execução, porque o bloqueio é o comportamento esperado.

---

### User Story 3 - Agentes sem escrita continuam protegidos (Priority: P1)

Como desenvolvedor, quero que os agentes sem "pode gravar no repositório" continuem sem conseguir deixar alterações no meu repositório, exatamente como hoje.

**Why this priority**: É a garantia central da 002. A correção para os agentes com escrita não pode abrir brecha para os demais.

**Independent Test**: Repetir o teste independente da História 3 da 002: um agente sem escrita, com prompt que pede para criar um arquivo, deixa o repositório idêntico ao de antes e gera o aviso de tentativa de escrita.

**Acceptance Scenarios**:

1. **Given** um agente sem escrita, **When** ele é executado, **Then** as ferramentas de edição continuam bloqueadas e qualquer alteração no repositório é desfeita ao final, com aviso (FR-012 e FR-013 da 002).
2. **Given** um agente sem escrita, **When** ele é executado, **Then** ele não recebe nenhuma das permissões extras concedidas aos agentes com escrita.

---

### User Story 4 - Comandos personalizados continuam funcionando (Priority: P2)

Como desenvolvedor que configurou um comando próprio, quero que meu comando continue sendo usado como está, sem que o runner o altere.

**Why this priority**: Protege quem já usa um comando personalizado (por agente ou no runner). Afeta menos gente que as histórias P1.

**Independent Test**: Configurar um agente com comando personalizado e um runner com modelo de comando próprio. Conferir que os comandos executados são os configurados.

**Acceptance Scenarios**:

1. **Given** um agente com comando personalizado no cadastro, **When** ele é executado, **Then** o runner usa exatamente esse comando, sem acrescentar flags de permissão.
2. **Given** um runner iniciado com um modelo de comando próprio que usa o marcador de flags de ferramentas, **When** um agente com escrita é executado, **Then** o marcador recebe as permissões de escrita. Para um agente sem escrita, recebe os bloqueios de hoje.
3. **Given** um runner com modelo de comando próprio que não usa o marcador de flags de ferramentas, **When** qualquer agente é executado, **Then** o comando é executado como configurado, e a responsabilidade pelas permissões fica com quem configurou.

---

### Edge Cases

- **Agente com escrita roda fora de um repositório git:** o comportamento de escrita não muda. O runner já avisa que não é um repositório git e pula o checkout.
- **Duas execuções ao mesmo tempo:** os jobs continuam serializados (um por vez no mesmo repositório), então um agente com escrita nunca grava enquanto o guard de um agente sem escrita está restaurando arquivos.
- **A ferramenta do agente não informa negações:** com comando personalizado ou ferramenta diferente, o runner pode não ter como saber se algo foi negado. Nesse caso nenhum aviso de permissão negada é gerado, e o comportamento é o de hoje.
- **Muitas ações negadas:** a lista do aviso mostra no máximo 20 ações, com a contagem total, para não poluir o histórico.
- **Agente com escrita tenta sair do repositório** (gravar fora da pasta do repositório): a gravação fora do repositório não é liberada automaticamente e aparece como ação negada.
- **Execução cancelada:** as ações negadas até o cancelamento não precisam ser registradas. Vale o status de cancelado.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Um agente com "pode gravar no repositório" ligado, executado com o comando padrão do runner, DEVE conseguir criar, alterar e apagar arquivos dentro do repositório local sem aprovação manual.
- **FR-002**: Um agente com escrita ligada DEVE conseguir executar, sem aprovação manual, comandos de shell somente leitura dentro do repositório (listar e ler arquivos, consultar o estado e o histórico do git) e criar diretórios.
- **FR-003**: Além dos comandos do FR-002, os agentes com escrita DEVEM poder executar, sem aprovação manual, apenas uma lista fixa de comandos seguros, definida no runner e igual para todos os agentes com escrita: operações locais do git (inclusive commit), gerenciadores de pacote do projeto e os comandos de teste e lint do projeto. Qualquer comando fora da lista DEVE ser negado e entrar no aviso do FR-006.
- **FR-003a**: A lista do FR-003 NÃO DEVE incluir comandos que publiquem ou enviem algo para fora da máquina, como push do git ou publicação de pacotes. Esses envios continuam sendo feitos pelas ações de coluna.
- **FR-003b**: A lista do FR-003 DEVE ficar documentada na ajuda do runner (FR-012). Mudar a lista exige uma nova versão do runner; não há configuração por agente nesta feature.
- **FR-004**: As permissões extras dos FR-001 a FR-003 NÃO DEVEM valer para gravações fora da pasta do repositório.
- **FR-005**: Agentes sem escrita DEVEM manter exatamente o comportamento atual: ferramentas de edição bloqueadas, alterações desfeitas ao final e aviso de tentativa de escrita (FR-012 e FR-013 da 002). Eles NÃO DEVEM receber nenhuma das permissões dos FR-001 a FR-003.
- **FR-006**: Quando a ferramenta do agente informar ações negadas por permissão, a execução DEVE registrar um aviso de "permissão negada" com a quantidade e a lista das ações negadas (ferramenta e alvo), limitada a 20 itens.
- **FR-007**: Quando um agente **com** escrita tiver uma ou mais ações negadas, a execução DEVE terminar com status de **falha**, com um erro que indique a negação de permissão, além do aviso do FR-006. Como qualquer falha de passo, isso impede os passos seguintes do pipeline e o avanço automático do card ou da fase. A resposta final do agente continua guardada e visível no histórico.
- **FR-008**: Quando um agente **sem** escrita tiver ações de escrita negadas, a execução DEVE registrar o aviso do FR-006 sem mudar seu status.
- **FR-009**: O aviso de permissão negada DEVE aparecer no app no mesmo lugar dos avisos de execução já existentes.
- **FR-010**: Um agente com comando personalizado no cadastro DEVE ser executado com esse comando, sem nenhuma flag de permissão acrescentada pelo runner.
- **FR-011**: Um modelo de comando do runner configurado pelo desenvolvedor DEVE continuar sendo respeitado. O marcador de flags de ferramentas, quando presente, DEVE receber as permissões de escrita para agentes com escrita e os bloqueios atuais para agentes sem escrita.
- **FR-012**: A ajuda do runner e a documentação de deploy DEVEM explicar quais permissões o marcador de flags concede em cada caso, para quem monta um modelo de comando próprio.
- **FR-013**: A mudança DEVE ser registrada em um ADR que corrija a decisão do ADR-0001 da 002 de que um modo de permissão não era necessário.

### Key Entities *(include if feature involves data)*

- **Execução de Agente** (existente, da 002): passa a poder ter um aviso do tipo "permissão negada", com quantidade e lista de ações negadas. Nenhum atributo novo além dos avisos é necessário.
- **Aviso de execução** (existente): ganha o tipo "permissão negada", ao lado de "tentativa de escrita" e "entrada truncada".
- **Ação negada**: ferramenta pedida pelo agente e alvo (arquivo ou comando). Só existe dentro do aviso, sem cadastro próprio.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Reexecutar a fase Technical Decisions da delivery "Autenticação via GitHub" com o agente "Definição técnica" (escrita ligada) gera a spec no repositório, sem nenhuma aprovação manual.
- **SC-002**: 100% das execuções de agentes com escrita em que alguma ação foi negada terminam com status de falha e com o aviso de permissão negada no histórico. Nenhuma avança o card ou a fase automaticamente.
- **SC-003**: O teste independente da História 3 da 002 (agente sem escrita tenta criar arquivo) continua passando: repositório idêntico ao de antes e aviso presente em 100% das execuções.
- **SC-004**: Um agente com comando personalizado executa exatamente o comando cadastrado, conferido caractere por caractere em teste.
- **SC-005**: Um desenvolvedor consegue entender, só pela ajuda do runner, quais permissões cada tipo de agente recebe, sem ler o código.

## Assumptions

- O runner continua rodando na máquina do desenvolvedor, contra um clone local, e a pessoa que liga "pode gravar no repositório" aceita que o agente altere esse clone sem pedir aprovação a cada ação.
- A ferramenta de agente padrão (Claude Code em modo não interativo) informa, no resultado da execução, as ações negadas por permissão. Para outras ferramentas e comandos personalizados, a detecção de negações não é garantida (ver Edge Cases).
- Nenhuma mudança de banco de dados é necessária: os avisos já são guardados como lista na execução do agente, e um tipo novo de aviso cabe nessa estrutura.
- O status "sucesso" de uma execução continua controlando o avanço automático do card e da fase (`auto_advance`), como definido na constituição.
- Push e abertura de PR não fazem parte desta feature. Eles continuam sendo feitos pelas ações de coluna que já existem, não pelo agente.
- Esta feature só corrige o defeito. A delivery "Autenticação via GitHub" que ficou parada vai ser reexecutada depois da correção, sem relação de código com esta feature.
