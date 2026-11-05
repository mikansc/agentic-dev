# ADR: Passos de chamada no payload do runner (usage.steps)

## Contexto
O runner já percorre cada mensagem do assistente, mas envia só os totais em `RunUsage`. O PRD pede um registro por passo sem aumentar de forma relevante o payload de `AGENT_RUN_FINISHED` (RNF-01) e sem mudar a versão do protocolo (RNF-04).

## Decisão
Adicionar a `RunUsage` os campos opcionais `steps`, `output_chars`, `output_kind` e `tool_signature`. O protocolo permanece na versão 7. Cada passo leva `position`, `model`, os 4 tipos de token, `text_chars` e `tools`, uma lista de `{name, target}`. O runner aplica tetos de 500 passos por chamada, 20 ferramentas por passo e 200 caracteres por alvo.

## Consequências
- Backends antigos ignoram os campos novos, e runners antigos continuam funcionando, sem detalhe por passo.
- O payload cresce de forma limitada e previsível.
- Chamadas acima dos tetos perdem passos do final.
- Não há prompt nem texto bruto no contrato (RF-06).

## Alternativas
- Mensagem separada `AGENT_STEPS`: exige reconciliação e nova versão.
- Versão 8 do protocolo: força upgrade sem ganho.
- Enviar o transcript e deixar o backend extrair: viola RF-06 e aumenta o payload.