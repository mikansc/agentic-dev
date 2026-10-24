# Feature Specification: Catálogo de Agentes e Execuções Sem Escrita no Repositório

**Feature Branch**: `002-agent-catalog`

**Created**: 2026-10-23

**Status**: Ready for Planning

**Input**: User description: "os agentes que são executados no repositório não devem salvar arquivos no repositório. Devem executar os prompts, chamar as skills (quando necessário), coletar o resultado e retornar a resposta para o app. O resultado de um run de um agente é opcionalmente conectado ao próximo. Para isso, deve-se ter uma tela de cadastro de agentes mais robusta. Ao invés de cadastrar o prompt diretamente na aba de pipelines, o agente deve ser selecionado a partir de um select."

---

## User Scenarios & Testing *(mandatory)*

### User Story 1 - Cadastro de Agentes em uma Tela Própria (Priority: P1)

Como tech lead, quero cadastrar meus agentes uma única vez, em uma tela dedicada, informando nome, descrição, modelo, prompt e skills, para depois reutilizá-los em quantos pipelines eu quiser sem precisar copiar e colar o prompt.

**Why this priority**: É a base de todo o resto. Sem um catálogo de agentes, não há o que selecionar nos pipelines, e o prompt continua duplicado e espalhado por fases e colunas.

**Independent Test**: Abrir a tela de agentes de um projeto, criar um agente, editá-lo, listá-lo e excluí-lo, sem tocar nos pipelines.

**Acceptance Scenarios**:

1. **Given** um projeto existente, **When** o usuário cria um agente com nome, descrição, modelo, prompt, uma lista de skills e a opção "pode gravar no repositório", **Then** o agente aparece na lista de agentes do projeto com esses dados, e a lista mostra quais agentes podem gravar.
5. **Given** dois projetos, **When** o usuário cadastra um agente no projeto A, **Then** esse agente não aparece no catálogo nem nos pipelines do projeto B.
2. **Given** um agente cadastrado, **When** o usuário edita o prompt e salva, **Then** a próxima execução de qualquer pipeline que use esse agente utiliza o prompt novo.
3. **Given** dois agentes no mesmo projeto, **When** o usuário tenta salvar um terceiro com o nome de um já existente, **Then** o sistema recusa e informa que o nome já está em uso.
4. **Given** um agente usado em um ou mais pipelines, **When** o usuário tenta excluí-lo, **Then** o sistema lista onde ele é usado e impede a exclusão até que seja removido desses pipelines.

---

### User Story 2 - Montar Pipelines Selecionando Agentes (Priority: P1)

Como tech lead, quero montar o pipeline de cada fase e de cada coluna escolhendo agentes já cadastrados em uma lista de seleção, em vez de escrever o prompt ali mesmo, mantendo a possibilidade de reordená-los.

**Why this priority**: É a mudança de interação pedida diretamente. Junto com a História 1, já entrega o valor de reutilização e de configuração mais limpa.

**Independent Test**: Com dois agentes cadastrados, abrir as configurações de pipeline, adicionar ambos a uma fase via seleção, reordenar, salvar e recarregar a página.

**Acceptance Scenarios**:

1. **Given** um projeto com agentes cadastrados, **When** o usuário adiciona um passo a um pipeline, **Then** ele escolhe o agente em uma lista de seleção que mostra os agentes do projeto, e não há campo de prompt para preencher na tela de pipelines.
2. **Given** um pipeline com três passos, **When** o usuário os reordena e salva, **Then** a nova ordem é mantida e usada nas próximas execuções.
3. **Given** um projeto sem nenhum agente cadastrado, **When** o usuário abre a configuração de pipelines, **Then** o sistema informa que é preciso cadastrar um agente e oferece um atalho para a tela de agentes.
4. **Given** o mesmo agente, **When** o usuário o adiciona a pipelines de fases e colunas diferentes, **Then** todos funcionam usando a mesma definição de agente.

---

### User Story 3 - Execução de Agente Sem Escrita no Repositório (Priority: P1)

Como desenvolvedor, quero que, por padrão, os agentes rodem contra o meu repositório local apenas para ler o código, executar o prompt e as skills, e devolver a resposta ao app, sem criar, alterar ou apagar arquivos no meu repositório. Só os agentes em que eu ligar explicitamente a opção "pode gravar no repositório" podem alterá-lo.

