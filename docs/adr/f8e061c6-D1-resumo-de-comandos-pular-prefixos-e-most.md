# ADR: Resumo de comandos com prefixos pulados e arquivos lidos pelo terminal

## Contexto
O ADR `0be1387e-D3` definiu que o alvo de um comando de terminal guarda só o programa do primeiro segmento (mais o subcomando de CLIs conhecidas). O estudo da #501 mostrou dois efeitos: 16,3% da entrada do Claude aparece como “cd”, e as leituras por `cat` e `sed` não dizem qual arquivo foi lido. Isso esconde a leitura de código e impede medir a releitura entre colunas. A regra de privacidade (só tamanhos e resumos, caminhos fora do repositório mascarados) continua valendo.

## Decisão
- `summarize_command` quebra o comando inteiro em segmentos por `&&`, `;` e quebra de linha e pula, em sequência, os segmentos iniciais `cd`, `export` e `pushd`. Se não sobrar comando, o resumo é o próprio prefixo.
- Para `cat`, `sed`, `head`, `tail`, `nl` e `rtk read`, o alvo é `programa caminhos`. Os caminhos são relativos ao repositório a partir da pasta corrente (ver o ADR da pasta corrente) e ficam `(fora do repo)` quando saem dele. Opções, expressão do `sed`, número de linhas e destino de redirecionamento nunca entram.
- Um operando dinâmico (variável, expansão, glob, substituição) ou a falta de operando reduz o alvo ao programa.
- O teto de 200 caracteres é respeitado por caminho inteiro; o excedente vira ` (+N)` e marca `truncated`.
- Os demais comandos seguem a regra do `0be1387e-D3`.

## Consequências
- Não há mudança de contrato, schema ou tela; só muda o texto de `target`. Instância e Runner antigos seguem compatíveis.
- A regra vale para todos os harnesses e tipos de execução que registram passos.
- Os sinais de economia não mudam, porque olham nomes de ferramentas.
- Chamadas antigas mantêm o resumo antigo; as medidas comparativas precisam separar antes e depois.
- `sed -i` aparece como leitura; caminhos dinâmicos não são identificados.

## Alternativas
- Parser de shell completo (`bashlex`): dependência nova, sem ganho para variáveis.
- Expressões regulares sobre o texto bruto: frágeis com aspas.
- Guardar o comando bruto e resumir na instância: viola a regra de privacidade.