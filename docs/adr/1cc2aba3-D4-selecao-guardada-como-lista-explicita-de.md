# ADR: Seleção de ações por agente como lista explícita

## Contexto
O PRD pede que o cadastro mostre as ações por grupos, que agentes novos e ações novas comecem desligados e que a virada preencha o que cada agente usou. Se o banco guardasse grupos, uma ação nova num grupo já marcado entraria ligada.

## Decisão
`agents.actions` guarda a lista de nomes de operação, validada contra `contracts/agent-actions.json`. Os grupos são um atalho da interface: marcar grava as ações atuais do grupo, e o grupo aparece parcial quando só parte dele está na lista. A lista faz parte de `EXECUTION_FIELDS` e do snapshot do agente.

## Consequências
- Ação nova nunca entra sozinha em nenhum agente.
- A virada pode gravar exatamente as ações usadas.
- O cadastro precisa mostrar estado parcial e ações novas desligadas.
- A API recusa nome desconhecido ou bloqueado com 422.

## Alternativas
- Grupos gravados: violam RF-06 e só permitem preencher grupos inteiros.
- Grupos com a versão do catálogo: mais estado para manter sem ganho real.