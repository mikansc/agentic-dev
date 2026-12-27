# ADR: Continuidade da worktree, prompt de retomada, dupla falha e queda de conexão

## Contexto
Em `Executor._run_step`, hoje existe apenas uma execução de `_run_agent`, seguida da restauração condicional de `workspace_guard` (quando `not can_write`), checagem de `permission_denials`, extração de veredito (`verdict.py`) e `_handoff_finisher`. No backend, `orchestrator.py` já possui dois mecanismos de resiliência a desconexão: janela de grace `v15` (`adopt_jobs`, mantendo o `job_id` ativo quando o processo do Runner sobrevive) e `auto_resume_cards` (após `runner_disconnected`, reenfileirando o card do passo 0 com `resume_step_index = None`). O PRD define continuidade sem reversão para agentes com escrita (`RF-13`), reversão para somente leitura (`RF-13`), dupla falha bloqueando o restante da cadeia (`RF-15`), fluxo normal em sucesso (`RF-16`) e deixa em aberto o comportamento na queda de máquina durante o fallback.

## Decisão
1. **Agentes com escrita (`can_write=True`):** quando o principal falha por motivo elegível (`D3`), nenhuma reversão é feita na worktree. O prompt do fallback mantém exatamente a mesma entrada lógica (`chained`, `handoff`, contexto de card/épico, regras de workspace, `VERDICT_INSTRUCTION` e `HANDOFF_INSTRUCTION` quando aplicável) e acrescenta o bloco fixo `FALLBACK_CONTINUATION_INSTRUCTION`, alertando o agente de que a tentativa anterior foi interrompida por falha técnica do provedor/modelo, que podem existir alterações parciais na worktree e que ele deve inspecionar `git status` / `git diff` antes de concluir a tarefa.
2. **Agentes somente leitura (`can_write=False`):** o `finally` da tentativa principal executa `workspace_guard.restore(cwd, snap)` normalmente (registrando aviso `write_attempt` se houver), e a tentativa de fallback abre um novo `workspace_guard.snapshot(cwd)` com sua própria restauração em `finally`.
3. **Redação de segredos e tentativa única:** `LogCoalescer.set_secrets` passa a combinar os segredos do principal e do fallback durante todo o passo para evitar vazamento cruzado em logs ou mensagens de erro. O fallback executa no máximo uma vez; `asyncio.CancelledError` encerra o passo como `cancelled` sem nova tentativa.
4. **Sucesso vs dupla falha:**
   - Em sucesso do fallback: `permission_denials`, `extract_verdict` e `_handoff_finisher` (incluindo eventual `--resume` somente leitura no adapter/sessão do **fallback**) executam normalmente; o passo termina como `success`, permitindo continuação da cadeia e `auto_advance`.
   - Em falha do fallback: o passo termina como `failed`, `error` combina os motivos das duas falhas (principal e fallback), os passos seguintes ficam `skipped`, o card vai para `failed` e **Tentar novamente** / **Reiniciar agente** / **Play** recomeçam sempre pelo modelo principal.
5. **Queda de conexão durante o fallback:**
   - **Desconexão transitória dentro do grace `v15`:** o processo do Runner permanece vivo executando o fallback no mesmo `job_id`; ao reconectar, `adopt_jobs` reassume o job e aguarda a conclusão normal do fallback.
   - **Queda que excede o grace ou encerra o processo do Runner:** o card transita para `runner_disconnected` e, quando uma máquina volta a ficar online, `auto_resume_cards` mantém o comportamento atual — reinicia a cadeia do passo 0 começando pelo modelo principal.

## Consequências
- **Positivas:** reaproveita progresso parcial em escrita e mantém coerência com efeitos externos já publicados; não altera a máquina de estados de `TaskCard` nem o contrato de `auto_resume_cards`; veredito e handoff funcionam de forma idêntica entre principal e fallback (inclusive entre harnesses diferentes como `claude` → `agy`).
- **Negativas / Riscos:** se a máquina cair definitivamente durante um fallback, a retomada automática voltará a testar o modelo principal primeiro (o que pode repetir uma falha rápida se o principal ainda estiver indisponível, acionando o fallback novamente uma única vez na nova execução).

## Alternativas
- **Reverter a worktree antes do fallback em agentes com escrita:** rejeitada por violar `RF-13`.
- **Persistir marcador `resume_on_fallback` em `TaskCard` para `auto_resume_cards`:** rejeitada por ampliar a superfície de estado em `task_cards` e divergir da regra geral de que novos disparos começam pelo modelo principal (`RF-10`).