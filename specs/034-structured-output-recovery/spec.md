# Feature Specification: Recuperação e Normalização de Saídas Estruturadas Multi-Provedor

**Feature Branch**: `034-structured-output-recovery`

**Created**: 2026-11-27

**Status**: Draft

**Input**: User description: "PRD consolidado da Issue #122: garantir saídas estruturadas confiáveis entre diferentes modelos e provedores em Handoffs do Kanban, Discover, Refinamento Técnico e Geração de Cards, combinando retomada automática somente leitura no Runner e normalização estruturada multi-provedor na plataforma, evolução de Perfis de Provedor e Catálogo de Modelos, ação de diagnóstico nas Configurações e rastreabilidade dedicada no painel de Consumo."

## Clarifications

### Session 2026-11-27

- Q: Quais provedores compõem a lista suportada no cadastro de Perfil de Provedor e quais deles exigem preenchimento obrigatório da URL base? (FR-009) → A: Lista fechada com 7 opções — Anthropic, OpenAI, Gemini, DeepSeek e OpenRouter (URL base opcional, usando endereço oficial padrão quando vazia) + Ollama e OpenAI Compatível / Custom (URL base obrigatória).
- Q: Como o sistema deve agir quando alguém tenta excluir do catálogo, remover o perfil de provedor ou restaurar padrões envolvendo o modelo configurado como padrão global nas Configurações? (FR-012) → A: Tratar o vínculo global como "em uso": exigir confirmação pelo título ao excluir o modelo (limpando a seleção global após confirmar), impedir a remoção do Perfil de Provedor enquanto o modelo estiver selecionado nas Configurações e limpar também o modelo padrão ao acionar "Restaurar padrões".
- Q: Onde a ação "Testar extração estruturada" deve ficar disponível e quais modelos do catálogo ela permite validar? (FR-013) → A: Disponível tanto na aba Modelos (para qualquer modelo com Perfil de Provedor vinculado) quanto ao lado do seletor de modelo padrão na aba Geral das Configurações (validando o modelo selecionado na caixa, antes ou depois de salvar).
- Q: O tipo de uso de um modelo no catálogo (`claude` vs. exclusivo da plataforma) e o provedor de um Perfil de Provedor em uso podem ser alterados na edição? (FR-010) → A: O tipo de uso do modelo é fixado na criação (somente leitura na edição); no Perfil de Provedor, trocar o provedor de Anthropic para outro é bloqueado enquanto houver modelos `claude` vinculados a ele.
- Q: Quando a resposta do agente já está em formato estruturado válido, mas viola uma regra de negócio subsequente do domínio (como omitir o resumo obrigatório na primeira rodada técnica ou editar decisões fora do escopo de revisão), a plataforma deve acionar a normalização automática ou falhar diretamente? (FR-006) → A: Acionar a normalização automática somente quando a leitura/validação estrutural do formato falhar; se a estrutura já for válida (de primeira ou após normalizar) e uma regra de negócio subsequente rejeitar o conteúdo, o fluxo falha diretamente com o erro de negócio sem nova chamada de normalização.

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Recuperar Handoff de coluna sem perder o trabalho do card (Priority: P1)

Uma pessoa desenvolvedora move um card para uma coluna do Kanban configurada para produzir handoff. O agente executa o trabalho (edita arquivos, roda verificações, faz commit e abre ou atualiza o pull request), mas termina sua resposta esquecendo um dos campos obrigatórios do handoff (por exemplo, a lista de riscos vazia) ou omitindo a marcação esperada. Em vez de descartar a execução inteira e perder o vínculo do commit já produzido, o sistema primeiro pede à própria sessão do agente no Runner que envie apenas o handoff corrigido (sem permitir novas edições no repositório); caso ainda não venha num formato válido, a plataforma tenta normalizar a resposta usando o conteúdo já escrito antes de declarar falha.

**Why this priority**: É onde uma falha meramente formal custa mais caro: o trabalho pesado de implementação já aconteceu, e falhar por detalhe de formatação desperdiça tempo, consumo e trava o avanço automático entre colunas.

**Independent Test**: Executar um card numa coluna produtora de handoff cujo agente entrega um resumo válido do trabalho, mas omite o campo de riscos na primeira resposta; confirmar que o handoff é recuperado sem alterar arquivos na retomada, a resposta completa original é preservada, o aviso de recuperação fica visível e o card avança normalmente.

