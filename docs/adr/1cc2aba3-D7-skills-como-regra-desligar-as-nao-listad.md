# ADR: Lista de skills do cadastro como regra no Claude

## Contexto
Hoje a lista de skills do cadastro só vira uma frase no prompt, e todas as skills do repositório continuam visíveis. O Claude Code permite desligar skills (`skillOverrides` em `off`) ou todas de uma vez (`--disable-slash-commands`). Já a negação `Skill(<nome>)` bloqueia a chamada sem garantia de tirar a skill da lista.

## Decisão
Num passo de card no Claude, o runner descobre as skills do repositório e do usuário e desliga as que não estão na lista. Lista vazia desliga todas. Skill listada que não existe gera o aviso `skill_not_found` sem falhar o passo. A frase de skills permitidas sai do texto no Claude.

## Consequências
- O primeiro turno perde a listagem das skills não usadas.
- O agente só enxerga o que o cadastro prevê.
- Skills de plugin de marketplace ficam fora do controle.
- O mecanismo é confirmado na medição, com a negação de `Skill` como plano B.

## Alternativas
- Negar `Skill(<nome>)`: sem ganho garantido no contexto.
- Esconder diretórios: altera a worktree.
- `--bare`: descarta CLAUDE.md e o MCP.