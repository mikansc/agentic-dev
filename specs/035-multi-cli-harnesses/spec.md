# Feature Specification: Suporte Extensível a Múltiplos Harnesses CLI

**Feature Branch**: `035-multi-cli-harnesses`

**Created**: 2026-12-01

**Status**: Draft

**Input**: User description: "Permitir o cadastro pré-definido em código de múltiplos harnesses de linha de comando (além do Claude e das chamadas diretas de API da plataforma), começando pelo Antigravity (agy), com o mínimo possível de configuração na mão da pessoa usuária, seleção centralizada no Catálogo de Modelos, detecção automática de disponibilidade no Runner e máxima compatibilidade com Runners já em operação."

## Clarifications

### Session 2026-12-01

- Q1: Onde deve viver a escolha do harness de linha de comando? → A: No Catálogo de Modelos (o usuário escolhe o harness ao cadastrar o modelo, e o agente continua selecionando apenas o modelo, sem configuração adicional no agente).
- Q2: Quais harnesses de linha de comando entram já nesta primeira entrega? → A: Arquitetura extensível por registro pré-cadastrado na plataforma (sem painel de criação de harnesses) + entrega de `claude` e `agy` como harnesses de linha de comando, mantendo o modo exclusivo de chamadas diretas da plataforma (`litellm`).
- Q3: Como novos harnesses de linha de comando se relacionam com Perfis de Provedor e chamadas internas da plataforma (normalização estruturada)? → A: De forma declarativa por harness — cada harness define se não usa Perfil de Provedor, se aceita opcionalmente para determinados provedores ou se o exige, quais credenciais encaminha à execução e se participa das chamadas internas da plataforma (`agy` usa exclusivamente o login local da ferramenta e não participa das chamadas internas da plataforma; `claude` mantém o comportamento atual).
- Q4: Como a plataforma identifica quais ferramentas de linha de comando estão disponíveis em cada máquina do Runner? → A: Detecção automática dos executáveis disponíveis no ambiente da máquina, reportada ao conectar e reavaliada sob demanda, com roteamento inteligente na plataforma e zero configuração manual durante a instalação do Runner.
- Q5: Como tratar identificadores repetidos entre harnesses diferentes e agentes sem modelo escolhido? → A: A unicidade do identificador passa a ser por combinação de harness e identificador (mantendo o título único no catálogo); agentes sem modelo definido continuam executando no harness `claude` por retrocompatibilidade.
- Q6: Como reagir quando há máquina online com o repositório clonado, mas nenhuma máquina da pessoa usuária possui todos os harnesses exigidos por um trabalho (inclusive cadeias mistas na mesma coluna)? → A: Falhar/recusar imediatamente o despacho com mensagem clara informando qual(is) harness(es) está(ão) ausente(s), em vez de deixar o trabalho travado indefinidamente em fila.
- Q7: Como aplicar permissões de leitura/escrita, política de comandos e bloqueio de ferramentas destrutivas da plataforma em ferramentas de linha de comando com controles distintos dos do Claude? → A: Tradução de melhor esforço específica por adaptador de harness para os controles nativos de cada ferramenta, combinada à proteção obrigatória do diretório de trabalho que reverte qualquer alteração deixada por agentes somente leitura.
- Q8: Como estruturar o contrato de metadados dos harnesses e a compatibilidade com Runners em operação? → A: A plataforma fornece dinamicamente a lista e as regras dos harnesses para a interface (eliminando listas fixas manuais na interface), e Runners da versão anterior continuam operando normalmente para trabalhos que usam apenas `claude`, enquanto trabalhos com novos harnesses exigem um Runner atualizado que reporte aquele harness.
- Q9: Onde e como os harnesses devem ficar visíveis na interface? → A: Com indicações discretas em três pontos — na lista de máquinas do Runner (exibindo os harnesses detectados em cada máquina conectada), no Catálogo de Modelos (exibindo o harness do modelo) e no seletor de modelo do Agente (listando todos os modelos de linha de comando com identificação do harness, sem bloquear a configuração se o Runner estiver offline).
- Q10: Como se comportam comandos personalizados em agentes e a sobrescrita de comando do Runner? → A: O comando personalizado do agente continua funcionando como alternativa independente de harness (não exige a presença do binário do harness no roteamento e trata a saída de forma genérica); a sobrescrita de comando na inicialização do Runner fica restrita ao harness `claude` por retrocompatibilidade.
- Q11: Qual o nível de integração de sessões, acompanhamento em tempo real e consumo para novos harnesses (como o `agy`)? → A: Reaproveitamento integral do acompanhamento atual de execuções, retomada de sessões (no Discover e na recuperação de handoff, invalidando a sessão automaticamente ao trocar de harness entre turnos) e registro unificado de consumo (tokens, duração, etapas, ferramentas e cálculo de custo pelos preços do catálogo), sem alterar a estrutura do Painel de Consumo nesta entrega.
- Q12: Quando o Runner deve reavaliar os harnesses disponíveis caso a pessoa usuária instale uma nova ferramenta com o Runner já rodando? → A: Na conexão/reconexão inicial e também sempre que a ação "Verificar agora" for acionada pela interface, sem varredura contínua em segundo plano.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cadastrar modelos de diferentes harnesses CLI sem configuração técnica extra (Priority: P1)