**Acceptance Scenarios**:

1. **Given** o último agente de uma coluna produtora de handoff com sessão ativa no Runner que responde sem um bloco de handoff válido, **When** a validação inicial falha, **Then** o Runner retoma a mesma sessão uma única vez em modo somente leitura informando o motivo exato da invalidez para obter apenas o handoff corrigido.
2. **Given** a retomada no Runner devolveu um handoff válido, **When** a execução da etapa termina, **Then** o texto completo da resposta original é mantido junto ao handoff reparado, o consumo das duas chamadas é somado na execução e um aviso de que o handoff precisou de nova tentativa fica registrado.
3. **Given** o agente não possui sessão retomável (ou a retomada ainda devolveu handoff inválido), mas o texto da resposta descreve o trabalho realizado, **When** o Runner conclui o envio preservando o commit e o pull request já produzidos e há um modelo de normalização disponível na plataforma, **Then** a plataforma extrai o handoff estruturado (preenchendo listas não mencionadas de decisões, pendências ou riscos como vazias), registra aviso de normalização e avança o card.
4. **Given** nem a retomada no Runner nem a normalização na plataforma conseguem obter um resumo real do trabalho (ou não há modelo de normalização disponível), **When** o job encerra, **Then** a execução e o card ficam marcados como falhos com explicação clara do problema no handoff, sem avançar de coluna, mas mantendo registrado o commit eventualmente produzido antes da falha.

---

### User Story 2 - Normalizar fechamentos de Discover, decisões técnicas, cards gerados e perguntas do chat (Priority: P1)

Uma pessoa usuária conduz o fechamento de um PRD no Discover, o fechamento de uma rodada de Refinamento Técnico, a geração de cards de um épico ou uma conversa de Discover. Quando o agente entrega todo o conteúdo esperado (o PRD, as decisões, os cards ou as perguntas com alternativas), mas comete um desvio estrutural de formatação, a plataforma recupera automaticamente a estrutura válida sem exigir reexecução no Runner e sem jamais inventar conteúdo quando a resposta original estiver vazia ou incompleta.

**Why this priority**: Evita perder turnos inteiros de planejamento de produto e arquitetura por erros de formatação, além de impedir que marcações quebradas de perguntas apareçam cruas na conversa com a pessoa usuária.

**Independent Test**: Submeter respostas com conteúdo completo porém formatação estrutural defeituosa nos fluxos de fechamento de PRD, fechamento técnico, geração de cards e perguntas de chat, verificando que os casos com conteúdo real são recuperados fielmente e que respostas vazias ou recusas falham sem inventar dados.

**Acceptance Scenarios**:

1. **Given** um fechamento de PRD, fechamento de decisões técnicas ou geração de cards de épico cuja resposta contém todo o conteúdo substantivo esperado mas falha na leitura estrutural direta, **When** a plataforma processa o término e há modelo de normalização disponível, **Then** a plataforma normaliza a estrutura, aplica o resultado normalmente (rascunho de PRD, rodada de decisões ou criação dos cards) e registra aviso de normalização.
2. **Given** um turno normal de conversa no Discover respondido apenas em texto livre (sem tentativa de bloco estruturado), **When** a plataforma processa a resposta, **Then** nenhuma tentativa de normalização extra é executada e a mensagem aparece imediatamente como texto normal.
3. **Given** um turno de conversa no Discover em que o agente tentou enviar um bloco estruturado de perguntas, mas cometeu erro de validação (como excesso de opções ou rótulos repetidos), **When** a leitura direta falha, **Then** a plataforma normaliza o bloco para exibir o seletor de perguntas corretamente antes de recorrer à exibição como texto simples.
4. **Given** uma resposta que contém apenas uma mensagem de erro, recusa ou texto sem a substância mínima exigida (por exemplo, um fechamento sem PRD, fechamento técnico sem decisões ou geração sem cards), **When** a plataforma avalia a recuperação, **Then** a normalização recusa extrair dados inexistentes e o turno ou preparo falha com mensagem clara, sem criar requisitos, decisões ou cards fictícios.

---

### User Story 3 - Configurar provedores, modelos exclusivos da plataforma e testar extração estruturada (Priority: P2)

