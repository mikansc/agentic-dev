# ADR: Seções lidas por ação no contrato do catálogo de ações

## Contexto
O catálogo `contracts/agent-actions.json` declara, por ação, as seções de contexto que ela lê (`reads`). O backend usa esse dado em `context_validation.agent_warnings` para gerar `action_reads_excluded_section`. O endpoint `GET /agent-actions` devolve só grupos, bloqueadas e motivos, sem `reads`. O épico exige mostrar as seções lidas (RF-06) e calcular conflitos em tempo real contra o manifesto em edição (RF-07), e as duas coisas acontecem no navegador, antes de salvar.

## Decisão
A resposta ganha o campo `reads`, um mapa de nome da ação para a lista de seções. Ele traz só as ações que declaram leitura e é derivado de `AgentActionCatalog.reads`. A estrutura de `groups` não muda.

## Consequências
- A mudança é aditiva: clientes atuais continuam funcionando.
- O frontend passa a ter os dados para mostrar leitura e conflito sem chamadas novas.
- A fonte de verdade continua sendo o arquivo de contrato validado no boot.
- Uma seção nova em `READ_SECTIONS` exige atualizar o tipo `ReadSection` e os rótulos no frontend.

## Alternativas
- **Ações como objetos dentro dos grupos:** quebra o contrato.
- **Frontend lendo o JSON de contrato direto:** cria uma segunda leitura sem validação.
- **Endpoint separado só para `reads`:** cria uma chamada extra sem ganho.