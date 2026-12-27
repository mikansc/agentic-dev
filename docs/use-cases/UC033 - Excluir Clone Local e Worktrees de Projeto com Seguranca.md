# UC033 - Excluir Clone Local e Worktrees de Projeto com Segurança

## 1. Visão Geral
- **ID:** UC033
- **Domínio:** Local Runner, Clones e Execução Isolada
- **Objetivo:** Permitir ao usuário remover remotamente pela interface web o clone local (`<raiz>/<repo>`) e todas as worktrees associadas (`<data_dir>/worktrees/<repository_id>`) em uma máquina específica do Runner, aplicando barreiras estritas contra perda acidental de trabalho não enviado, jobs ativos em qualquer projeto ou escape de caminho.
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings` → `ProjectMachines` e `/runner` → `DeleteCloneModal`), API REST (`DELETE /api/v1/projects/{project_id}/repositories/{repository_id}/clones/{runner_id}` e rota legada `DELETE /api/v1/projects/{project_id}/clones/{runner_id}`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (dono da máquina alvo).
- **Atores Secundários:** Local Runner (`CloneDeleter` em protocolo v11+), Browser Clients (`CLONE_STATE`).
- **Pré-condições de Permissão:** Exige que `runner.owner_id == user.id` (`403 forbidden` para máquina de outro usuário) e escopo `write` em PAT.

## 3. Pré-condições
- Máquina conectada com protocolo **v11 ou superior** (`can_delete = true`).
- Projeto atualmente clonado naquela máquina e sem outro clone ou exclusão manual em andamento para o mesmo `(project_id, runner_id)`.
- Nenhum job ativo (card, ação de épico, turno de Discover ou clone em andamento) rodando na máquina para o repositório alvo nem para qualquer outro vínculo/projeto que compartilhe o mesmo `repo_slug` / `<raiz>/<repo>`.

## 4. Pós-condições
- **Em caso de sucesso:**
  - Pastas `<raiz>/<repo>` e `<data_dir>/worktrees/<repository_id>` removidas do disco do runner (sem apagar nada no GitHub ou na nuvem).
  - Medição de disco pendente cancelada e histórico de estatísticas limpo em todos os vínculos que compartilham o mesmo `repo_slug`, sem gerar falso alerta de remoção externa (`removed_externally_at`).
  - Runner atualiza sua lista de projetos servidos (`RUNNER_REPOS`) e responde `CLONE_DELETE_RESULT` (`status = "deleted"`).
  - Backend transmite `CLONE_STATE` e `RUNNER_STATUS` aos navegadores do usuário e retorna o estado atualizado da máquina (`cloned = false`).
- **Em caso de falha / bloqueio:**
  - Nenhuma pasta removida; se bloqueado por pendências git (`clone_git_pending`), retorna detalhes exatos (`dirty`, `unpushed_branches`, `stash_count`) permitindo tentativa forçada mediante digitação do nome do repositório.

## 5. Fluxo Principal
1. Em **Propriedades → Geral → Máquinas** (`/projects/:id/settings`) ou na página **Runner** (`/runner`), o usuário clica em **Excluir clone** na linha desejada.
2. `DeleteCloneModal` exibe o caminho `<raiz>/<repo>`, explica que nada é apagado na nuvem e ao confirmar envia `DELETE /api/v1/projects/{project_id}/clones/{runner_id}` com `force = false`.
3. O backend valida propriedade do runner, estado online, protocolo `>= 11`, existência do clone, ausência de clone/exclusão simultânea em curso e ausência de jobs ativos conhecidos do projeto na máquina.
4. O backend envia `CLONE_DELETE` com `request_id` correlacionado e aguarda resposta síncrona (`CLONE_DELETE_RESULT`) até o timeout configurado (`CLONE_DELETE_TIMEOUT_SECONDS`).
5. No runner, `CloneDeleter` canonicaliza `project_id` para UUID minúsculo, valida confinamento estrito dos caminhos dentro de `<root_dir>` e `<data_dir>/worktrees` (recusando symlinks que escapem), reverifica jobs ativos no `Executor` e no `Cloner` **pelo projeto e pelo caminho `<raiz>/<repo>`** e inspeciona pendências git no clone e nas worktrees (`cards`, `epics`, `discover`).
6. Estando tudo limpo, `CloneDeleter` cancela medições pendentes do projeto, remove as duas pastas em thread assíncrona (preservando heartbeats), envia `RUNNER_REPOS` e retorna `CLONE_DELETE_RESULT` (`deleted`).
7. O backend só aceita o `CLONE_DELETE_RESULT` cuja reserva coincide em `request_id`, `runner_id` e `project_id`; resultado divergente é descartado e a reserva permanece válida, de modo que a espera encerra em `504 clone_delete_timeout` apenas se nenhum resultado correlato correto chegar antes do timeout (caso contrário, o resultado correto resolve a operação normalmente). Com o resultado correlacionado, atualiza o estado sem disparar alerta de remoção externa, transmite `CLONE_STATE` e `RUNNER_STATUS` e retorna `200 OK` (`MachineCloneRead`); o modal fecha e atualiza a tela.

## 6. Fluxos Alternativos
- **FA01 - Exclusão bloqueada por pendências Git → Modo Forçar:**
  1. Se `CloneDeleter` encontrar alterações não commitadas, branches com commits não enviados ou stashes no clone ou nas worktrees, responde `blocked_git_pending` (`HTTP 409 clone_git_pending` com `git_issues`).
  2. `DeleteCloneModal` alterna para `TypedConfirmDialog`, lista todas as pendências encontradas e habilita **Forçar exclusão** apenas após o usuário digitar exatamente o nome da pasta do repositório (`confirm_name`).
  3. Ao confirmar, envia `DELETE` com `force = true` e `confirm_name`, pulando a verificação git e descartando o conteúdo local permanentemente.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | `runner_id` pertence a outro usuário | Recusa operação. |
| `409 repository_unlinked` | Excluir clone por rota de vínculo já desvinculado | Recusa operação informando vínculo desvinculado. |
| `409 runner_outdated` | Runner conectado com protocolo `< 11` | UI orienta atualizar o runner; botão **Excluir clone** fica oculto. |
| `409 runner_offline` | Máquina desconectada | Recusa exclusão remota. |
| `409 clone_not_found` | Projeto não está clonado na máquina | Informa ausência de clone. |
| `409 clone_in_progress` / `clone_delete_in_progress` | Clone ou outra exclusão do mesmo projeto em andamento na máquina | Evita condição de corrida mantendo trava. |
| `409 clone_active_jobs` | Existem jobs do projeto — ou de outro projeto usando o mesmo `<raiz>/<repo>` — em andamento na máquina | Bloqueia **mesmo com `force = true`**, listando os jobs ativos e oferecendo **Tentar novamente** (sem Forçar). |
| `409 clone_git_pending` | Alterações locais, branches não enviados ou stashes sem `force = true` | Solicita confirmação digitada para forçar. |
| `422 confirm_name_mismatch` | `force = true` sem `confirm_name` igual ao nome do repositório | Rejeita confirmação forçada. |
| `502 clone_delete_failed` / `504 clone_delete_timeout` | Erro de I/O/confinamento no runner ou timeout aguardando `CLONE_DELETE_RESULT` | Informa erro e preserva consistência sem mascarar estado. |

## 8. Regras de Negócio
- **RN01:** Jobs ativos do projeto **sempre** bloqueiam a exclusão, mesmo com `force = true`. Como `<raiz>/<repo>` não é único por projeto, jobs, turnos de Discover e clones em andamento de qualquer projeto que use o mesmo caminho também bloqueiam.
- **RN02:** `CloneDeleter` confina estritamente a remoção a um filho direto de `<root_dir>` (clone válido do projeto) e `<data_dir>/worktrees/<project_id>`, rejeitando qualquer path traversal ou symlink externo antes de tocar no disco.
- **RN03:** O uso de `force = true` exige obrigatoriamente `confirm_name` idêntico ao nome da pasta do repositório no backend e na interface.
- **RN04:** Um `CLONE_DELETE_RESULT` só resolve a exclusão quando `request_id`, `runner_id` e `project_id` coincidem com a reserva criada no envio do `CLONE_DELETE`. A vinculação é feita pela reserva, não pelo conjunto de projetos servidos no momento (o runner envia `RUNNER_REPOS` antes do resultado, removendo o projeto); resultado divergente é descartado e a reserva permanece válida, de modo que a operação termina em `504 clone_delete_timeout` apenas se nenhum resultado correlato correto chegar antes do timeout (caso contrário, o resultado correto resolve a operação normalmente).
- **RN05:** O `CLONE_DELETE` carrega `project_id` e `repo_url` construídos juntos pelo backend autenticado. O `repo_url` é a origem confiável do caminho do clone (o `origin` da pasta é conferido); o `project_id` nomeia as worktrees e os jobs do projeto. O runner não aceita um `repo_url` que contradiga o `origin` do clone; a checagem por caminho cobre mensagens em que o `project_id` não seja o dono do `<raiz>/<repo>`.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `DELETE /api/v1/projects/{project_id}/clones/{runner_id}`, WS `CLONE_DELETE`, `CLONE_DELETE_RESULT`, `RUNNER_REPOS`, `CLONE_STATE`, `RUNNER_STATUS`.
- **Modelos / Tabelas Principais:** `runners`, `runner_repo_stats`, `clone_requests`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/clones.py`, `backend/app/services/clones.py`, `backend/app/services/connection_manager.py`, `runner/agentic_runner/deleter.py`, `frontend/src/components/projects/DeleteCloneModal.tsx`, `frontend/src/components/projects/ProjectMachines.tsx`, `frontend/src/pages/RunnerPage.tsx`.
- **Specs e ADRs Relacionados:** `docs/adr/2866c246-D1-extensao-do-protocolo-websocket-para-v11.md`, `docs/adr/2866c246-D2-api-rest-de-exclusao-com-correlacao-sinc.md`, `docs/adr/2866c246-D4-motor-de-exclusao-segura-e-verificacoes.md`.
