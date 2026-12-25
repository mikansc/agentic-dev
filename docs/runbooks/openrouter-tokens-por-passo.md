# Runbook: tokens por passo zerados no OpenRouter

Investigação do épico f8e061c6 (card dbc96362, decisão D7): o OpenRouter informa os tokens de cada mensagem do
agente? Se informa no stream normal, o parser do runner lê errado e a leitura deve ser corrigida; se não informa,
a marca “não informado pelo provedor” (D6) já cobre o caso.

## O que se sabe (código e testes)

- Não existe harness OpenRouter. As execuções com OpenRouter rodam pelo harness `claude`, apontado para o
  provedor por `ANTHROPIC_BASE_URL` e `ANTHROPIC_AUTH_TOKEN` (`runner/agentic_runner/harnesses/claude.py:42`,
  `backend/app/core/harnesses.py:49`).
- O runner grava um passo por mensagem do agente. Os quatro contadores vêm do `usage` da própria mensagem, e o
  último evento da mensagem vence (`runner/agentic_runner/tools/agent_output.py`, `_collect_step`). Os totais da
  chamada vêm do `usage` e do `modelUsage` do evento `result`.
- Um `usage` com contadores ausentes ou zerados vira passo com os quatro contadores em 0. O parser não inventa
  valor: o teste `runner/tests/test_agent_output_openrouter.py`, com a fixture sintética
  `runner/tests/fixtures/openrouter_stream.jsonl`, trava esse comportamento (passos em 0, origem `main` ou
  `subagent` preservada, totais vindos do `result`).
- Passo com os quatro contadores em 0 aparece como “não informado pelo provedor”, calculado na leitura
  (`backend/app/services/usage.py`, `tokens_reported` em `get_call`; `docs/adr/f8e061c6-D6-passo-nao-informado-pelo-provedor-calcul.md`).
  Totais, custos e sinais não mudam.

## Conclusão provisória (sem captura ainda)

Hipótese **caso B ou C** da matriz abaixo: o provedor não preenche o `usage` das mensagens no stream normal. Só a
captura com `--include-partial-messages` separa os dois (B: valores no stream parcial; C: nem lá). Nada no
código sugere erro de leitura: o parser repassa o que o stream traz. Enquanto o **Resultado da captura** estiver
vazio, a conclusão vale como provisória e **não há correção de parser**: a marca “não informado” cobre os passos
zerados. Ativar sempre `--include-partial-messages`, alterar schema e editar o UC036 estão fora do escopo do card.

A conclusão também está no `docs/use-cases/UC036 - Inspecionar Chamadas de Agente e Realizar Triagem de Economia.md` (FA05); atualize os dois quando a captura for preenchida.

## Roteiro de captura (quem opera a instância)

Regras: repositório e saída bruta só em diretório temporário fora do repositório do produto; nenhum conteúdo
bruto (prompt, resposta, saída de ferramenta) vai para o repositório, para o PR, para a issue ou para o produto;
só o resumo numérico abaixo é compartilhado; o diretório temporário e a credencial são apagados ao fim.

Use um modelo barato e um prompt neutro, que provoque ao menos uma chamada de ferramenta e um subagente. Rode
duas vezes: o stream normal e o stream com `--include-partial-messages`.

Salve o bloco abaixo como script **fora do repositório** (ex.: `~/captura-openrouter.sh`) e rode com
`bash ~/captura-openrouter.sh`. Não cole o bloco num terminal interativo: lá o `trap ... EXIT` só dispara ao
fechar o shell (a saída bruta e a credencial ficam na sessão até lá) e, no zsh, `read -rsp` falha. Apague o
script ao fim, se quiser; ele não guarda credencial nem saída.