Uma pessoa administradora acessa as Configurações da instância para cadastrar perfis entre as opções suportadas de provedores (Anthropic, OpenAI, Gemini, DeepSeek, OpenRouter, Ollama ou OpenAI Compatível / Custom), registrar modelos no catálogo indicando o modo preferido de extração estruturada, escolher opcionalmente um modelo rápido e econômico como padrão de normalização da plataforma e validar na hora se tudo está funcionando por meio de um teste rápido.

**Why this priority**: Permite usar modelos ágeis e de baixo custo para normalização e futuras tarefas leves da plataforma, mantendo total compatibilidade com os perfis já cadastrados e impedindo que modelos exclusivos de nuvem sejam atribuídos por engano a agentes locais de linha de comando.

**Independent Test**: Cadastrar um perfil de provedor não-Anthropic de nuvem (ex.: Gemini) sem URL customizada, criar um modelo exclusivo da plataforma vinculado a ele, testá-lo diretamente na aba Modelos, selecioná-lo como modelo padrão na aba Geral (testando antes ou depois de salvar) e confirmar que ele não pode ser atribuído a um agente local.

**Acceptance Scenarios**:

1. **Given** perfis de provedor já existentes na instância antes desta funcionalidade, **When** o sistema é atualizado, **Then** esses perfis permanecem configurados como provedor Anthropic e funcionam sem recadastro tanto nos agentes locais quanto na normalização automática da plataforma.
2. **Given** o cadastro ou edição de um Perfil de Provedor, **When** a pessoa administradora escolhe um dos cinco provedores de nuvem padrão (Anthropic, OpenAI, Gemini, DeepSeek ou OpenRouter) sem preencher URL base, **Then** o perfil é salvo usando o endereço oficial padrão daquele provedor; se escolher Ollama ou OpenAI Compatível (Custom), o sistema exige o preenchimento válido da URL base.
3. **Given** um modelo cadastrado no catálogo com tipo de execução exclusivo da plataforma, **When** alguém cria ou edita um Agente de projeto (que roda via linha de comando no Runner), **Then** esse modelo não aparece entre as opções disponíveis para o agente e qualquer tentativa de associação é recusada com mensagem clara.
4. **Given** nenhum modelo padrão de normalização foi escolhido nas Configurações da instância, **When** ocorre falha estrutural na resposta de um agente cujo modelo no catálogo possui Perfil de Provedor, **Then** a plataforma utiliza automaticamente o próprio modelo e perfil desse agente para tentar normalizar; se o agente usar apenas autenticação local do Runner (sem perfil na plataforma), a normalização da plataforma permanece inativa sem causar erro adicional.
5. **Given** uma pessoa com permissão de gestão das configurações na aba Modelos (em qualquer modelo com Perfil de Provedor) ou na aba Geral de Configurações (ao lado do seletor de modelo padrão, antes ou depois de salvar), **When** ela aciona "Testar extração estruturada", **Then** o sistema executa uma extração real de diagnóstico sobre esse modelo e mostra na tela o resultado (sucesso ou motivo da falha), o modo de extração efetivamente usado, os tokens consumidos e o tempo de resposta, sem lançar cobrança/consumo em nenhum projeto.

---

### User Story 4 - Acompanhar acionamentos e custos de normalização no Painel de Consumo (Priority: P3)

Uma pessoa gestora ou administradora consulta o Painel de Consumo (global, do projeto ou do épico) para saber quantas vezes a normalização automática da plataforma precisou entrar em ação, quantos tokens consumiu e qual foi o custo correspondente por projeto, épico e modelo.

**Why this priority**: Dá transparência financeira sobre o custo adicional do fallback e evidencia quais agentes ou modelos estão errando mais o formato esperado.

**Independent Test**: Provocar uma normalização bem-sucedida pela plataforma em um card ou conversa de Discover e verificar no Painel de Consumo do projeto e do épico a exibição do registro dedicado da plataforma com seus tokens e custo calculado.

**Acceptance Scenarios**:

1. **Given** uma chamada de normalização executada pela plataforma para recuperar a saída de um card, épico ou conversa de Discover, **When** a chamada termina, **Then** um registro próprio de consumo com origem da plataforma e estágio de normalização estruturada é gravado vinculado ao projeto (e ao épico, quando houver), somando-se aos totais de consumo com custo calculado pelos preços do catálogo (ou informado pelo provedor).
2. **Given** execuções que passaram por recuperação (seja por retomada no Runner ou por normalização na plataforma), **When** a pessoa consulta os detalhes da execução, **Then** ela identifica claramente por aviso registrado se a saída foi obtida de primeira, por nova tentativa no Runner ou por normalização na plataforma.

---

### Edge Cases

- **Agente com permissão de escrita durante a retomada no Runner**: mesmo que o agente da coluna possa editar arquivos e rodar comandos amplos na execução principal, a tentativa única de retomada para corrigir o handoff MUST ocorrer exclusivamente em modo somente leitura, revertendo qualquer tentativa de alteração no repositório.
- **Agente com comando personalizado ou sem identificador de sessão**: quando o agente usa comando próprio ou não há sessão disponível para retomar (inclusive se a sessão local tiver sido limpa), o Runner pula a retomada local sem travar e encaminha a resposta diretamente ao fluxo de encerramento e eventual normalização na plataforma.
- **Convivência durante atualização gradual dos Runners**: Runners já conectados continuam operando normalmente sem desconexão forçada; os fluxos de Discover, Refinamento Técnico e Geração de Cards passam a contar com normalização na plataforma imediatamente, enquanto a recuperação em cadeia completa do Handoff entra em vigor conforme cada Runner é atualizado.
- **Lentidão, falha de rede ou indisponibilidade do provedor na normalização**: se o provedor demorar além do limite máximo (~30 segundos) ou retornar erro de autenticação/rede, a tentativa de normalização é encerrada sem bloquear outras operações e a execução falha exibindo o problema estrutural original de forma compreensível.
- **Exclusão, edição ou reset envolvendo o modelo padrão nas Configurações**: o modelo configurado como padrão global nas Configurações da Instância é tratado como "em uso" — excluí-lo do catálogo exige confirmação digitando seu título e limpa a seleção global após a confirmação; remover o Perfil de Provedor desse modelo é bloqueado enquanto ele permanecer selecionado nas Configurações; e acionar "Restaurar padrões" nas Configurações também limpa a seleção de modelo padrão.
- **Edição de provedor em Perfil de Provedor vinculado a modelos `claude`**: enquanto houver qualquer modelo de linha de comando (`claude`) vinculado a um Perfil de Provedor configurado como Anthropic, a alteração do provedor desse perfil para outra opção é bloqueada; o tipo de uso de um modelo (`claude` vs. exclusivo da plataforma) também é fixado na criação e não pode ser alterado na edição.
- **Violação de regra de negócio após estrutura válida**: quando o envelope já possui formato estrutural válido (na leitura direta ou após normalização), mas viola uma regra de negócio do domínio (como omitir o resumo obrigatório na rodada inicial técnica ou alterar decisão fora do escopo da revisão), a etapa falha diretamente com o erro de negócio, sem disparar chamada de normalização.
- **Proteção de credenciais em mensagens de erro e testes**: tokens de provedores jamais aparecem em avisos de execução, históricos de erro ou no retorno do teste de extração estruturada.

## Requirements *(mandatory)*

### Functional Requirements

