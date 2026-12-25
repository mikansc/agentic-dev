# ADR: Passos de chamada no payload do runner (usage.steps)

> **Complementado por `f8e061c6-D1` e `f8e061c6-D2`** (regra do alvo de ferramenta de terminal): o resumo do comando pula os prefixos `cd`, `export` e `pushd`, e `cat`, `sed`, `head`, `tail`, `nl` e `rtk read` passam a registrar os caminhos lidos, relativos ao repositório a partir da pasta corrente. As demais regras abaixo continuam valendo. O campo aditivo `origin` do passo vem do `f8e061c6-D3`.

## Contexto
O runner já percorre cada mensagem do assistente, mas envia só os totais em `RunUsage`. O PRD pede um registro por passo sem aumentar de forma relevante o payload de `AGENT_RUN_FINISHED` (RNF-01) e sem mudar a versão do protocolo (RNF-04).

## Decisão
Adicionar a `RunUsage` os campos opcionais `steps`, `output_chars`, `output_kind` e `tool_signature`. O protocolo permanece na versão 7. Cada passo leva `position`, `model`, os 4 tipos de token, `text_chars` e `tools`, uma lista de `{name, target}`. O runner aplica tetos de 500 passos por chamada, 20 ferramentas por passo e 200 caracteres por alvo; ao cortar, marca `usage.truncated`.

Detalhes do contrato implementados no runner (`tools/agent_output.py`, `tools/step_summary.py`):

- Um passo por `message.id` do evento `assistant`, numerado a partir de 1 em `position`. `output_chars` e `output_kind` (`json`, `markdown` ou `text`) descrevem a resposta final, e `tool_signature` é a lista ordenada das ferramentas distintas.
- Alvo de ferramenta: Bash grava só o programa do primeiro segmento (antes de `|`, `&`, `;` e redirecionamentos, sem `VAR=valor` iniciais) e, para programas conhecidos (`git`, `gh`, `npm`, `uv`, `docker` e similares), o subcomando; ferramentas de arquivo gravam o caminho relativo ao repositório ou `(fora do repo)`; Skill, MCP e demais gravam só o nome.
- Sem evento `result` (run cancelada ou interrompida), o runner envia os passos coletados com `state: "partial"` e `cost_usd` nulo.
- Em um Discover repetido, `merge_usage` concatena os passos das duas execuções e renumera `position`.
- Uma falha ao registrar um passo nunca derruba a run.

## Consequências
- Backends antigos ignoram os campos novos, e runners antigos continuam funcionando, sem detalhe por passo.
- O payload cresce de forma limitada e previsível.
- Chamadas acima dos tetos perdem passos do final, e `usage.truncated` avisa o backend.
- A soma dos passos pode divergir dos totais do evento `result`, que também contam as chamadas de subagentes; os totais continuam sendo a fonte do consumo da run.
- Não há prompt nem texto bruto no contrato (RF-06).

## Alternativas
- Mensagem separada `AGENT_STEPS`: exige reconciliação e nova versão.
- Versão 8 do protocolo: força upgrade sem ganho.
- Enviar o transcript e deixar o backend extrair: viola RF-06 e aumenta o payload.