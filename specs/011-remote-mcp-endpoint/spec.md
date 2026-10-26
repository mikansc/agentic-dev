# Feature Specification: Endpoint MCP remoto do Agentic Dev

**Feature Branch**: `011-remote-mcp-endpoint`

**Created**: 2026-10-25

**Status**: Draft

**Input**: User description: "Endpoint MCP remoto (Streamable HTTP) em /mcp no backend, reutilizando os personal
access tokens (agd_pat_…). Objetivo: permitir que qualquer agente/cliente MCP com suporte a HTTP use as mesmas 36
operações do agentic-mcp sem instalar nada localmente."

---

## Contexto atual

A feature 010 entregou o servidor MCP do Agentic Dev como um **processo local**: o cliente MCP (Claude Code,
Claude Desktop, Cursor…) o inicia na máquina do desenvolvedor, e ele acessa a instância na nuvem com o token de
acesso pessoal do usuário. A própria 010 registrou o endpoint remoto como "versão futura" (Clarifications, Q1).

O modelo local tem dois limites:

- só atende clientes capazes de executar um programa na máquina do usuário — agentes rodando em servidores, em
  ambientes de nuvem ou em ferramentas que só aceitam um endereço não conseguem usá-lo;
- cada usuário precisa ter o instalador de pacotes Python (`uv`) e manter sua cópia do servidor atualizada.

Esta feature publica as mesmas operações num **endereço da própria instância do Agentic Dev**, de modo que um
cliente MCP só precise da URL e do token para se conectar.

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Conectar um assistente ao Agentic Dev só com URL e token (Priority: P1)

O desenvolvedor gera um token de acesso pessoal na interface web e registra no seu cliente MCP o endereço MCP da
instância (ex.: `https://sua-instancia.onrender.com/mcp`) junto com o token. Sem instalar nada, o assistente
passa a enxergar as mesmas operações do servidor local e as executa em nome do dono do token, com as mesmas
regras da interface web.

**Why this priority**: É o objetivo da feature: tornar o Agentic Dev acessível a qualquer agente capaz de falar
MCP pela rede, inclusive os que não podem executar processos locais.

**Independent Test**: Com uma instância rodando e um token "leitura e escrita", configurar um cliente MCP
apontando para o endereço remoto, listar as operações (as mesmas 36 da feature 010), consultar o usuário atual e
criar um card numa entrega; conferir na interface web que o card existe e foi criado pelo dono do token.

**Acceptance Scenarios**:

1. **Given** um token válido de escopo "leitura e escrita", **When** o cliente se conecta ao endereço remoto e
   pede a lista de operações, **Then** recebe as mesmas operações, com os mesmos nomes, parâmetros e descrições
   do servidor local.
2. **Given** um token válido, **When** o assistente consulta o usuário atual, **Then** a resposta identifica o
   dono do token.
3. **Given** um token válido de escopo "leitura e escrita", **When** o assistente executa uma operação de escrita
   permitida ao dono (ex.: criar um card), **Then** a alteração é aplicada e aparece na interface web como feita
   por esse usuário.
4. **Given** uma operação recusada pelas regras de negócio (ex.: avançar uma entrega sem aprovar a fase),
   **When** o assistente a executa pelo endereço remoto, **Then** recebe a mesma recusa, com a mesma categoria e
   mensagem que receberia pelo servidor local.

---

### User Story 2 - Acesso protegido pelo token e pelo seu escopo (Priority: P1)

O endereço remoto fica exposto na internet, então só um token de acesso pessoal válido abre a porta, e o escopo
do token limita o que pode ser feito. Revogar ou deixar expirar o token corta o acesso imediatamente.

**Why this priority**: Sem isso o endpoint seria uma porta aberta para os dados e ações de todos os projetos; é
pré-requisito para publicar a US1.

**Independent Test**: Chamar o endereço remoto sem token, com token inválido, com credenciais de login da
interface, com token "somente leitura" tentando escrever, e com um token revogado no meio do uso; conferir cada
recusa.

**Acceptance Scenarios**:

1. **Given** uma requisição sem credencial, com token inexistente, expirado ou revogado, **When** ela chega ao
   endereço remoto, **Then** é recusada como não autenticada, sem executar nenhuma operação, e a resposta indica
   que o esquema esperado é um token do tipo Bearer.
2. **Given** uma requisição com as credenciais de login da interface web (usuário e senha), **When** ela chega ao
   endereço remoto, **Then** é recusada como não autenticada: só tokens de acesso pessoal valem ali.
3. **Given** um token de escopo "somente leitura", **When** o assistente executa uma consulta, **Then** ela é
   atendida; **When** executa uma operação de escrita, **Then** recebe a recusa "sem permissão" com o mesmo
   código do servidor local (token somente leitura), e nada é alterado.
4. **Given** um assistente usando um token, **When** o usuário revoga esse token na interface web, **Then** a
   requisição seguinte ao endereço remoto é recusada como não autenticada.
5. **Given** um token de um usuário sem permissão de administrador, **When** o assistente tenta uma operação
   restrita a administradores, **Then** recebe a mesma recusa que receberia pela interface.

---

### User Story 3 - Vários usuários e agentes ao mesmo tempo (Priority: P2)

Vários desenvolvedores (e vários agentes de um mesmo desenvolvedor) usam o endereço remoto simultaneamente, cada
um com seu token. Cada chamada é executada exatamente como o dono do seu token, e uma reinicialização da
instância não exige que ninguém reconfigure ou "reconecte" seu cliente.

**Why this priority**: Um único endereço compartilhado só é confiável se nunca misturar identidades; é o risco
de segurança mais sutil da feature. A resiliência a reinícios importa porque a hospedagem atual reinicia e
hiberna a instância.

**Independent Test**: Disparar chamadas simultâneas com tokens de dois usuários diferentes e conferir que cada
resposta e cada alteração pertencem ao dono do token correspondente; reiniciar a instância entre duas chamadas
do mesmo cliente e conferir que a segunda funciona sem reconfiguração.

**Acceptance Scenarios**:

1. **Given** dois usuários com tokens distintos, **When** seus assistentes chamam operações ao mesmo tempo,
   **Then** cada resposta reflete apenas o dono do token usado naquela chamada, e cada alteração é atribuída ao
   usuário certo.
2. **Given** um cliente que já usou o endereço remoto, **When** a instância é reiniciada e o cliente faz uma nova
   chamada, **Then** a chamada é atendida normalmente (após o tempo de retomada da instância), sem novo cadastro
   nem troca de token.

---

### User Story 4 - O operador decide se o endpoint fica ligado (Priority: P3)

Quem hospeda a instância pode desligar o endereço remoto por configuração, mantendo a interface web, a API e o
servidor MCP local funcionando normalmente.

**Why this priority**: Dá ao operador uma forma simples de reduzir a superfície exposta (ou reagir a um
incidente) sem novo deploy de código.

**Independent Test**: Subir a instância com o endpoint desligado e conferir que o endereço remoto não responde
como MCP, enquanto a interface web, a API e o servidor local continuam funcionando.

**Acceptance Scenarios**:

1. **Given** a configuração padrão, **When** a instância sobe, **Then** o endereço remoto está ativo.
2. **Given** o endpoint desligado por configuração, **When** um cliente chama o endereço remoto, **Then** recebe
   "não encontrado", e a interface web, a API e o servidor MCP local seguem funcionando.

---

### Edge Cases

- **Endereço com ou sem barra final** (`/mcp` e `/mcp/`): ambos devem ser atendidos diretamente, sem exigir que
  o cliente siga redirecionamentos.
- **Instância hibernada**: a primeira chamada após a hibernação pode demorar o tempo de retomada da hospedagem;
  ela deve ser atendida, não perdida, e a documentação deve avisar sobre essa espera.
- **Requisição malformada** (corpo que não é uma mensagem MCP válida): recusada com erro de protocolo, sem
  executar operação nem expor detalhes internos.