- **FR-001**: Quando o último agente de uma coluna produtora de handoff terminar sem um bloco de handoff válido e houver sessão retomável (sem comando personalizado no agente), o Runner MUST realizar no máximo 1 tentativa de retomada da sessão enviando o motivo exato da invalidez e a instrução do formato esperado.
- **FR-002**: A tentativa de retomada para correção de handoff no Runner MUST executar estritamente em modo somente leitura, impedindo ou revertendo qualquer modificação de arquivos no diretório de trabalho.
- **FR-003**: Quando a retomada no Runner obtiver um handoff válido, o sistema MUST preservar o texto original completo da primeira resposta junto ao handoff reparado, somar o consumo de recursos das duas chamadas e registrar um aviso auditável indicando que houve nova tentativa de handoff.
- **FR-004**: Quando o handoff permanecer inválido após a retomada (ou quando a retomada não puder ocorrer), o Runner MUST preservar o identificador de commit e informações de pull request já produzidos na etapa e enviar a resposta bruta à plataforma para avaliação final antes de declarar falha do card.
- **FR-005**: A plataforma MUST disponibilizar uma capacidade central reutilizável de extração estruturada multi-provedor com validação automática do contrato esperado, temperatura zero e até 2 tentativas internas de autocorreção guiadas pelos erros de validação.
- **FR-006**: A plataforma MUST acionar a normalização estruturada como contingência estritamente quando a leitura/validação estrutural do formato falhar nos quatro contratos obrigatórios (handoff de coluna, fechamento de PRD no Discover, fechamento de decisões no Refinamento Técnico e geração de cards de épico); se o formato estruturado já for válido (na leitura direta ou após a normalização) e uma regra de negócio subsequente do domínio rejeitar o conteúdo, o fluxo MUST falhar diretamente com o erro de negócio sem acionar o normalizador.
- **FR-007**: Nos turnos conversacionais de chat do Discover, a plataforma MUST acionar a normalização estruturada somente quando a resposta contiver tentativa identificável de bloco estruturado que tenha falhado na validação direta, preservando respostas comuns em texto livre sem nenhuma chamada adicional.
- **FR-008**: Toda normalização de contingência na plataforma MUST distinguir explicitamente entre conteúdo recuperável e conteúdo insuficiente, proibindo a criação de requisitos, decisões, cards ou fatos não presentes no texto original; apenas listas de decisões, pendências e riscos não mencionadas num handoff que já contenha resumo válido do trabalho podem ser preenchidas como listas vazias.
- **FR-009**: O cadastro de Perfis de Provedor MUST oferecer uma lista fechada de 7 opções de provedor — Anthropic (padrão para novos cadastros e para todos os perfis pré-existentes), OpenAI, Gemini, DeepSeek, OpenRouter, Ollama e OpenAI Compatível (Custom) — tornando a URL base opcional nas 5 opções de nuvem com endereço oficial padrão conhecido (Anthropic, OpenAI, Gemini, DeepSeek e OpenRouter), obrigatória em Ollama e OpenAI Compatível (Custom), e bloqueando na edição a troca de Anthropic para outro provedor enquanto houver modelos `claude` vinculados ao perfil.
- **FR-010**: O Catálogo de Modelos MUST permitir configurar por modelo o modo de extração estruturada (Automático por padrão, ou seleção explícita entre Chamada de Ferramentas, Objeto Estruturado e Bloco Estruturado em Markdown) e definir na criação — mantendo somente leitura na edição — o tipo de uso do modelo: compatível com agentes de linha de comando (`claude`) ou exclusivo para chamadas diretas da plataforma.
- **FR-011**: O sistema MUST impedir que modelos exclusivos da plataforma (ou vinculados a perfis de provedores incompatíveis com a linha de comando padrão) sejam selecionados ou salvos em Agentes de projeto que executam no Runner, além de exigir que todo modelo exclusivo da plataforma esteja vinculado a um Perfil de Provedor.
- **FR-012**: As Configurações da Instância MUST permitir aos administradores definir opcionalmente um modelo padrão do catálogo (com Perfil de Provedor vinculado) para as chamadas estruturadas da plataforma, limpando essa escolha ao acionar "Restaurar padrões", bloqueando a remoção do Perfil de Provedor do modelo enquanto selecionado e tratando-o como "em uso" na exclusão do catálogo (com confirmação pelo título seguida de limpeza da seleção global); na ausência de modelo padrão definido, a plataforma MUST usar automaticamente o modelo e perfil do próprio agente cuja saída falhou (se ele possuir perfil compatível) ou manter a normalização da plataforma inativa sem erro quando nenhum perfil estiver disponível.
- **FR-013**: A área de Configurações MUST oferecer aos usuários com permissão de gestão a ação "Testar extração estruturada" tanto na aba Modelos (para qualquer modelo com Perfil de Provedor vinculado) quanto ao lado do seletor de modelo padrão na aba Geral (validando o modelo selecionado na caixa antes ou depois de salvar), apresentando status, modo de extração utilizado, tokens consumidos e tempo de resposta sem registrar consumo em projetos.
- **FR-014**: Cada chamada de normalização realizada pela plataforma dentro de um fluxo de projeto MUST gerar um registro próprio de consumo identificado como origem da plataforma e estágio de normalização estruturada, associado ao projeto (e ao épico correspondente, quando aplicável), além de registrar aviso de auditoria na execução ou turno recuperado.
- **FR-015**: Caso um card em coluna produtora de handoff permaneça sem handoff válido após esgotadas as tentativas disponíveis no Runner e na plataforma, o sistema MUST marcar a execução final e o card como falhos com explicação clara do motivo, impedindo o avanço automático para a próxima coluna.
- **FR-016**: A comunicação entre plataforma e Runners MUST manter compatibilidade com os Runners da versão de protocolo vigente, sem desconectar máquinas em operação durante a atualização gradual.
- **FR-017**: Segredos e tokens de Perfis de Provedor MUST permanecer protegidos (somente escrita na interface e nunca exibidos em avisos, logs de execução, mensagens de erro ou resultados do teste de diagnóstico).