**Why this priority**: É a regra central pedida. Garante que o repositório do desenvolvedor só muda por decisão dele, e que todo o resultado do trabalho do agente fica visível e registrado no app.

**Independent Test**: Executar uma fase com um agente cujo prompt peça explicitamente para criar um arquivo; ao final, conferir que o repositório local está idêntico ao de antes e que a resposta do agente aparece no app.

**Acceptance Scenarios**:

1. **Given** um runner conectado e um pipeline configurado, **When** um agente é executado, **Then** ele pode ler os arquivos do repositório e chamar as skills que tem permissão de usar, e sua resposta final é enviada ao app e registrada no histórico da execução.
2. **Given** um agente que tenta gravar, alterar ou apagar arquivos do repositório durante a execução, **When** a execução termina, **Then** o repositório está no mesmo estado de antes da execução e o app mostra um aviso de que houve tentativa de escrita.
3. **Given** uma execução concluída, **When** o usuário abre os detalhes, **Then** ele vê a resposta final do agente, quais skills foram chamadas e o status (sucesso, falha ou cancelado).
4. **Given** um agente com a opção "pode gravar no repositório" ligada no cadastro (ex.: o agente que implementa o código em `Doing`), **When** ele é executado, **Then** suas alterações permanecem no repositório e sua resposta final também é enviada ao app.
5. **Given** um agente novo, **When** o usuário o cadastra sem mexer na opção de escrita, **Then** a opção "pode gravar no repositório" fica desligada.

---

### User Story 4 - Encadear o Resultado de um Agente no Próximo (Priority: P2)

Como tech lead, quero decidir, em cada passo do pipeline, se a resposta do agente anterior é passada como entrada para o próximo, para montar cadeias (ex.: Analista → Revisor) ou deixar agentes independentes no mesmo pipeline.

**Why this priority**: Aumenta o poder dos pipelines, mas o sistema já entrega valor sem isso (cada agente responde sozinho).

**Independent Test**: Montar um pipeline com dois agentes, ligar o encadeamento no segundo passo, executar e verificar que a resposta do primeiro aparece na entrada do segundo; desligar e verificar que não aparece.

**Acceptance Scenarios**:

1. **Given** um pipeline com os agentes A e B, e o encadeamento ligado no passo B, **When** o pipeline é executado, **Then** B recebe a resposta de A como parte de sua entrada.
2. **Given** o mesmo pipeline com o encadeamento desligado no passo B, **When** o pipeline é executado, **Then** B não recebe a resposta de A e responde apenas com base em seu próprio prompt e no contexto da tarefa ou da entrega.
3. **Given** um pipeline cujo agente A falha, **When** o passo B está encadeado a A, **Then** B não é executado e o pipeline termina como falha.
4. **Given** o primeiro passo de um pipeline, **When** o usuário vê suas opções, **Then** a opção de encadeamento não está disponível, pois não há agente anterior.

---

### User Story 5 - Migração dos Pipelines Existentes (Priority: P3)

Como usuário que já tem pipelines configurados com prompts escritos direto na aba de pipelines, quero que eles continuem funcionando depois da mudança, sem ter de recadastrar tudo à mão.

**Why this priority**: Evita perda de configuração, mas afeta apenas quem já tem dados.

**Independent Test**: Partir de um projeto com pipelines no formato antigo, aplicar a atualização e verificar que os agentes aparecem no catálogo e que os pipelines apontam para eles.

**Acceptance Scenarios**:

1. **Given** um pipeline antigo com agentes definidos direto no passo, **When** a atualização é aplicada, **Then** cada definição vira um agente do catálogo do projeto e o passo passa a referenciá-lo, mantendo a ordem.
2. **Given** duas definições antigas idênticas (mesmo nome, modelo, prompt e skills) no mesmo projeto, **When** a migração ocorre, **Then** elas viram um único agente no catálogo.
3. **Given** duas definições antigas com o mesmo nome mas conteúdo diferente, **When** a migração ocorre, **Then** elas viram agentes distintos, com nomes diferenciados.
4. **Given** pipelines migrados, **When** o usuário passa a usar o sistema, **Then** o encadeamento fica ligado nos passos de fase e desligado nos passos de coluna, refletindo o comportamento anterior.
5. **Given** um agente antigo usado em uma coluna do Kanban, **When** a migração ocorre, **Then** ele fica com "pode gravar no repositório" ligado, e o fluxo de implementação continua funcionando como antes.