Uma pessoa administradora acessa o Catálogo de Modelos para disponibilizar modelos executados por outro harness de linha de comando pré-cadastrado na plataforma — como o Antigravity (`agy`) — ao lado dos modelos já existentes do Claude e dos modelos exclusivos da plataforma. Ao selecionar o harness na criação do modelo, o formulário se adapta automaticamente às regras daquele harness (por exemplo, ocultando ou dispensando a seleção de Perfil de Provedor quando o harness utiliza apenas autenticação local), sem exigir que a pessoa usuária cadastre comandos, flags ou integrações manuais. Em seguida, qualquer pessoa gestora de projeto seleciona esse modelo em um Agente da mesma forma que já faz hoje, identificando discretamente a qual harness cada opção pertence.

**Why this priority**: É o ponto central da proposta de valor: destravar a plataforma para múltiplos harnesses de linha de comando mantendo a experiência simples, declarativa e sem painel complexo de configuração de ferramentas.

**Independent Test**: Cadastrar um modelo associado ao harness `agy` (inclusive reutilizando um identificador já cadastrado em outro harness, com título distinto), confirmar que o formulário não exige nem permite vincular Perfil de Provedor incompatível, atribuir esse modelo a um Agente de projeto e confirmar que modelos exclusivos de chamadas diretas da plataforma continuam bloqueados para agentes.

**Acceptance Scenarios**:

1. **Given** uma pessoa administradora criando um novo modelo no Catálogo de Modelos, **When** ela abre a seleção de tipo de execução (harness), **Then** a lista exibe dinamicamente todos os harnesses pré-cadastrados na plataforma (`claude`, `agy` e chamadas exclusivas da plataforma), com descrição clara do comportamento de cada um.
2. **Given** a escolha do harness `agy` na criação do modelo, **When** o formulário atualiza suas regras, **Then** não é exigido nem aplicado Perfil de Provedor (o modelo utiliza exclusivamente o login local da ferramenta) e as opções exclusivas de extração estruturada da plataforma não interferem no cadastro.
3. **Given** já existir no catálogo um modelo com determinado identificador vinculado a um harness (por exemplo, `litellm` ou `claude`), **When** a pessoa administradora cadastra outro modelo com o mesmo identificador porém vinculado a um harness diferente (por exemplo, `agy`) e com título distinto, **Then** o cadastro é aceito normalmente; tentar cadastrar a mesma combinação de harness e identificador é recusado com mensagem clara.
4. **Given** modelos cadastrados nos harnesses `claude`, `agy` e exclusivo da plataforma, **When** alguém cria ou edita um Agente de projeto, **Then** o seletor de modelos lista todos os modelos compatíveis com execução em linha de comando (`claude` e `agy`) exibindo discretamente o harness de cada opção, exclui modelos exclusivos da plataforma e não bloqueia o salvamento mesmo que nenhum Runner com aquele harness esteja online no momento.
5. **Given** um Agente de projeto sem modelo explicitamente selecionado ("modelo padrão"), **When** esse agente é executado, **Then** ele continua executando no harness `claude`, preservando o comportamento de todos os agentes pré-existentes sem exigir recadastro.

---

### User Story 2 - Executar agentes de diferentes harnesses no Runner com observabilidade, sessões e segurança (Priority: P1)