### Key Entities

- **Perfil de Provedor**: Credencial protegida e configuração de acesso a um provedor de modelos; identifica o provedor alvo dentro das 7 opções suportadas (Anthropic por padrão, OpenAI, Gemini, DeepSeek e OpenRouter com endereço base opcional; Ollama e OpenAI Compatível / Custom com endereço base obrigatório).
- **Entrada do Catálogo de Modelos**: Modelo compartilhado na instância com título, identificador e preços por milhão de tokens; passa a contemplar o tipo de uso fixado no cadastro (linha de comando + plataforma vs. exclusivo da plataforma) e o modo de extração estruturada.
- **Configurações da Instância**: Preferências globais administráveis da plataforma; passa a guardar opcionalmente a referência ao modelo padrão de extração estruturada.
- **Registro de Consumo**: Histórico auditável de uso de tokens, tempo e custo por projeto, épico, estágio e modelo; passa a registrar separadamente as chamadas executadas diretamente pela plataforma na recuperação estruturada.
- **Execução de Agente / Turno de Discover / Handoff de Card**: Artefatos operacionais de cards e conversas; preservam avisos rastreáveis quando suas saídas estruturadas são recuperadas por retomada local ou normalização na plataforma.

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Pelo menos 90% das respostas de agentes que contenham todo o conteúdo substantivo esperado, mas apresentem erros de formatação ou omissão de listas vazias obrigatórias, são recuperadas automaticamente sem intervenção manual nem reexecução completa da tarefa.
- **SC-002**: Em 100% dos casos avaliados em que a resposta original do agente estiver vazia, for uma recusa ou não trouxer o conteúdo mínimo exigido pelo fluxo, o sistema rejeita a recuperação sem inventar requisitos, decisões, cards ou resumos fictícios.
- **SC-003**: Em 100% das execuções de cards que já produziram commit antes de uma falha exclusiva de formatação do handoff, o identificador do commit permanece salvo no card independentemente do sucesso ou falha final do handoff.
- **SC-004**: 100% dos turnos conversacionais de Discover respondidos apenas em texto livre seguem sem nenhuma chamada extra de normalização e sem aumento no tempo de resposta percebido.
- **SC-005**: Uma pessoa administradora consegue configurar um modelo para extração estruturada e confirmar seu funcionamento pelo teste de diagnóstico nas Configurações em menos de 30 segundos.
- **SC-006**: 100% das chamadas de normalização executadas pela plataforma em fluxos de projetos ficam visíveis e auditáveis individualmente no Painel de Consumo do respectivo projeto e épico, sem se confundirem com execuções sem custo ou ocultas.

## Assumptions

- Todos os Perfis de Provedor cadastrados antes desta entrega foram criados para operar com agentes da linha de comando padrão (`claude`), portanto assumir "Anthropic" como provedor padrão preserva integralmente o funcionamento atual sem exigir ação manual pós-implantação.
- Quando um Perfil de Provedor usar um dos cinco provedores de nuvem com endereço oficial padrão e a URL base ficar em branco, utiliza-se o endereço padrão do serviço; quando a URL base estiver preenchida, ela sempre prevalece (atendendo proxies corporativos, agregadores e instâncias locais).
- A ação de diagnóstico "Testar extração estruturada" nas Configurações exige a mesma permissão administrativa de gestão de configurações já usada para alterar configurações globais, modelos e perfis de provedor.
- Novas funcionalidades de produto baseadas em tarefas leves da plataforma (como triagem automática de demandas ou classificação de cards) ficam fora desta especificação e consumirão a fundação entregue aqui em evoluções futuras próprias.
