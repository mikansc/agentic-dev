# ADR: Persistir a intenção "desligada" por agente em `declined_actions`

## Contexto
O formulário de agentes mostra o selo "Nova · desligada" em qualquer ação desmarcada de um grupo parcial (`newActions` em `agentActionGroups.ts`). Com a edição individual (épico "Edição individual de ações por grupo do agente"), o usuário vai desligar ações de propósito, e a regra atual passaria a mostrar selos falsos. O PRD pede que o selo apareça só para ações adicionadas ao catálogo depois da entrega (RF-08), que as ações já desmarcadas na virada contem como desligadas (RF-09) e que a cópia herde a classificação (RF-14). Hoje nada persiste essa diferença. `Agent.actions` é a única fonte, e mudar qualquer campo de `EXECUTION_FIELDS` incrementa `Agent.version`.

## Decisão
- O agente ganha a coluna `declined_actions` (lista JSON, default vazio), **fora** de `EXECUTION_FIELDS`.
- Uma ação é "nova" quando pertence a um grupo parcialmente ligado e não está em `actions` nem em `declined_actions`.
- O backend normaliza o campo na criação e na edição: remove duplicatas, não selecionáveis e o que estiver em `actions`.
- A migração `0072` cria a coluna e faz o backfill: para cada agente, grava as ações desmarcadas de cada grupo parcial, usando um mapa grupo→ações congelado no arquivo da migração.
- A duplicação copia o campo.

## Consequências
- O selo volta a significar "novidade do catálogo", e a intenção do usuário passa a ser auditável.
- Mudar só a classificação não cria versão nem apaga a nota de virada (RNF-04). O formulário fica "sujo" e salvável, mas o backend não incrementa a versão.
- O runner não muda: as ações negadas seguem derivadas apenas de `actions`.
- O mapa congelado na migração é uma cópia histórica do catálogo e não deve ser atualizado depois.
- Nomes que saem do catálogo somem de `declined_actions` no próximo salvamento, o que não tem efeito visível.

## Alternativas
- **`known_actions`** (foto do catálogo visto pelo agente): backfill mais simples, mas o dado é redundante, maior e menos legível.
- **Marcador `since` no contrato do catálogo:** não registra a intenção por agente depois da revisão e não cobre a cópia.
- **Estado no navegador:** não é compartilhado entre usuários e não atende RF-14.
- **Incluir em `EXECUTION_FIELDS`:** criaria versões e apagaria notas de virada sem mudança de execução.