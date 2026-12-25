# ADR: Lista de skills do cadastro como regra no Claude

## Contexto
Hoje a lista de skills do cadastro só vira uma frase no prompt, e todas as skills do repositório continuam visíveis. O Claude Code permite desligar skills (`skillOverrides` em `off`) ou todas de uma vez (`--disable-slash-commands`). Já a negação `Skill(<nome>)` bloqueia a chamada sem garantia de tirar a skill da lista.

## Decisão
Num passo de card no Claude, o runner descobre as skills do repositório e do usuário e desliga as que não estão na lista. Lista vazia desliga todas. A negação `Skill(<nome>)` acompanha cada skill desligada. Skill listada que não existe gera o aviso `skill_not_found` sem falhar o passo. Se o comando do runner não tem `{tool_flags}`, nem a seleção nem a regra chegam ao Claude, e o passo registra `tool_flags_missing`. A frase de skills permitidas sai do texto no Claude.

## Consequências
- O primeiro turno perde a listagem das skills não usadas.
- O agente só enxerga o que o cadastro prevê.
- Skills de plugin de marketplace ficam fora do controle.
- O cadastro mostra, no detalhe do agente, as skills que a última execução da versão não achou.

## Alternativas
- Negar `Skill(<nome>)`: sem ganho garantido no contexto.
- Esconder diretórios: altera a worktree.
- `--bare`: descarta CLAUDE.md e o MCP.