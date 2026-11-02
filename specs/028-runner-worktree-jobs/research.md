# Research — 028 Execução de jobs do runner em worktrees isoladas

Cada item segue o formato **Decisão / Motivo / Alternativas**. Esta spec substitui a 025 (não implementada). R1–R19 trazem as decisões da 025 que continuam válidas, revisadas contra o código atual. R20 em diante tratam do que mudou com as features 026 (vários quadros) e 027 (handoff entre colunas).

Não restou nenhum NEEDS CLARIFICATION no Technical Context.

---

## Decisões de produto (questões em aberto da 025)

### R1. Comando de setup alterado

- **Decisão**: o marcador local de cada worktree guarda o SHA-256 do comando de setup que rodou com sucesso. No início de cada job, o runner compara com o hash do comando recebido no dispatch. Hash diferente, ou worktree *não preparada*, faz o setup rodar de novo antes dos agentes. Não existe ação manual (FR-034).
- **Motivo**: o próximo job é o gatilho natural e não pede mensagem nova no protocolo. Worktrees paradas não gastam CPU.
- **Alternativas**: preparar todas as worktrees ao salvar a configuração (CPU e disco com worktrees ociosas, broadcast); botão "preparar de novo" (UI sem demanda clara); nunca preparar de novo (setup desatualizado em silêncio).

### R2. Liberação com o runner offline

- **Decisão**: reconciliação pelo runner. Logo depois do `RUNNER_REGISTERED`, o backend envia `WORKTREE_SYNC` com os ids dos cards ativos (não arquivados) e das entregas ativas (não arquivadas) do projeto. O runner remove as worktrees de card e de entrega que não estão nas listas e não têm job rodando. O `WORKTREE_RELEASE` continua existindo para a limpeza imediata com o runner online (FR-036, FR-039).
- **Motivo**: idempotente e sem estado no backend. Cobre runners desligados por semanas, cards excluídos e quadros excluídos (026), cujos cards arquivados somem do banco sem aviso ao runner.
- **Alternativas**: fila persistente de liberações no backend (tabela nova e entrega por runner); só `prune` ao subir (não remove worktrees que ainda existem no disco).

### R3. Uso de disco

- **Decisão**: fora desta entrega. O runner registra no log do job o caminho da worktree (FR-041). A limpeza no fim do ciclo e o R2 limitam o crescimento ao número de cards e entregas ativos.
- **Motivo**: medir disco (`du` com `node_modules`) é caro, e a spec não tem critério sobre isso.
- **Alternativas**: teto por projeto (exige política de despejo, que é a "limpeza por tempo" fora de escopo); alerta na UI (telemetria nova).

### R4. Cancelamento não libera a worktree

- **Decisão**: o `WORKTREE_RELEASE` de card é enviado só quando o card é **arquivado** (Produção ou junto com a entrega) ou **excluído**. Cancelar o job (`cancel_card`, `stop_card_agent`, mover com `force`) não libera (FR-037).
- **Motivo**: `CANCELLED` é o status de um *job* interrompido e continua em `RETRYABLE`. Apagar a worktree perderia o trabalho não commitado justo quando o usuário vai clicar em *Tentar novamente*. A spec 028 já nasce com essa regra (a 025 tinha divergência no RF-12).
- **Alternativas**: liberar no cancelamento (perde trabalho retomável); guardar por um tempo (limpeza por tempo, fora de escopo).

### R5. Ordem da fila

- **Decisão**: uma única fila FIFO por projeto, com cards de todos os quadros e fases juntos, ordenada por `queued_at` com `id` como desempate. Fases não têm prioridade (FR-020). Exceção do auto-avanço: R22.
- **Motivo**: regra simples e uma posição só na UI. Priorizar fases depois é uma mudança no `ORDER BY`.
- **Alternativas**: fases primeiro (cards podem esperar indefinidamente); fila por quadro (posições diferentes para a mesma vaga, e o limite é do runner, não do quadro).

### R6. Timeout do setup

- **Decisão**: constante `SETUP_TIMEOUT_SECONDS = 1800` (30 min), sem configuração. Ao estourar, o processo é morto e o job falha como num setup com erro. Cancelar o job também interrompe o setup (FR-033, FR-035).
- **Motivo**: instalar dependências pode demorar, mas não pode prender uma vaga para sempre.
- **Alternativas**: campo por projeto (UI e validação sem demanda); sem timeout (vaga presa).

### R7. Nome do status e textos

- **Decisão**: valor técnico `waiting_slot` em `CardStatus` e `StageStatus`. Textos:
  - card: **"Aguardando vaga (Nº)"**, ex.: "Aguardando vaga (1º)"; sem posição conhecida, só "Aguardando vaga";
  - fase: **"Aguardando vaga — posição N na fila"**;
  - tooltip: "Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar.";
  - `queued` continua "Aguardando runner".
