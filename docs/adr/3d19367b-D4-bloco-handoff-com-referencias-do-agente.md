# ADR: Referências do agente no bloco `<handoff>`, conferidas e corrigidas na tentativa única

## Contexto
O agente produtor passa a informar arquivos com nota, testes e lint (RF-07, RF-08). O PRD exige:
- conferência de formato e de existência (RF-10, RF-11);
- uma única nova tentativa de correção, a mesma que hoje corrige o texto (RF-12);
- descarte sem derrubar a coluna (RF-13);
- mesmo resultado de formato no Runner e no servidor (RNF-04).

Só o Runner vê o repositório.

## Decisão
- O bloco ganha `files[{path, note}]` e `checks[{kind, name, result}]`.
- O formato é conferido no Runner e no backend contra a fonte única `contracts/handoff-cases.json`.
- A existência é conferida só no Runner, com `git ls-files` mais o diff do sistema.
- Referência inválida usa a tentativa via `--resume` que já existe. Se persistir, ou sem sessão retomável, as referências do agente são descartadas com o aviso `handoff_refs_discarded`.
- Notas acima de 200 caracteres são cortadas com o aviso `handoff_note_truncated`.

## Consequências
- Nenhum consumo de modelo além da tentativa que já existe.
- A coluna só falha por texto irrecuperável, como hoje.
- As fixtures passam a ter uma única fonte.
- O descarte vale para o bloco inteiro de referências do agente.

## Alternativas
- **Tentativa dedicada às referências:** rejeitada pelo custo (RNF-03).
- **Agente classificando alterado ou lido:** rejeitada, porque conflita com o diff do sistema.
- **Só formato:** rejeitada, porque o PRD exige existência.