- **Token revogado durante uma chamada em andamento**: a chamada em andamento pode terminar; a seguinte é
  recusada.
- **Endereço remoto acessado por um navegador**: não abre a interface web nem pede login da interface; responde
  como não autenticado.
- **Tentativa de usar o token para gerenciar tokens pelo MCP**: continua impossível, como na feature 010.
- **Segredos nas respostas**: o endereço remoto aplica as mesmas regras do servidor local — nenhuma resposta traz
  o token do runner, e o token usado nunca aparece em respostas nem em logs.
- **Rota da interface web com o mesmo prefixo**: o endereço `/mcp` tem precedência sobre as rotas da interface
  web servida pela mesma instância.

## Requirements *(mandatory)*

### Functional Requirements

**Disponibilidade e paridade**

- **FR-001**: A instância do Agentic Dev MUST oferecer um endereço MCP remoto em `/mcp`, no mesmo domínio da
  interface web e da API, acessível por clientes MCP que usam o transporte HTTP padrão do protocolo.
- **FR-002**: O endereço remoto MUST oferecer exatamente o mesmo conjunto de operações do servidor MCP local
  (feature 010), com os mesmos nomes, parâmetros, descrições, instruções iniciais e indicações de leitura,
  escrita ou ação destrutiva.
- **FR-003**: Cada operação MUST produzir pelo endereço remoto o mesmo resultado que produz pelo servidor local
  para o mesmo usuário e o mesmo estado: mesmas regras de negócio, paginação, truncamento de textos, remoção de
  segredos, exigência de confirmação explícita e categorias/mensagens de erro (`nao_encontrado`, `validacao`,
  `conflito`, `sem_permissao`, `nao_autenticado`, `indisponivel`).
- **FR-004**: O servidor MCP local MUST continuar funcionando como hoje, sem mudança na sua configuração nem no
  seu comportamento.

**Autenticação e permissões**

- **FR-005**: Toda requisição ao endereço remoto MUST apresentar um token de acesso pessoal válido no cabeçalho
  de autorização, no formato Bearer; caso contrário MUST ser recusada como não autenticada antes de qualquer
  operação.
- **FR-006**: A recusa por falta de autenticação MUST indicar ao cliente que o esquema esperado é Bearer, e MUST
  NOT disparar a janela de login do navegador.
- **FR-007**: Credenciais de login da interface web e o acesso sem credencial do modo local sem login MUST NOT
  dar acesso ao endereço remoto.
- **FR-008**: Cada operação MUST ser executada com a identidade e as permissões do dono do token usado naquela
  requisição — nunca com mais permissões que esse usuário.
- **FR-009**: Um token de escopo "somente leitura" MUST poder executar todas as consultas, e toda operação de
  escrita feita com ele MUST ser recusada como `sem_permissao` com o mesmo código usado pela API e pelo servidor
  local, sem alterar nada.
- **FR-010**: Token expirado ou revogado MUST ser recusado na requisição seguinte à expiração ou revogação.
- **FR-011**: O uso de um token pelo endereço remoto MUST atualizar o registro de último uso desse token exibido
  na interface web, como já acontece pela API.
- **FR-012**: O token MUST NOT aparecer em respostas, mensagens de erro ou logs.

**Concorrência e operação**

- **FR-013**: Chamadas simultâneas com tokens de usuários diferentes MUST ser isoladas: nenhuma resposta, dado ou
  alteração pode ser atribuído a um usuário diferente do dono do token da chamada.
- **FR-014**: O endereço remoto MUST NOT depender de estado de conexão guardado na instância: cada chamada é
  autossuficiente, de modo que reinícios e hibernações não exijam reconfiguração nem reconexão manual do
  cliente.
- **FR-015**: O endereço remoto MUST funcionar no deploy atual de serviço único (a mesma instância que serve a
  interface web e a API), sem novo serviço a hospedar.
- **FR-016**: O operador MUST poder desligar o endereço remoto por uma variável de configuração
  (`AGENTIC_MCP_HTTP_ENABLED`), ligado por padrão; desligado, o endereço MUST responder "não encontrado" e o
  restante da instância MUST seguir funcionando.
