# ADR: Levantamento das referências do sistema no Runner

## Contexto
O RF-04 exige que arquivos alterados, commits e link do PR existam sem depender do agente. O servidor não acessa o código (RNF-01). O PR normalmente nasce na Review pela ação `ensure_pull_request`, que roda antes dos agentes, mas um agente também pode abri-lo antes. `card.pr_url` só é atualizado pelo `JOB_FINISHED` daquela ação.

## Decisão
Ao fim de um job bem-sucedido de coluna produtora, o Runner:
1. faz um fetch de melhor esforço de `origin/<base_branch>`;
2. calcula o merge-base com `HEAD`;
3. lista os arquivos alterados (`diff --name-status -M <merge-base> HEAD`) e os commits (`rev-list <merge-base>..HEAD`);
4. consulta o PR com `gh pr view` (só leitura);
5. envia tudo em `JOB_FINISHED.handoff_system_refs`.

Uma falha no levantamento gera o aviso `handoff_system_refs_failed` e não derruba a coluna.

## Consequências
- O que vai para o PR é exatamente o que aparece como alterado.
- A conferência de existência (D4) reaproveita o mesmo diff.
- Cada job produtor ganha um fetch e uma consulta ao `gh`.
- Commits locais aparecem antes de serem empurrados.

## Alternativas
- **Incluir a worktree não commitada:** rejeitada, porque mistura temporários e trabalho fora do PR.
- **Só `card.pr_url`:** rejeitada como fonte principal, porque perde PRs abertos por agentes. Fica como reserva.
- **Sem fetch:** rejeitada, porque uma base defasada atribui ao card commits que são da base.