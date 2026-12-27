# ADR: Tamanhos das partes do prompt de card

## Contexto
A parcela do prompt que a plataforma monta (mediana de cerca de 3,6 mil tokens) foi estimada por regressão no estudo da #501. O prompt de card é montado pelo Runner em `build_card_prompt`, juntando agente, card, épico, instruções, handoff e saída encadeada. O PRD pede só tamanhos, sem conteúdo e sem tela, com uma delimitação fixa e igual em todas as remedições.

## Decisão
- `build_card_prompt` passa a ser composta por partes nomeadas, com o prompt final idêntico ao atual.
- A delimitação `scheme: 1` põe a linha de branch e coluna em “card” e as skills e instruções fixas em “instruções”. A seção de continuação do fallback entra em “instruções”, e a nova tentativa do handoff fica fora.
- O Runner manda `RunUsage.prompt_parts`, em caracteres, por tentativa e só em execuções de card.
- A instância grava em `usage_record_prompt_parts` (1:1 com a chamada), sem API nem tela.

## Consequências
- A análise mede, sem estimar, quanto do prompt vem de cada fonte, nas execuções de Runners atualizados.
- `usage_records` não fica mais larga.
- Uma mudança de delimitação é detectável pelo `scheme`.
- Execuções antigas ficam sem tamanhos.

## Alternativas
- Colunas em `usage_records`.
- Coluna JSON.
- Reconstrução na instância.
- Medir em tokens: exigiria um tokenizador por modelo no Runner.

## Notas de implementação
- A delimitação `scheme: 1` mede em caracteres, soma por parte e **não** conta os separadores `\n\n` entre os trechos; o cabeçalho de cada seção conta na própria parte. Tabela completa em `specs/020-claude-usage-dashboard/contracts/runner-protocol.md`.
- O backend aceita o campo inteiro ou o descarta (`null`), sem rejeitar a execução; a persistência é `backend/alembic/versions/0060_usage_prompt_parts.py`.