- **Motivo**: segue o padrão de `StatusBadge.tsx` (valores em minúsculas, rótulos em português).

### R8. Runners antigos

- **Decisão**: o protocolo sobe de **5 para 6** (a v5 já foi usada pela 027). Runners com versão menor que 6 são recusados no registro com o fluxo `RunnerOutdatedError` / close 4426 que já existe (FR-017).
- **Motivo**: um runner v5 rodaria jobs no clone do usuário, ignoraria `WORKTREE_*` e o limite, e quebraria o SC-001 sem dar sinal. É a mesma política das versões 2 a 5. O runner fica no mesmo repositório (`uv sync`).
- **Alternativas**: tratar o runner v5 como limite 1 (o clone continua sendo alterado; o objetivo principal falha).

---

## Decisões técnicas

### R9. Contagem de vagas no backend

- **Decisão**: `RunnerConnection.active_jobs` passa a mapear `job_id -> ActiveJob(kind, task_id)`, com `kind ∈ {card, stage, discover}`. Hoje o valor `None` serve tanto para fase quanto para Discover. `slot_jobs` conta só `card` e `stage`. `pick_runner(project_id, max_parallel=None)` devolve o runner com menos `slot_jobs` entre os que estão abaixo do limite; sem limite (Discover), o comportamento atual (menos `active_jobs`). `has_runner(project_id)` separa *sem runner* de *sem vaga*.
- **Motivo**: FR-015 e SC-005. O `on_runner_lost` também deixa de adivinhar entre fase e Discover pela busca do `job_id` no JSON da fase.
- **Pontos que gravam em `active_jobs` hoje**: `_dispatch_card_job`, `run_stage`, `dispatch_discover_turn`; leem: `_cancel_job`, `find_job`, `on_runner_lost`, `handle_*_finished`, `cancel_discover_job`.

### R10. Corrida no despacho da fila

- **Decisão**: um `asyncio.Lock` por projeto no `Orchestrator` (`_slot_lock(project_id)`) envolve toda decisão "tem vaga → despacha", no dispatch direto e no `drain_queue` (FR-022).
- **Motivo**: sem o lock, dois `JOB_FINISHED` quase simultâneos podem despachar o mesmo item duas vezes ou passar do limite. O backend roda num processo só (o `ConnectionManager` já é em memória), então o lock em memória basta.
- **Cuidado**: o lock não é reentrante. `drain_queue` chama o dispatch interno *sem* readquirir o lock (`_dispatch_card_job_locked`), e o `move_card` do auto-avanço é chamado fora do lock (R22).

### R11. Limite no runner (semáforo redimensionável)

- **Decisão**: `SlotLimiter` em `runner/agentic_runner/slots.py`, com `asyncio.Condition`. `acquire()` espera enquanto `active >= limit`; `set_limit(n)` notifica quem espera; reduzir o limite não interrompe ninguém (FR-016). Limite inicial 1 até chegar o `RUNNER_REGISTERED`. `asyncio.Semaphore` não serve porque não redimensiona.
- **Motivo**: o semáforo é proteção (o backend já escolhe runner com vaga), mas precisa refletir `RUNNER_CONFIG` em tempo de execução.

### R12. Locks no runner

- **Decisão**:
  - `origin_lock` para git no clone de origem (`fetch`, `worktree add/remove/prune`, `checkout --detach` do FR-007), segurado só durante essas chamadas;
  - um lock por worktree (`dict[Path, asyncio.Lock]`), segurado pelo job durante toda a execução e por `release`/`sync`, o que faz a remoção esperar o job (FR-038);
  - o `_repo_lock` atual sai.
- **Motivo**: `git fetch` concorrente no mesmo repositório disputa `.git/*.lock` (as worktrees compartilham o object store). O `DiscoverWorktree` não usa o `origin_lock` e continua tratando falha de fetch como aviso (FR-011).

### R13. Criação da worktree de card

- **Decisão**: `ensure_card_worktree`:
  1. se `<path>/.git` existe e `rev-parse --abbrev-ref HEAD == branch`, reaproveita;
  2. senão, `worktree prune` e:
     - branch local existe → `git worktree add <path> <branch>`;
     - `origin/<branch>` existe → `git worktree add -b <branch> <path> origin/<branch>` (card mudou de runner, FR-002);
     - senão → `git worktree add -b <branch> <path> <start>`, com `start ∈ origin/<base>, <base>, HEAD`, como `checkout_branch` faz hoje.
