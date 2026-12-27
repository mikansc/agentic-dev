# US035 - Excluir Clone Local e Worktrees de Projeto com Segurança

## 1. Identificação e Enquadramento
- **ID:** US035
- **Épico / Domínio:** Local Runner, Clones Locais e Execução Isolada
- **Prioridade:** P2
- **Superfícies:** Interface Web (`ProjectMachines` em `/projects/:projectId/settings`, `/runner` → `DeleteCloneModal`), API REST (`DELETE /api/v1/projects/{project_id}/repositories/{repository_id}/clones/{runner_id}`), WebSocket (`/ws/runners`, `/ws/clients`)
- **Casos de Uso Relacionados:** [UC033](../use-cases/UC033%20-%20Excluir%20Clone%20Local%20e%20Worktrees%20de%20Projeto%20com%20Seguranca.md)

## 2. História de Usuário
> **Como** operador de Local Runner liberando espaço em disco ou reinicializando um repositório local,
> **Quero** excluir remotamente pela interface web o clone `<raiz>/<repo>` e todas as worktrees do projeto em uma máquina específica com proteção contra jobs ativos, trabalho Git não salvo e escape de diretórios,
> **Para que** eu recupere espaço em disco sem perder commits/alterações locais por acidente e sem apagar nada no GitHub.

## 3. Contexto e Motivação
- Remover apenas `<raiz>/<repo>` deixa worktrees órfãs em `<data_dir>/worktrees/<repository_id>` e pode destruir trabalho local não enviado; além disso, deleção remota sobre sistema de arquivos exige confinamento estrito contra path traversal e symlinks (`docs/adr/2866c246-D1`, `D2`, `D4`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Exclusão limpa com remoção de clone e worktrees sem falso alerta
- **Dado** uma máquina própria online conectada em protocolo **v11+** (`can_delete = true`), com clone limpo e zero jobs ativos em qualquer projeto que compartilhe o mesmo `repo_slug`,
- **Quando** o usuário aciona **Excluir clone** em `ProjectMachines` ou `/runner` e confirma no `DeleteCloneModal`,
- **Então** o backend envia `CLONE_DELETE` correlacionado por `request_id`, `CloneDeleter` remove `<raiz>/<repo>` e `<data_dir>/worktrees/<repository_id>` em thread assíncrona mantendo heartbeats, limpa medições/estatísticas em todos os vínculos com o mesmo `repo_slug` sem marcar `removed_externally_at`, e atualiza UI via `CLONE_STATE` + `RUNNER_STATUS`.

### CA02 - Bloqueio por pendências Git e confirmação digitada para forçar
- **Dado** alterações não commitadas, branches com commits não enviados ou stashes detectados no clone ou em qualquer worktree (`cards`, `epics`, `discover`),
- **Quando** tenta excluir com `force = false`,
- **Então** retorna `409 clone_git_pending` listando `git_issues`, e `DeleteCloneModal` solicita digitar exatamente o nome da pasta do repositório (`confirm_name`) antes de permitir `force = true`.

### CA03 - Bloqueio absoluto quando há jobs ativos
- **Dado** qualquer job ativo do projeto rodando naquela máquina,
- **Quando** o usuário solicita exclusão (**mesmo com `force = true`**),
- **Então** o sistema recusa com `409 clone_active_jobs` listando os jobs em andamento e oferecendo apenas **Tentar novamente** (nunca forçar).

## 5. Regras e Restrições de Negócio
- **RN01:** `CloneDeleter` canonicaliza `repository_id` e confina estritamente as deleções a filho direto de `<root_dir>` (clone válido do repositório) e `<data_dir>/worktrees/<repository_id>`, rejeitando qualquer path traversal ou symlink externo.
- **RN02:** Exclusão nunca altera nem remove nada no repositório remoto do GitHub.
- **RN03:** `force = true` exige obrigatoriamente `confirm_name` igual ao nome da pasta do repositório (`422 confirm_name_mismatch` se divergir).
- **RN04:** Um `CLONE_DELETE_RESULT` só é aceito quando `request_id`, `runner_id` e `project_id` coincidem com a reserva do pedido; um resultado de outro projeto é descartado, mantém a reserva válida e não altera o estado do clone, de modo que a espera termina em `504 clone_delete_timeout` apenas se nenhum resultado correlato correto chegar antes do timeout (caso contrário, o resultado correto resolve a operação normalmente).

## 6. Cenários de Borda e Segurança
- **CB01 - Runner desatualizado (`< v11`):** Botão **Excluir clone** permanece oculto na UI e chamadas diretas retornam `409 runner_outdated`.
- **CB02 - Concorrência ou timeout (`409 clone_in_progress` / `clone_delete_in_progress` / `504 clone_delete_timeout`):** Travas impedem corrida entre clone e exclusão simultâneos e erros de I/O não mascaram estado.
- **CB03 - Usuário sem propriedade (`403 forbidden`):** Impede excluir clones de máquinas de outros usuários.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Confinamento contra symlink/traversal, bloqueio absoluto de jobs ativos, fluxo `git_pending` -> `confirm_name`, correlação v11 e ausência de falso alerta `CLONE_MISSING`.
- **Referências no Código:** `backend/app/api/v1/clones.py`, `backend/app/services/clones.py`, `runner/agentic_runner/deleter.py`, `frontend/src/components/projects/DeleteCloneModal.tsx`, `frontend/src/pages/RunnerPage.tsx`.
- **Specs e ADRs Associados:** `docs/adr/2866c246-D1-extensao-do-protocolo-websocket-para-v11.md`, `docs/adr/2866c246-D2-api-rest-de-exclusao-com-correlacao-sinc.md`, `docs/adr/2866c246-D4-motor-de-exclusao-segura-e-verificacoes.md`.
