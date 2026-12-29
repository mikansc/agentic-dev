# ADR: Modos de sandbox do Codex nas execuções da plataforma

## Contexto
Agentes são somente leitura por padrão e o PRD aceita *melhor esforço mais desfazimento automático*. Agentes com escrita fazem commit e push num worktree cujo gitdir fica fora da árvore de trabalho, sujeitos à política de comandos do operador. O Codex oferece `read-only`, `workspace-write` (com `--add-dir` e rede configurável) e `danger-full-access`, além de regras de execução que podem proibir comandos.

## Decisão
- Sempre `approval_policy=never`.
- Sem escrita: `--sandbox read-only` mais o `workspace_guard` existente.
- Com escrita: `--sandbox workspace-write`, `--add-dir <gitdir comum>` e rede ligada, com a política do operador gerada como regras `forbidden`. Sem suporte a regras, falha fechada.

## Consequências
- Há dupla barreira no somente leitura e uma barreira do sistema operacional fora do repositório na escrita.
- A política do operador fica garantida ou a execução não acontece.
- Escritas fora do repositório e do gitdir são bloqueadas e podem exigir ajuste futuro.

## Alternativas
- **`danger-full-access` na escrita:** paridade literal com as outras ferramentas, mas sem barreira. Rejeitada.
- **`workspace-write` sem rede:** quebra o push. Rejeitada.
- **Só o sandbox no somente leitura:** perde a defesa em profundidade e o aviso. Rejeitada.