# ADR: Job de passo único para a execução isolada, sem mudar o protocolo do runner

## Contexto
O Play precisa despachar só o passo clicado, com o `step_index` original, a saída do anterior quando houver e handoff só no último passo da coluna. O PRD (RNF-03) exige compatibilidade do protocolo do runner, ou uma ADR com política de versão.

## Decisão
- O backend monta um `JobDispatch` com um único `StepSpec` e mantém o `step_index` original.
- `produce_handoff` só é verdadeiro se o passo for o último da coluna, e o handoff de entrada só é anexado e exigido no passo 0.
- O despacho passa por `_dispatch_card_job` com `isolated=True`, reaproveitando fila, vaga, clone e harness.
- O protocolo do runner não muda e continua em `RUNNER_PROTOCOL_VERSION` 15.

## Consequências
- Nenhum release do runner é necessário, e runners antigos executam o Play.
- O escopo isolado vive só no backend (D3) e o runner não o conhece.
- A regra de handoff de entrada passa a ser condicional ao passo 0 no caminho isolado. O Reiniciar mantém a regra atual.

## Alternativas
- Campo `isolated` no `JobDispatch` com bump de protocolo: rejeitada pelo custo de versão e release sem benefício funcional.
- Caminho de despacho dedicado: rejeitada por duplicar as regras de fila e capacidade.