Uma pessoa desenvolvedora move um card no Kanban, executa uma ação de geração de cards de um épico ou conduz uma conversa no Discover/Refinamento Técnico utilizando um agente configurado com modelo `agy`. O Runner executa a ferramenta correspondente de forma não interativa no diretório isolado do trabalho, exibe o progresso e chamadas de ferramentas em tempo real na interface, respeita o modo de escrita ou somente leitura (revertendo automaticamente qualquer modificação no repositório quando o agente não tem permissão de escrita), preserva a continuidade de sessão entre turnos do Discover e na tentativa de recuperação de handoff, e registra o consumo de tokens e custo calculado pelos preços do catálogo.

**Why this priority**: Garante que novos harnesses não sejam integrações de segunda classe — eles precisam funcionar de ponta a ponta em todos os fluxos agênticos do produto (Kanban, Épicos, Discover e Refinamento Técnico) com a mesma segurança e visibilidade.

**Independent Test**: Executar um card com agente `agy` somente leitura (verificando proteção contra alterações no repositório), um card com agente `agy` com escrita, e dois turnos seguidos de Discover com `agy` (verificando retomada de sessão e invalidação automática ao trocar o agente para um modelo `claude`), confirmando acompanhamento em tempo real e registro de consumo em todos os casos.

**Acceptance Scenarios**:

1. **Given** um agente configurado com modelo do harness `agy` e uma máquina do Runner conectada com o `agy` disponível, **When** um card, geração de cards de épico ou turno de Discover é despachado, **Then** o Runner aciona o adaptador do `agy` no diretório isolado do trabalho, transmite o texto e as chamadas de ferramentas em tempo real e conclui a etapa com a resposta final extraída.
2. **Given** um agente `agy` configurado em modo somente leitura (sem permissão de escrita), **When** ele executa em um card, geração de cards ou Discover, **Then** o adaptador aplica as restrições nativas disponíveis na ferramenta (incluindo restrições da política de comandos e bloqueio de ações destrutivas da plataforma, na medida suportada pela ferramenta) e a proteção de repositório reverte automaticamente qualquer arquivo alterado ao fim da execução, registrando aviso quando houver tentativa de escrita.
3. **Given** uma conversa de Discover ou Refinamento Técnico com agente `agy`, **When** a pessoa usuária envia uma segunda mensagem no mesmo fluxo, **Then** o Runner retoma a sessão anterior da conversa usando o identificador de sessão devolvido pelo `agy`; se o agente mudar para um modelo de outro harness (por exemplo, de `agy` para `claude`), a sessão anterior é descartada automaticamente e o turno inicia uma nova sessão levando o histórico da conversa.
4. **Given** uma coluna do Kanban produtora de handoff cujo último agente utiliza `agy` e retorna um handoff inválido na primeira resposta, **When** a sessão do `agy` está disponível, **Then** o Runner realiza a retomada única em modo somente leitura para reparar o handoff exatamente como faz no `claude`, somando o consumo das tentativas.
5. **Given** a conclusão de uma execução com `agy` que informa contagem de tokens e duração sem informar custo monetário, **When** o modelo possui preços cadastrados no Catálogo de Modelos, **Then** a plataforma registra os tokens, duração, etapas e calcula automaticamente o custo com base nos preços do catálogo.

---

### User Story 3 - Detectar disponibilidade no Runner e rotear trabalhos automaticamente entre máquinas (Priority: P2)

Uma pessoa desenvolvedora possui uma ou mais máquinas de Runner conectadas (por exemplo, uma máquina de trabalho com `claude` e `agy`, e outra apenas com `claude`). Ela não precisa configurar manualmente quais harnesses cada máquina suporta durante o setup do Runner: ao conectar, o Runner detecta automaticamente quais ferramentas pré-cadastradas estão instaladas na máquina e informa à plataforma. Na página de Runners, a pessoa visualiza os harnesses disponíveis em cada máquina. Ao disparar um trabalho, a plataforma escolhe automaticamente uma máquina que possua tanto o repositório quanto todos os harnesses exigidos pelos passos daquele trabalho — e informa imediatamente com clareza caso nenhuma máquina online tenha o harness necessário.