---

### Edge Cases

- **Agente editado durante uma execução:** a execução em andamento usa a versão do agente do momento em que começou; a edição vale apenas para as próximas.
- **Skill indisponível no runner:** se um agente usa uma skill que o runner local não tem, a execução falha com uma mensagem que diz qual skill está faltando.
- **Resposta vazia:** se o agente termina com sucesso mas sem resposta, a execução é registrada como sucesso com resposta vazia, e um passo seguinte encadeado recebe uma entrada vazia, sem falhar.
- **Resposta muito grande:** respostas acima do limite de tamanho são truncadas ao serem passadas ao próximo agente, com aviso no histórico; a resposta completa continua visível no app.
- **Runner desconectado no meio da execução:** o comportamento atual se mantém (execução marcada como interrompida, com retentativa quando o runner reconectar), e nenhuma alteração parcial fica no repositório.
- **Agente selecionado excluído por outra pessoa:** se o agente for removido enquanto alguém edita um pipeline, salvar o pipeline falha com aviso indicando o passo inválido.
- **Mesmo agente repetido no pipeline:** é permitido usar o mesmo agente mais de uma vez em um pipeline (ex.: revisar duas vezes).

---

## Requirements *(mandatory)*

### Functional Requirements

**Catálogo de agentes**

- **FR-001**: O sistema DEVE oferecer, em cada projeto, uma tela dedicada para criar, listar, editar e excluir os agentes desse projeto. O catálogo é por projeto: agentes de um projeto não ficam visíveis nem podem ser usados em outro.
- **FR-002**: Cada agente DEVE ter nome (obrigatório e único dentro do projeto), descrição, modelo, prompt (obrigatório), uma lista de skills permitidas e a opção "pode gravar no repositório", que vem desligada por padrão.
- **FR-003**: O sistema DEVE validar os campos obrigatórios e mostrar mensagens claras quando faltarem ou forem inválidos.
- **FR-004**: O sistema DEVE impedir a exclusão de um agente que esteja em uso em algum pipeline e DEVE mostrar em quais fases e colunas ele é usado.
- **FR-005**: A edição de um agente DEVE valer para todas as execuções iniciadas depois dela, em todos os pipelines que o usam.

**Configuração de pipelines**

- **FR-006**: A tela de pipelines DEVE permitir adicionar passos escolhendo um agente do catálogo em uma lista de seleção; ela NÃO DEVE mais ter campos para digitar prompt, modelo ou skills.
- **FR-007**: O usuário DEVE poder reordenar e remover passos de um pipeline, como já faz hoje.
- **FR-008**: Cada passo, exceto o primeiro, DEVE ter uma opção para ligar ou desligar o encadeamento com o resultado do passo anterior.
- **FR-009**: A tela de pipelines DEVE mostrar, em cada passo, o nome e um resumo do agente selecionado (modelo e skills) e oferecer um atalho para abri-lo na tela de agentes.
- **FR-010**: O sistema DEVE recusar salvar um pipeline que aponte para um agente inexistente.

**Execução**

- **FR-011**: Durante a execução, o agente DEVE poder ler o repositório local e chamar as skills permitidas em seu cadastro.
- **FR-012**: A execução de um agente com "pode gravar no repositório" desligado NÃO DEVE deixar arquivos criados, alterados ou apagados no repositório do desenvolvedor.
- **FR-013**: Se um agente sem permissão de escrita tentar escrever no repositório, o sistema DEVE desfazer as alterações ao final da execução e registrar um aviso visível na execução.
- **FR-013a**: Um agente com "pode gravar no repositório" ligado PODE alterar o repositório. Sua resposta final DEVE ser coletada e enviada ao app como a de qualquer outro agente.
- **FR-013b**: A tela de pipelines DEVE indicar com destaque os passos cujo agente pode gravar no repositório.
- **FR-014**: Ao final de cada agente, o runner DEVE coletar a resposta final e enviá-la ao app, que a guarda junto à execução, com status, horário de início e fim e as skills chamadas.
- **FR-015**: Quando o encadeamento estiver ligado em um passo, o agente desse passo DEVE receber a resposta do passo anterior como parte de sua entrada; quando estiver desligado, NÃO DEVE recebê-la.
- **FR-016**: Os passos de um pipeline DEVEM continuar rodando em ordem, e um passo só começa se o anterior terminou com sucesso.
- **FR-017**: O streaming de logs em tempo real para o app DEVE continuar funcionando como hoje.
- **FR-018**: A resposta do último passo de um pipeline de fase DEVE continuar sendo usada como artefato da fase, como hoje.

