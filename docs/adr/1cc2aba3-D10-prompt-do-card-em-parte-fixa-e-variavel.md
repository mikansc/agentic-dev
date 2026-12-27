# ADR: Parte fixa do prompt do card no system prompt

## Contexto
O prompt do card vai inteiro como mensagem do usuário, com as instruções fixas misturadas ao card, ao épico e ao handoff. O system prompt do Claude Code traz cwd, data e git status, que variam por execução, então tudo o que vem depois deles não é reaproveitado entre execuções. O Claude Code oferece `--append-system-prompt-file` e `--exclude-dynamic-system-prompt-sections`, esta última para mover contexto variável para a primeira mensagem.

## Decisão
O builder separa a parte fixa (prompt do agente, regras de workspace, handoff e veredito) da variável. No Claude, a fixa vai para o fim do system prompt, por arquivo e com a flag de seções dinâmicas, pelo placeholder novo `{system_prompt_flags}`. Nos outros harnesses e nos templates personalizados sem o placeholder, as duas partes vão concatenadas na nova ordem. A adoção depende da medição. Sem ganho, só a reordenação é entregue.

## Consequências
- A parte fixa de cada agente pode ser reaproveitada entre execuções.
- Handoff e veredito mantêm texto e extração.
- O agente lê o próprio prompt como system prompt, e isso é acompanhado pelo relatório.

## Alternativas
- Só reordenar a mensagem do usuário: ganho limitado; é o plano B.
- `--system-prompt`: perde o prompt padrão e anula a flag.
- Desligar as instruções de git: risco para agentes que abrem PR.