**Why this priority**: Elimina configuração repetitiva na máquina local, previne falhas silenciosas ou travamentos em fila quando falta uma ferramenta CLI e permite convivência heterogênea entre máquinas e versões do Runner.

**Independent Test**: Conectar duas máquinas (uma apenas com `claude` e outra com `claude` + `agy`), confirmar a exibição dos harnesses na tela de Runners, despachar uma coluna com cadeia mista (`agy` seguido de `claude`) confirmando que cai exclusivamente na máquina com ambos, e despachar um trabalho `agy` com apenas a máquina sem `agy` online confirmando recusa/falha imediata com mensagem indicando o harness ausente.

**Acceptance Scenarios**:

1. **Given** uma máquina com o Runner configurado e os executáveis das ferramentas CLI instalados no ambiente do sistema, **When** o Runner se conecta ou reconecta à plataforma, **Then** ele detecta automaticamente quais harnesses pré-cadastrados estão disponíveis na máquina sem exigir nenhuma etapa extra no setup e os exibe na tela de Runners da pessoa usuária.
2. **Given** um Runner já em execução no qual a pessoa usuária acabou de instalar uma nova ferramenta CLI (por exemplo, `agy`), **When** ela aciona "Verificar agora" na interface, **Then** o Runner reavalia os harnesses disponíveis no ambiente e atualiza a lista exibida na plataforma sem precisar ser reiniciado.
3. **Given** um trabalho cujos passos utilizam múltiplos harnesses em sequência (por exemplo, passo 1 com `agy` e passo 2 com `claude`), **When** o trabalho é despachado e o usuário possui duas máquinas com o repositório (uma com ambos os harnesses e outra apenas com `claude`), **Then** a plataforma roteia o trabalho exclusivamente para a máquina que possui todos os harnesses exigidos.
4. **Given** o usuário possui ao menos uma máquina online com o repositório clonado, mas nenhuma máquina online possui todos os harnesses exigidos pelo trabalho, **When** o trabalho tenta ser despachado, **Then** o trabalho não fica travado em fila aguardando indefinidamente: ele falha ou é recusado imediatamente com mensagem clara indicando qual(is) harness(es) não estão disponíveis nas máquinas conectadas.
5. **Given** o usuário possui uma máquina A com o repositório clonado mas sem o harness exigido, e uma máquina B online com o harness exigido mas sem o clone do repositório, **When** o trabalho é disparado, **Then** o fluxo de espera e confirmação de clone é oferecido apenas para máquinas compatíveis com o harness exigido (máquina B), e nunca oferece clonar em uma máquina incapaz de rodar o trabalho.

---

### User Story 4 - Preservar compatibilidade com Runners em operação e comandos personalizados (Priority: P2)

Uma equipe atualiza a plataforma antes de atualizar todas as máquinas de Runner dos desenvolvedores, e alguns projetos ainda utilizam agentes com comando personalizado definido manualmente no cadastro do agente ou com sobrescrita de comando na inicialização do Runner. Máquinas com a versão anterior do Runner continuam conectadas e executando normalmente todos os trabalhos que usam apenas `claude`, sem interrupção forçada; agentes com comando personalizado continuam operando independentemente do harness.

**Why this priority**: Garante adoção gradual sem quebrar times em operação nem regressões em fluxos customizados já utilizados.

**Independent Test**: Conectar um Runner da versão anterior à atualização da plataforma, executar um card com agente `claude` com sucesso, confirmar que um card com agente `agy` informa ausência de máquina compatível sem derrubar a conexão do Runner antigo, e executar um agente com comando personalizado em um Runner mesmo sem o executável do harness instalado.

**Acceptance Scenarios**:

1. **Given** um Runner operando na versão anterior à introdução de múltiplos harnesses, **When** ele se conecta à plataforma atualizada, **Then** a conexão é aceita normalmente e a plataforma trata essa máquina como compatível exclusivamente com o harness `claude`.
2. **Given** apenas um Runner da versão anterior conectado, **When** um trabalho usando `claude` é disparado, **Then** ele executa normalmente; quando um trabalho usando `agy` é disparado, o trabalho falha/recusa rapidamente informando a necessidade de um Runner compatível com `agy`, sem desconectar a máquina existente.
3. **Given** um Agente de projeto com comando personalizado preenchido, **When** o trabalho desse agente é roteado e executado, **Then** a plataforma não exige a presença do binário do harness no Runner para aquele passo e executa o comando personalizado tratando sua saída de forma genérica.
4. **Given** um Runner iniciado com sobrescrita manual de comando do agente, **When** executa passos do harness `claude`, **Then** a sobrescrita continua sendo aplicada; passos de outros harnesses (como `agy`) continuam usando seus respectivos adaptadores sem serem corrompidos pelo template do `claude`.

