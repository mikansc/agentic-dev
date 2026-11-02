# ADR-0018: Jobs do runner em worktrees isoladas, com limite de paralelismo e fila por vaga

**Status**: Proposto | **Data**: 2026-11-02 | **Feature**: [028-runner-worktree-jobs](spec.md) | **Relacionado**: [ADR-0012](../019-product-discover-flow/adr-0012-discover-sessions.md) (worktree do Discover), [ADR-0016](../026-multiple-kanban-boards/adr-0016-multiple-kanban-boards.md) (vários quadros), [ADR-0017](../027-kanban-column-handoff/adr-0017-kanban-column-handoff.md) (handoff entre colunas)

## Contexto

O Local Runner executa jobs de card e de fase direto no clone `--repo`, serializados por um `_repo_lock` global. Com isso não há paralelismo, o clone do usuário tem o branch trocado e o `WorkspaceGuard` só é seguro porque os jobs rodam um de cada vez. Desde a ADR-0016 um projeto tem vários quadros, e desde a ADR-0017 as colunas trocam handoff; os dois continuam passando pelo mesmo despacho de card. A constituição exige um ADR para mudanças no protocolo do runner e no esquema do banco.

Esta decisão substitui a proposta da feature 025, que nunca foi implementada e assumia o protocolo v5 e a migração 0013, hoje ocupados pela 027 e pela 026.

## Decisão

1. **Worktrees**:
   - cada card roda em `<data_dir>/worktrees/<project>/cards/<card>`, com o seu branch em checkout, reaproveitada em todas as colunas de qualquer quadro;
   - cada entrega roda em `…/deliveries/<delivery>`, em detached HEAD de `origin/<base>`, atualizada sem `--force` antes de cada fase;
   - o clone `--repo` vira só origem. O `_repo_lock` dá lugar a um `origin_lock` curto e a um lock por worktree;
   - o `project_id` das worktrees é o do `RUNNER_REGISTERED`.
2. **Protocolo v6**:
   - `RUNNER_REGISTERED.max_parallel`;
   - mensagens novas `RUNNER_CONFIG`, `WORKTREE_SYNC` e `WORKTREE_RELEASE`;
   - `setup_command` no `JOB_DISPATCH`; `base_branch` e `setup_command` no `STAGE_DISPATCH`;
   - runners v5 são recusados.
3. **Esquema** (migração `0015`, depois da `0014`):
   - `projects.max_parallel INT NOT NULL DEFAULT 2 CHECK 1..8`;
   - `projects.worktree_setup_command TEXT NULL`;
   - `task_cards.queued_at` e `delivery_stage_data.queued_at` (`TIMESTAMPTZ NULL`);
   - status `waiting_slot` em `CardStatus` e `StageStatus`.
4. **Fila**:
   - FIFO única por projeto (cards de todos os quadros e fases), derivada de `queued_at`;
   - drenada sob um lock por projeto quando chega `JOB_FINISHED` ou `STAGE_FINISHED`, quando um runner conecta e quando o `max_parallel` aumenta;
   - o card que avança por `auto_advance` herda a vaga que acabou de liberar;
   - o despacho a partir da fila passa pelo mesmo caminho do despacho direto, então agentes, handoff e auto-avanço são lidos no momento do despacho;
   - `pick_runner` escolhe o runner com menos jobs de card/fase entre os que estão abaixo do limite. O Discover fica fora da contagem.
5. **Limpeza**:
   - `WORKTREE_RELEASE` quando o card é arquivado ou excluído e quando a entrega é arquivada ou excluída;
   - `WORKTREE_SYNC` reconcilia na conexão;
   - cancelar um job não libera a worktree.

## Consequências

- Jobs independentes rodam em paralelo, inclusive entre quadros, e o clone do usuário fica intacto (exceto pelo desanexo automático registrado no log).
- Cada card ativo ocupa no disco uma cópia da working tree mais as dependências. A limpeza no fim do ciclo e o `WORKTREE_SYNC` limitam esse uso aos cards e entregas ativos.
- O que não foi commitado fica preso ao runner onde o card rodou. Se o card mudar de runner, ele recomeça do branch (de `origin/<branch>` quando já foi enviado).
- Todo runner precisa ser atualizado junto com o backend (v6).
- O handoff e os quadros não mudam de contrato; a fila apenas adia o despacho.