- **Motivo**: com outro runner, o branch local não existe e o `origin/<branch>` tem os commits do runner anterior; partir de `origin/<base>` perderia esses commits.

### R14. Branch do card em checkout em outro lugar (FR-007, FR-008)

- **Decisão**: o `worktree add` falha com `is already checked out at '<p>'` / `is already used by worktree at '<p>'`. Então:
  - `<p>` é o clone de origem e `git status --porcelain` está vazio → `git checkout --detach` no clone, log `⚠ Clone <repo> estava no branch <b>; foi desanexado (detached HEAD) para criar a worktree do card` e uma nova tentativa;
  - clone com mudanças → falha com `O branch <b> está em checkout em <repo> com mudanças pendentes. Faça commit ou stash e troque de branch (ex.: git switch <base>) e tente de novo.`;
  - `<p>` é outra worktree do usuário → falha equivalente citando `<p>`.
- **Motivo**: é a migração natural de quem usava o runner antigo, que deixava o clone no branch do último card.

### R15. Atualização da worktree da entrega sem perder artefatos

- **Decisão**: antes de cada fase, `fetch origin <base>` (sob o `origin_lock`) e `git checkout --detach origin/<base>` **sem `--force`**. Arquivos não rastreados e alterações rastreadas sem conflito ficam. Conflito ou fetch falho viram aviso no log e a fase roda na versão atual (FR-003).
- **Motivo**: os arquivos gerados numa fase precisam estar na seguinte. O `--force` do Discover descartaria alterações rastreadas.

### R16. Marcador de setup

- **Decisão**: `<data_dir>/worktrees/<project_id>/<cards|deliveries>/<id>.state.json` com `{"prepared": bool, "setup_hash": str | null}`. Fica fora da worktree (não aparece no `git status` nem no snapshot do `WorkspaceGuard`) e é removido junto com ela. Sem comando, `prepared = true` e `setup_hash = null`. Sem arquivo, a worktree conta como não preparada.

### R17. Execução do setup

- **Decisão**: `run_streaming(setup_command, cwd=worktree, on_output=log, env=…)` em shell, limitado por `asyncio.wait_for(…, SETUP_TIMEOUT_SECONDS)`. Ambiente com `AGENTIC_WORKTREE=<path>` e `AGENTIC_ORIGIN_REPO=<repo_path>` (FR-032). Roda dentro da vaga do job e fora do `origin_lock`. O cabeçalho vai no log como `system`; a saída como `stdout`/`stderr`.
- **Motivo**: a variável do clone resolve o caso do `.env` (`cp "$AGENTIC_ORIGIN_REPO/.env" .`) sem um recurso de "copiar arquivos".

### R18. Despacho de fase em espera

- **Decisão**: uma fase em `waiting_slot` não guarda payload. Ao despachar, `_dispatch_stage` recalcula `steps` e `context` com o estado atual. Enquanto espera, `run_stage` responde `ConflictError("Phase is waiting for a free slot")`, e o editor fica bloqueado. Fase em `waiting_slot` entra em `active_work`; card em `waiting_slot` entra em `ACTIVE_CARD_STATUSES` (FR-023, FR-026, FR-027).
- **Motivo**: o pipeline e os artefatos aprovados podem mudar durante a espera.

### R19. Itens em espera quando todos os runners caem

- **Decisão**: continuam em `waiting_slot`. Quando um runner conecta, `drain_queue` despacha, numa passada FIFO por `queued_at`, os cards `queued` e os `waiting_slot` (e as fases `waiting_slot`). `queued` passa a preencher `queued_at` também; o `on_runner_online` deixa de ordenar por `updated_at` (FR-021).
- **Motivo**: o estado fica no banco e sobrevive a reinícios; os itens não trocam de status à toa enquanto a conexão oscila.

---

## Integração com o sistema atual (026 e 027)

### R20. Número do protocolo, da migração e da ADR

- **Decisão**:
  - protocolo **v6** (`RUNNER_PROTOCOL_VERSION = 6` no backend e `PROTOCOL_VERSION = 6` no runner); o comentário da constante ganha a linha da v5 ("would ignore worktrees, the slot limit and WORKTREE_*");
  - migração **`0015_runner_worktrees.py`** com `revision = "0015"` e `down_revision = "0014"` (`0013_kanban_boards` e `0014_card_handoffs` já existem);
  - **ADR-0018** (`adr-0018-runner-job-worktrees.md`); 0015 foi reservada pela 025 e não chegou ao repositório, 0016 e 0017 são das features 026 e 027. Usar 0018 evita reaproveitar um número que já circulou em documentos.