---

### Edge Cases

- **Ferramenta CLI desinstalada ou removida após a conexão do Runner**: se o executável deixar de existir no ambiente depois do registro inicial e antes de um novo "Verificar agora", a execução falha no Runner com mensagem legível indicando que o executável do harness não foi encontrado, sem derrubar o Runner nem corromper o diretório de trabalho.
- **Alteração do modelo de um agente entre turnos do Discover**: trocar o modelo de um agente entre dois modelos de harnesses diferentes (ex.: `claude` → `agy` ou vice-versa), mesmo que possuam o mesmo identificador textual, invalida a sessão anterior e inicia nova sessão preservando o histórico da conversa.
- **Limitação de controle granular em ferramentas CLI terceiras**: se uma ferramenta CLI não oferecer bloqueio nativo para alguma regra específica da política de comandos ou ferramenta da plataforma em modo somente leitura, o adaptador aplica o melhor controle nativo suportado, e a proteção de repositório garante a reversão de alterações locais no diretório de trabalho ao final da execução.
- **Cadeia mista com passo de comando personalizado**: numa coluna com passo 1 usando `agy` e passo 2 usando comando personalizado, apenas `agy` é exigido no roteamento para escolher a máquina; se todos os passos usarem comando personalizado, qualquer máquina online com o repositório é elegível independentemente dos harnesses CLI instalados.
- **Indisponibilidade de modelo `agy` para normalização estruturada da plataforma**: modelos cadastrados em harnesses marcados sem suporte a chamadas diretas da plataforma (como `agy`) não aparecem como opção de modelo padrão de normalização estruturada nas Configurações da Instância e nunca são usados como contingência de normalização pela plataforma.
- **Imutabilidade do harness na edição de modelo**: assim como já ocorre hoje, o harness de um modelo é fixado na criação e permanece somente leitura na edição, evitando inconsistências em vínculos de agentes e perfis de provedor.
- **Reutilização de identificador em cálculo de consumo e credenciais**: quando dois modelos de harnesses diferentes compartilham o mesmo identificador no catálogo (por exemplo, um modelo em `agy` e outro em `litellm`), a plataforma resolve preços de custo e credenciais de Perfil de Provedor sempre considerando o par harness + identificador (ou o vínculo direto do modelo), evitando colisões.
- **Falha de sessão expirada ou inexistente no `agy`**: caso o identificador de conversa local do `agy` não exista mais na máquina (por exemplo, limpeza local ou troca de máquina), o adaptador reconhece a perda de sessão e o fluxo de Discover reinicia automaticamente o turno a partir do histórico da conversa, mantendo paridade com o `claude`.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: A plataforma MUST manter um registro extensível de harnesses pré-cadastrados em código — sem interface administrativa de criação ou edição de harnesses — contendo, para cada harness, identificador único, rótulo de exibição, descrição, categoria (execução via linha de comando no Runner ou chamada direta pela plataforma), política de Perfil de Provedor (nenhum, opcional restrito a provedores específicos ou obrigatório), regras de encaminhamento de credenciais e indicação de elegibilidade para chamadas estruturadas diretas da plataforma.
- **FR-002**: A entrega inicial MUST incluir registrados os harnesses `claude` (linha de comando no Runner com Perfil de Provedor Anthropic opcional e elegibilidade para chamadas da plataforma quando houver perfil), `agy` (linha de comando no Runner utilizando exclusivamente autenticação local, sem Perfil de Provedor e inelegível para chamadas diretas da plataforma) e `litellm` (exclusivo para chamadas diretas da plataforma com Perfil de Provedor obrigatório).
- **FR-003**: A plataforma MUST disponibilizar dinamicamente os metadados e regras dos harnesses cadastrados para a interface, de modo que o Catálogo de Modelos adapte formulários, validações e textos auxiliares sem depender de listas fixas replicadas manualmente na interface.
- **FR-004**: O Catálogo de Modelos MUST garantir unicidade por combinação de `(harness, identificador)` mantendo o título único em todo o catálogo, fixar o harness na criação (somente leitura na edição) e validar o Perfil de Provedor estritamente conforme a política declarada pelo harness escolhido.
- **FR-005**: O cadastro e a edição de Agentes de projeto MUST permitir selecionar qualquer modelo cujo harness seja da categoria linha de comando (excluindo modelos exclusivos da plataforma), exibir discretamente a qual harness cada modelo pertence e permitir o salvamento independentemente de existir um Runner online com aquele harness no momento; agentes sem modelo selecionado MUST continuar executando no harness `claude`.
- **FR-006**: O Runner MUST possuir uma arquitetura modular de adaptadores por harness de linha de comando, onde cada adaptador encapsula a detecção do executável local, montagem dos argumentos não interativos, encaminhamento e ocultação de credenciais (quando aplicável), tradução de permissões, leitura em tempo real da saída, extração de resposta final, identificador de sessão, ferramentas utilizadas e métricas de consumo, além da detecção de sessão inexistente.
- **FR-007**: O Runner MUST detectar automaticamente quais harnesses pré-cadastrados possuem executável disponível no ambiente da máquina (sem exigir configuração manual durante o setup do Runner), informar essa lista à plataforma ao se conectar/reconectar e reavaliá-la quando a ação "Verificar agora" for acionada pela interface.
- **FR-008**: A tela de gestão de Runners da pessoa usuária MUST exibir os harnesses CLI detectados em cada máquina conectada.
- **FR-009**: No despacho de qualquer trabalho (cards do Kanban, ações de épico com agentes e turnos de Discover/Refinamento Técnico), a plataforma MUST determinar o conjunto de harnesses exigidos por todos os passos que não utilizam comando personalizado e rotear o trabalho exclusivamente para máquinas online que possuam o repositório e suportem todos os harnesses exigidos.
- **FR-010**: Quando a pessoa usuária possuir ao menos uma máquina online com o repositório clonado mas nenhuma máquina online suportar todos os harnesses exigidos pelo trabalho, a plataforma MUST falhar ou recusar o despacho imediatamente com mensagem clara informando qual(is) harness(es) está(ão) ausente(s), sem deixar o trabalho aguardando indefinidamente em fila; quando houver máquina online compatível com os harnesses exigidos porém sem o clone do repositório, o fluxo de espera e solicitação de clone MUST considerar apenas máquinas compatíveis com esses harnesses.
- **FR-011**: O adaptador do harness `agy` MUST executar prompts de forma não interativa com saída estruturada em tempo real, transmitir texto e chamadas de ferramentas para o log ao vivo, capturar e retomar sessões de conversa (suportando Discover, Refinamento Técnico e tentativa única somente leitura de recuperação de handoff) e normalizar métricas de tokens, duração, etapas e ferramentas no formato unificado de consumo da plataforma (permitindo cálculo automático de custo pelos preços cadastrados no catálogo quando o CLI não informar custo).
- **FR-012**: Cada adaptador de harness CLI MUST traduzir de melhor esforço o modo de leitura/escrita, a política de comandos do operador e o bloqueio de ações destrutivas da plataforma para os controles nativos suportados pela ferramenta CLI; para qualquer execução somente leitura (sem permissão de escrita), o Runner MUST continuar aplicando obrigatoriamente a proteção de repositório que reverte alterações deixadas no diretório de trabalho ao término da execução.
- **FR-013**: O registro instantâneo da configuração do agente em cada execução e turno de Discover MUST registrar o harness utilizado, e o fluxo de Discover/Refinamento Técnico MUST invalidar a sessão retomável automaticamente sempre que o harness, o modelo ou o perfil de provedor mudar entre turnos consecutivos.
- **FR-014**: Toda resolução interna de credenciais de Perfil de Provedor, fallback de normalização estruturada e preços de catálogo para cálculo de custo MUST desambiguar entradas considerando o harness (ou o identificador interno do modelo), impedindo colisões quando harnesses distintos compartilharem o mesmo identificador textual de modelo.
- **FR-015**: A plataforma MUST manter retrocompatibilidade com Runners conectados na versão de protocolo anterior, tratando-os como capazes de executar exclusivamente o harness `claude` sem desconectá-los, enquanto trabalhos que exijam novos harnesses só são roteados para Runners atualizados que reportem aquele harness.
- **FR-016**: Agentes com comando personalizado preenchido MUST continuar sendo roteados e executados sem exigir a presença do binário do harness do modelo no Runner, tratando sua saída de forma genérica; a sobrescrita de comando na inicialização do Runner MUST aplicar-se apenas ao harness `claude`.