- **FR-017**: O endereço remoto MUST atender tanto `/mcp` quanto `/mcp/` sem redirecionamento, e MUST ter
  precedência sobre as rotas da interface web.
- **FR-018**: O endereço remoto MUST aceitar requisições destinadas ao domínio público da instância; proteções do
  protocolo contra acesso a partir de outros domínios MUST NOT bloquear o uso legítimo pelo domínio configurado.

**Documentação**

- **FR-019**: O README MUST documentar a conexão remota: endereço, cabeçalho com o token, exemplos de
  configuração para os clientes MCP mais comuns (linha de comando do Claude Code e o formato JSON de
  configuração), diferenças em relação ao servidor local, e o aviso sobre a demora da primeira chamada após a
  hibernação da instância.
- **FR-020**: A decisão de arquitetura (endereço na própria instância, sem estado de conexão, permissões
  aplicadas pela API, autenticação por token de acesso pessoal e OAuth fora do escopo) MUST ser registrada num
  ADR.

### Key Entities *(include if feature involves data)*

- **Token de acesso pessoal**: já existe (feature 010). Esta feature não cria campos nem estados novos; apenas
  passa a aceitá-lo também no endereço remoto, com o mesmo escopo, validade, revogação e registro de último uso.
- **Chamada MCP remota**: uma requisição autossuficiente ao endereço remoto, que carrega seu próprio token e é
  executada como o dono dele. Não é persistida.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Um desenvolvedor com um token em mãos conecta um cliente MCP ao endereço remoto e executa a
  primeira consulta em menos de 2 minutos, sem instalar nenhum software.
- **SC-002**: 100% das operações oferecidas pelo servidor local estão disponíveis pelo endereço remoto, e uma
  bateria de testes que executa cada operação pelos dois caminhos obtém resultados equivalentes em 100% dos
  casos.
- **SC-003**: 100% das requisições sem token válido, com credenciais da interface ou com token revogado/expirado
  são recusadas sem executar operação; 100% das escritas com token "somente leitura" são recusadas sem alterar
  dados.
- **SC-004**: Em um teste com pelo menos 50 chamadas simultâneas alternando tokens de usuários diferentes, 0
  respostas ou alterações são atribuídas ao usuário errado.
- **SC-005**: Com a instância ativa, uma consulta pelo endereço remoto responde em tempo comparável ao da mesma
  consulta pela API (no máximo 1 segundo a mais para 95% das consultas).
- **SC-006**: Após um reinício da instância, 100% dos clientes já configurados voltam a funcionar sem nenhuma
  ação do usuário.
- **SC-007**: A suíte de testes existente do servidor MCP local continua passando sem alteração de
  comportamento.

## Assumptions

- **Fora do escopo**: autorização via OAuth 2.1 (necessária para os conectores de claude.ai e ChatGPT, que não
  aceitam um token fixo), limite de requisições específico para o endereço remoto, e eventos/progresso enviados
  pelo servidor durante uma operação. As operações atuais são todas de pergunta e resposta.
- O conjunto de operações, as regras de negócio e os formatos de erro são os da feature 010 e de seu contrato
  (`specs/010-agentic-dev-mcp-server/contracts/mcp-tools.md`); esta feature não acrescenta nem altera operações.
- Os tokens de acesso pessoal, seus escopos, validade, revogação e a página de tokens da interface são os da
  feature 010 (ADR-0007); nenhuma mudança na interface web é necessária além da documentação.
- O endereço remoto é servido pela mesma instância hospedada (Render) que já serve a interface e a API, sobre
  HTTPS fornecido pela hospedagem. O plano gratuito hiberna a instância; a demora da primeira chamada é aceita e
  documentada.
- Clientes que só aceitam programas locais (como o arquivo de configuração do Claude Desktop) continuam usando o
  servidor local.
- Os detalhes técnicos levantados para o planejamento estão em [notes-for-plan.md](./notes-for-plan.md).