- **Motivo**: a 025 assumia v4 → v5 e migração `0013`, ambos ocupados.
- **Testes**: `backend/tests/test_ws_protocol_v6.py` segue o modelo de `test_ws_protocol_v5.py`; `test_migration_0015.py` segue `test_migration_0014.py`.

### R21. `project_id` no runner

- **Decisão**: o runner já é registrado para um único projeto (o token é do projeto) e guarda `executor.project_id` no `RUNNER_REGISTERED`, que o Discover usa para montar o caminho da worktree. As worktrees de card e de entrega usam esse mesmo `project_id`. **Não** se adiciona `project_id` ao `JOB_DISPATCH` nem ao `STAGE_DISPATCH`.
- **Motivo**: evita campo redundante no protocolo. Se o runner ainda não recebeu `RUNNER_REGISTERED` não há como ter recebido um dispatch.
- **Alternativas**: `project_id` em cada dispatch, como a 025 propunha (redundante).

### R22. Auto-avanço e a fila

- **Decisão**: quando um job de card termina com sucesso numa coluna com `auto_advance`, o card que avança **herda a vaga** que acabou de liberar: o `move_card` do auto-avanço despacha antes do `drain_queue`, e esse despacho direto não entra na fila mesmo que haja itens esperando. Em qualquer outro despacho direto (mover à mão, retry, restart), se já houver itens esperando no projeto, o novo item entra em `waiting_slot` no fim da fila, e o `drain_queue` decide.
- **Motivo**: a cadeia de colunas de um card é um fluxo contínuo; mandá-la para o fim da fila a cada coluna multiplicaria a latência de cada card pelo tamanho da fila. Já um item novo, disparado por um humano, não deve furar a fila de quem chegou antes (FR-020).
- **Implementação**: `handle_job_finished` sinaliza `inherit_slot=True` para o `move_card` → `trigger_column` → `_dispatch_card_job`; ao final, chama `drain_queue`. O comportamento atual de handoff (gravar a versão produzida **antes** do auto-avanço, 027 R4) não muda.
- **Alternativas**: FIFO estrita também para o auto-avanço (cadeias longas ficam muito lentas com fila cheia); auto-avanço com prioridade total sobre a fila inteira (é o que esta decisão faz só para o card que liberou a vaga).

### R23. Handoff no despacho a partir da fila

- **Decisão**: o despacho a partir da fila passa pelo mesmo `trigger_column` → `_dispatch_card_job` de hoje. Com isso, numa coluna consumidora, o handoff entregue é o mais recente **no momento do despacho**, e a regra da 027 de falhar o card quando não há handoff (`HANDOFF_UNAVAILABLE`) vale também para o item que esperou vaga. A checagem do handoff continua **antes** da decisão de vaga: um card sem handoff disponível falha na hora, sem ocupar lugar na fila.
- **Motivo**: FR-010 e FR-023. Não é preciso guardar nada do handoff no item da fila.
- **Regressão**: `test_handoff_dispatch.py`, `test_card_handoffs.py` e `runner/tests/test_executor_handoff.py` continuam passando sem alteração de expectativa (SC-010).

### R24. Quadros (026) e a fila

- **Decisão**: a fila é por projeto, não por quadro. O `GET /slot-queue` e o evento `SLOT_QUEUE` trazem `board_id` em cada item de card, para que o Kanban de um quadro mostre a posição global do card. A posição é contada entre todos os itens `waiting_slot` do projeto.
- **Colunas e quadros alterados durante a espera**: o despacho lê a coluna do card na hora (`board_service.find_column` / `get_column_steps`), então agentes, handoff e auto-avanço novos valem automaticamente. Uma coluna com card em `waiting_slot` conta como coluna com card ativo (o card não está arquivado), então não pode ser removida (026 FR já existente). Um quadro só é excluído sem cards ativos; os cards arquivados que vão com ele são limpos pelo `WORKTREE_SYNC` (R2).
- **Ações de coluna**: `COLUMN_ACTIONS` continua chaveado pela chave da coluna (ex.: `ensure_pull_request`), e a ação passa a rodar na worktree do card.

### R25. Mensagens de cancelamento e o `JOB_STARTED`

- **Decisão**: o runner só emite `JOB_STARTED` depois de obter a vaga no `SlotLimiter` e a worktree pronta (setup incluído). Um `JOB_CANCEL` que chega enquanto o job espera vaga no runner cancela a tarefa normalmente (o `cancel` do executor já cancela a `asyncio.Task`), e a espera no `SlotLimiter` não vaza vaga.
- **Motivo**: o backend marca o card como `RUNNING` ao despachar. Com o limite aplicado nas duas pontas, a espera no runner só acontece em janelas curtas (ex.: limite reduzido logo após um despacho), e precisa ser cancelável.