### Key Entities *(include if feature involves data)*

- **Harness (Registro Pré-Cadastrado)**: Definição declarativa mantida em código que descreve uma engine de execução suportada pela plataforma — atributos principais: identificador único, rótulo, descrição, categoria (linha de comando ou API direta), política de Perfil de Provedor, elegibilidade para chamadas internas da plataforma e vínculo com seu adaptador de execução no Runner (quando linha de comando).
- **Modelo do Catálogo**: Entrada reutilizável de modelo associada imutavelmente a um Harness — atributos principais: título único, identificador do modelo (único dentro do respectivo Harness), Harness, Perfil de Provedor opcional/obrigatório conforme política do Harness, modo de extração estruturada e preços por milhão de tokens.
- **Agente de Projeto**: Definição reutilizável de agente que referencia opcionalmente um Modelo do Catálogo compatível com execução em linha de comando (ou nenhum, assumindo o harness padrão `claude`) e opcionalmente um comando personalizado; seu registro instantâneo por execução registra também o harness efetivo.
- **Máquina do Runner (Sessão Online)**: Conexão ativa de uma máquina da pessoa usuária que, além dos repositórios servidos e capacidade paralela, informa o conjunto de harnesses CLI detectados localmente na máquina.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Uma pessoa administradora consegue cadastrar um modelo usando o harness `agy` e associá-lo a um Agente de projeto em menos de 1 minuto, sem precisar preencher comandos, variáveis de ambiente ou configurações extras na máquina do Runner.
- **SC-002**: 100% dos fluxos agênticos suportados pelo Runner (execução de cards no Kanban com e sem escrita, recuperação de handoff, geração de cards de épico e conversas de Discover/Refinamento Técnico com retomada de sessão) concluem com sucesso usando tanto o harness `claude` quanto o harness `agy`, com acompanhamento em tempo real e registro de consumo de tokens.
- **SC-003**: 100% dos Runners já em operação na versão anterior continuam conectados e executando trabalhos `claude` sem interrupção após a atualização da plataforma.
- **SC-004**: 100% dos despachos cujos passos exijam um harness ausente em todas as máquinas online com o repositório falham imediatamente (em menos de 2 segundos) exibindo qual harness está faltando, com zero trabalhos presos indefinidamente em fila por ausência de CLI.
- **SC-005**: Em 100% das execuções somente leitura (sem permissão de escrita) em qualquer harness CLI suportado, o diretório de trabalho termina livre de modificações persistentes após a conclusão da etapa.
- **SC-006**: Adicionar um novo harness CLI pré-cadastrado à plataforma exige apenas o registro declarativo central e a implementação de um novo adaptador isolado no Runner, sem necessidade de alterações estruturais na interface web ou na configuração manual das máquinas dos usuários.

## Assumptions

- As ferramentas de linha de comando instaladas nas máquinas dos usuários (como `claude` e `agy`) já estão previamente autenticadas localmente quando o modelo não utiliza Perfil de Provedor.
- Modelos de harnesses que não utilizam Perfil de Provedor (como `agy`) podem ter preços de entrada e saída cadastrados manualmente no Catálogo de Modelos para que o Painel de Consumo exiba custos estimados quando o CLI reportar apenas tokens.
- O Painel de Consumo continua agrupando execuções por projeto, épico, agente e modelo usando a estrutura atual; adicionar uma dimensão/filtro dedicado por harness no painel de consumo fica fora de escopo desta entrega.
- Não haverá painel ou funcionalidade para usuários finais criarem, editarem ou removerem definições de harnesses; a adição de novos harnesses permanece uma decisão controlada em código pelos mantenedores da plataforma.
- O processo de configuração inicial do Runner não recebe novas perguntas obrigatórias relacionadas a harnesses, preservando a simplicidade da configuração local.
