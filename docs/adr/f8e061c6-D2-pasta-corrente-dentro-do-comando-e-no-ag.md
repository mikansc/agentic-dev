# ADR: Pasta corrente no resumo de leituras por terminal

## Contexto
O resumo de leituras (`cat` e afins) precisa resolver caminhos relativos a partir da pasta em que o agente entrou (RF-07). No Claude Code, o `cd` do Bash persiste entre chamadas apenas no agente principal e só quando o comando termina com sucesso dentro do repositório. Subagentes começam na raiz. O parser do Runner hoje resume cada comando sem estado.

## Decisão
- Dentro do mesmo comando, `cd` e `pushd` estáticos mudam a pasta base dos segmentos seguintes. Um destino dinâmico deixa a pasta desconhecida, e os caminhos relativos mostram só o programa.
- No harness Claude, o parser acompanha a pasta do agente principal entre comandos. Ela só é aplicada quando o `tool_result` da chamada volta sem erro e o destino é estático e fica dentro do repositório. Fora do repositório, a pasta volta à raiz; com destino dinâmico, fica desconhecida.
- Comandos de subagentes partem sempre da raiz. No agy, vale o `Cwd` explícito do `run_command`.

## Consequências
- Os caminhos gravados correspondem ao arquivo de fato lido, o que é condição para medir a releitura por arquivo.
- O parser passa a consumir eventos `tool_result`.
- Há acoplamento com o comportamento do Claude Code, coberto por testes com fixtures de stream.
- Quando a pasta fica desconhecida, perde-se o arquivo, mas nunca se grava um caminho errado.

## Alternativas
- Considerar a pasta só dentro do mesmo comando: grava caminhos errados depois de um `cd` anterior.
- Forçar a variável que reinicia a pasta a cada comando: muda o comportamento dos agentes.

## Notas de implementação
- O Runner acompanha a pasta corrente do agente principal em `runner/agentic_runner/tools/agent_output.py` (`_main_cwd` e `_pending_cwd`): a pasta só é aplicada quando o `tool_result` da chamada volta; um `tool_result` com erro descarta a mudança pendente e a pasta continua a anterior.
- Enquanto há uma mudança de pasta pendente (sem `tool_result` ainda), o próximo comando parte de pasta desconhecida, nunca de um caminho presumido.