```bash
#!/usr/bin/env bash
set -u
# Ajuste só estas duas linhas: URL base do OpenRouter e id do modelo.
export ANTHROPIC_BASE_URL="https://openrouter.ai/api"
MODEL="<id-do-modelo-no-openrouter>"

work="$(mktemp -d)"; repo="$(mktemp -d)"
trap 'rm -rf "$work" "$repo"; unset ANTHROPIC_AUTH_TOKEN' EXIT
read -rsp "Chave do OpenRouter: " ANTHROPIC_AUTH_TOKEN; echo; export ANTHROPIC_AUTH_TOKEN
git -C "$repo" init -q
printf 'ola\n' > "$repo/a.txt"
PROMPT='Leia o arquivo a.txt, use o subagente (Task) para contar as linhas dele e responda apenas "ok".'

( cd "$repo" && claude -p "$PROMPT" --model "$MODEL" --output-format stream-json --verbose \
    > "$work/normal.jsonl" 2> /dev/null )
( cd "$repo" && claude -p "$PROMPT" --model "$MODEL" --output-format stream-json --verbose \
    --include-partial-messages > "$work/partial.jsonl" 2> /dev/null )

# Resumo numérico, sem nenhum texto. Mostra TODAS as chaves que vierem em cada `usage` (não só as quatro que o
# parser lê, para revelar nomes diferentes como `prompt_tokens`), com o valor quando é número ou booleano,
# `null` quando vem nulo e só o tipo nos demais casos (`texto:123` para número em string, `texto` para outro
# texto, `lista` para listas). Chave ausente não aparece; `usage` ausente aparece como `"usage": "ausente"` e
# `usage` nulo como `"usage": null`.
mask='def mask: if type == "object" then with_entries(.value |= mask)
  elif type == "number" or type == "boolean" or type == "null" then .
  elif type == "string" then (if test("^[0-9]+(\\.[0-9]+)?$") then "texto:" + . else "texto" end)
  else "lista" end;
  def campo(o; k): if (o | type) == "object" and (o | has(k)) then (o[k] | mask) else "ausente" end;'
steps="$mask"' [inputs | select(.type=="assistant")] | group_by(.message.id) | map(last)
  | map({subagente: (.parent_tool_use_id != null),
         usage: campo(.message; "usage")})'
result="$mask"' select(.type=="result") | {usage: campo(.; "usage"), modelUsage: campo(.; "modelUsage")}'
partial="$mask"' select(.type=="stream_event") | .event | select(.type=="message_start" or .type=="message_delta")
  | {evento: .type, usage: (if has("usage") then campo(.; "usage") else campo(.message; "usage") end)}'

for f in normal partial; do
  echo "== $f: passos"; jq -nc "$steps" "$work/$f.jsonl"
  echo "== $f: result"; jq -c "$result" "$work/$f.jsonl"
done
echo "== partial: eventos de uso do stream parcial"; jq -c "$partial" "$work/partial.jsonl"
# Ao sair, o trap apaga $work, $repo e a credencial.
```

Confira que a saída acima só tem números, booleanos, `null` e marcadores de tipo (as chaves de `usage` são
nomes de contadores e as de `modelUsage` são nomes de modelo) antes de colar o resumo no **Resultado da
captura**. Num passo, distinga: chave ausente (não aparece), `null` (o provedor mandou a chave sem valor) e `0`.

## Como ler o resultado

| Caso | O que a captura mostra | Conclusão | Ação |
| --- | --- | --- | --- |
| A | No stream normal, o `usage` das mensagens traz contadores diferentes de 0 (ex.: `input_tokens` > 0 em todas as mensagens principais), ou traz tokens sob outros nomes (ex.: `prompt_tokens`/`completion_tokens`) ou como número em texto (`texto:123`), e o parser os registra como 0 | O provedor informa e o runner lê errado | Corrigir `_collect_step` com uma fixture derivada do formato real em `runner/tests/` (Fase 3 do plano do card) |
| B | No stream normal os contadores são 0, mas com `--include-partial-messages` os eventos `message_start`/`message_delta` trazem valores | O provedor informa só no stream parcial | Sem correção de parser neste card; a marca “não informado” cobre; avaliar o stream parcial como ajuste posterior na #501 |
| C | Contadores em 0 nos dois modos, com `result.usage` preenchido ou não | O provedor não informa tokens por mensagem | Sem correção; a marca “não informado” é a resposta definitiva |

Compare também a soma dos passos principais com `result.usage`: o `result` inclui as chamadas dos subagentes,
então a soma dos passos não precisa fechar com ele.

## Resultado da captura

_Ainda não executada. A pessoa que operar a instância cola aqui só o resumo numérico (sem conteúdo bruto), a
data, o modelo e a versão do Claude Code, e indica o caso (A, B ou C)._

## Texto pronto para o PR e para a issue-mãe (#501)

> **Investigação do OpenRouter (D7).** Não há harness OpenRouter: as execuções usam o harness `claude` com
> `ANTHROPIC_BASE_URL`. O parser do runner repassa o `usage` de cada mensagem do stream normal e não inventa
> valor; passos com os quatro contadores em 0 já aparecem como “não informado pelo provedor” (D6), sem mudar
> totais nem custos. Conclusão provisória, sem captura controlada ainda: caso B/C, o provedor não informa os
> tokens por mensagem no stream normal, então **não há correção de parser** neste card. Se a captura mostrar o
> caso A, a correção de `_collect_step` entra numa iteração do card; se mostrar o caso B, ativar
> `--include-partial-messages` fica como ajuste posterior na #501. Nenhum conteúdo bruto de stream, prompt ou
> resposta foi guardado no repositório ou no produto; a fixture é sintética.