**Migração**

- **FR-019**: O sistema DEVE converter automaticamente os agentes definidos direto nos pipelines atuais em agentes do catálogo do projeto, unindo definições idênticas e mantendo ordem e comportamento de encadeamento.
- **FR-020**: Na migração, os agentes usados em colunas do Kanban DEVEM ficar com "pode gravar no repositório" ligado, para manter o fluxo de implementação atual. Os agentes usados apenas em fases DEVEM ficar com a opção desligada.

### Key Entities

- **Agente**: definição reutilizável de um agente. Atributos: nome, descrição, modelo, prompt, skills permitidas, "pode gravar no repositório" (desligado por padrão). Pertence a um projeto e pode ser usado por vários passos de pipeline desse projeto.
- **Pipeline**: sequência ordenada de passos ligada a uma fase de entrega ou a uma coluna do Kanban de um projeto. Mantém a flag de avanço automático já existente das colunas.
- **Passo de Pipeline**: posição em um pipeline que aponta para um Agente. Atributos: ordem, agente selecionado, encadeamento ligado/desligado.
- **Execução de Agente**: registro de uma rodada de um agente dentro de um pipeline. Atributos: agente (e a versão usada), passo, entrada recebida do passo anterior (quando houver), resposta final, skills chamadas, status, início, fim, avisos (ex.: tentativa de escrita).

---

## Success Criteria *(mandatory)*

### Measurable Outcomes

- **SC-001**: Em 100% das execuções de agentes sem permissão de escrita, o repositório local fica no mesmo estado de antes da execução.
- **SC-002**: 100% das execuções concluídas mostram a resposta final do agente no app, sem que o usuário precise abrir arquivos no repositório.
- **SC-003**: Um usuário monta um pipeline de três passos com agentes já cadastrados em menos de 1 minuto.
- **SC-004**: Mudar o prompt de um agente usado em vários pipelines exige uma única edição, em vez de uma por pipeline.
- **SC-005**: Todos os pipelines existentes antes da atualização continuam rodando depois dela, sem nenhum recadastro manual.
- **SC-006**: A resposta de um agente fica visível no app em até 2 segundos depois de ele terminar.

---

## Assumptions

- O vínculo entre passos ("encadeamento") passa apenas a resposta final do agente anterior; logs e saídas intermediárias não são repassados.
- Só existe encadeamento com o passo imediatamente anterior; combinar respostas de vários passos fica fora do escopo.
- O contexto da tarefa ou da entrega (título, descrição, artefatos aprovados das fases anteriores) continua sendo enviado a todos os agentes, independente do encadeamento.
- A mudança de branch feita pelo runner antes de rodar os agentes de uma coluna não conta como "salvar arquivos"; a regra trata do conteúdo do repositório.
- O comando usado para invocar agentes no runner continua configurável como hoje; o campo de comando personalizado por agente sai da tela de pipelines e vai para o cadastro do agente, como opção avançada.
- A lista de skills disponíveis é informada pelo usuário no cadastro; a descoberta automática das skills instaladas no runner fica fora do escopo.
- Não há controle de permissão por usuário para editar agentes nesta entrega: quem pode editar os pipelines pode editar os agentes.
- O versionamento de agentes é apenas o necessário para registrar qual definição foi usada em cada execução; não há tela de histórico de versões.
- A proteção contra escrita cobre arquivos versionados e não versionados do repositório; caminhos ignorados pelo `.gitignore` (ex.: `node_modules/`, `dist/`) ficam fora dela.
- A proteção exige que o diretório do runner seja um repositório git; sem git, agentes sem permissão de escrita não são executados.
