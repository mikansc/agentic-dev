# UC032 - Gerenciar Clones Locais e Solicitar Confirmação de Clone

## 1. Visão Geral
- **ID:** UC032
- **Domínio:** Local Runner, Clones e Execução Isolada
- **Objetivo:** Gerenciar o ciclo de vida dos clones de repositórios nas máquinas do usuário — clonando diretamente pelas propriedades do projeto, solicitando confirmação em modal quando um despacho detecta clone ausente (`waiting_clone`), verificando clones sob demanda (`Verificar agora`) e detectando remoções ou invalidações externas (`CLONE_MISSING`).
- **Superfícies de Acesso:** Interface Web (`/projects/:projectId/settings` → `ProjectMachines`, modal global `CloneConfirmationModal`), API REST (`GET /api/v1/projects/{project_id}/clones`, `POST .../repositories/{repository_id}/clones/{runner_id}`, `POST .../repositories/{repository_id}/clones/{runner_id}/rescan`, `GET .../clone-requests/pending`, `POST .../clone-requests/{request_or_batch_id}/confirm`, `POST .../clone-requests/{request_or_batch_id}/refuse`), WebSocket (`/ws/runners`, `/ws/clients`).

## 2. Atores e Permissões
- **Ator Principal:** Usuário autenticado (solicitante do despacho ou dono das máquinas).
- **Atores Secundários:** Local Runner (`Cloner`, `SizeMeter`, `CLONE_REQUEST`, `CLONE_PROGRESS`, `CLONE_RESULT`, `REPO_STATS`, `CLONE_MISSING`), Browser Clients (`CLONE_STATE`, `CLONE_REQUEST_STATE`).
- **Pré-condições de Permissão:** Todas as operações sobre uma máquina (`runner_id`) verificam propriedade (`runner.owner_id == user.id`); operar máquina de outro usuário retorna `403 forbidden`.

## 3. Pré-condições
- Máquina conectada via `/ws/runners` com protocolo v14+ (v16 obrigatório para lotes multi-repositório de planejamento/geração).
- Para clonar (`POST .../repositories/{repository_id}/clones/{runner_id}`): máquina online, vínculo ativo e ainda sem o clone do repositório.
- O runner possui `git` e/ou `gh` configurados localmente (nenhuma credencial é enviada pelo servidor).

## 4. Pós-condições
- **Em caso de sucesso (clone direto ou confirmado):**
  - `CloneRequest` passa por `pending` → `cloning` (atualizações `CLONE_PROGRESS` limitadas a 1/s por pedido + mudanças de fase) → `succeeded`.
  - Runner clona em pasta temporária `<raiz>/.agentic-clone-<repo>-<pedido>` (sem ocupar vaga de `max_parallel`) e renomeia atomicamente para `<raiz>/<repo>`, enviando `RUNNER_REPOS`, `REPO_STATS` (tamanho do clone, tamanho das worktrees, `dirty`, `branch`) e `CLONE_RESULT`.
  - Todos os cards, jobs de épico e turnos de Discover do solicitante que estavam em `waiting_clone` retornam à fila/despacho mantendo sua ordem FIFO original.
- **Em caso de recusa ou falha no clone:**
  - Recusar (`refuse`) ou falha definitiva encerra o `CloneRequest` e falha, com `"Clone recusado pelo usuário"` ou a mensagem categorizada do erro, apenas os itens em `waiting_clone` do solicitante que dependiam dele: cards (e jobs de épico fora da geração multi-repositório) cujo repositório alvo é o do pedido e não tem outro pedido ativo; turnos de Discover e gerações de cards multi-repositório quando o pedido é do lote. Itens que esperam outro repositório ou outro lote continuam aguardando.
- **Em caso de remoção externa (`CLONE_MISSING` / `RUNNER_REPOS`):**
  - `RunnerRepoStat` grava `removed_externally_at`, `removal_reason` (`missing`, `invalid_git`, `origin_mismatch`), zera tamanhos e exibe aviso na UI até que o clone reapareça.

## 5. Fluxo Principal
1. **Fluxo A — Clone pelas Propriedades do Projeto:** Em `/projects/:id/settings`, `ProjectMachines` consulta `GET /api/v1/projects/{project_id}/clones` (retornando grupos `repositories` e fallback `machines`) e dispara um `rescan` inicial por máquina online (`POST .../clones/{runner_id}/rescan`, que cobre todos os repositórios do projeto); o rescan por repositório fica no botão **Verificar agora** de cada linha.
2. O usuário vê cada repositório do projeto e suas máquinas com caminho `<raiz>/<repo>`, status (`Pronto`, `Não clonado`, progresso, ou erro), tamanho em disco (+ worktrees) e eventuais alertas de checkout (`dirty`, `off_default_branch`) ou remoção externa.
3. Em uma máquina sem clone, o usuário clica em **Clonar**, disparando `POST /api/v1/projects/{project_id}/repositories/{repository_id}/clones/{runner_id}` (sem etapa extra de confirmação), que cria `CloneRequest` (`pending`, chaveado por `repository_id`) e envia `CLONE_REQUEST` ao runner sem credenciais.
4. O runner executa o clone em pasta temporária oculta com `git`/`gh` locais, envia `CLONE_PROGRESS` durante a transferência, renomeia ao concluir, mede disco em segundo plano (`REPO_STATS`), atualiza repositórios atendidos (`RUNNER_REPOS`) e envia `CLONE_RESULT`.
5. **Fluxo B — Detecção de clone ausente no despacho (`waiting_clone` e lote multi-repositório):** Ao despachar um card ou preparação de épico, exige-se apenas o clone do repositório alvo. Ao despachar Discover/Técnico ou geração de cards em projeto multi-repositório sem todos os clones em uma mesma máquina v16, o item entra em `waiting_clone` e o backend abre um lote (`batch_id`) com um `CloneRequest` (`awaiting_confirmation`) por repositório faltante, pré-selecionando a máquina v16 com menos faltantes.
6. Todas as abas abertas do usuário recebem `CLONE_REQUEST_STATE` (ou consultam `GET .../clone-requests/pending` ao carregar), abrindo `CloneConfirmationModal` listando os repositórios faltantes e a contagem de faltantes por máquina.
7. O usuário escolhe a máquina e clica em **Clonar** (`POST .../clone-requests/{batch_id}/confirm`) ou **Recusar** (`POST .../refuse`). Ao confirmar, pedidos de repositórios já presentes na máquina escolhida encerram como `succeeded`, os faltantes (inclusive da máquina escolhida, mesmo os que não faltavam na pré-selecionada, criados no mesmo lote) disparam `CLONE_REQUEST`, e falha definitiva ou recusa encerra o lote nomeando o repositório e preservando clones concluídos.

## 6. Fluxos Alternativos
- **FA01 - Clone feito manualmente no terminal (`Verificar agora`):**
  1. Como o runner não faz varredura periódica em segundo plano, o usuário clona manualmente em `<raiz>/<repo>` e clica em **Verificar agora** (`POST .../clones/{runner_id}/rescan` → `RUNNER_RESCAN`).
  2. O runner encontra o clone válido, envia `RUNNER_REPOS` e `REPO_STATS`, liquida eventual `CloneRequest` pendente (`settle_found_clone`), fecha o modal e retoma automaticamente itens em `waiting_clone`.
- **FA02 - Pasta já clonada ou falha de rede transitória:**
  1. Se `<raiz>/<repo>` já é clone válido do mesmo `origin`, `CLONE_RESULT` retorna `status = "success", cloned = false` sem reclonar.
  2. Em erro de rede transitório, o `Cloner` faz 1 nova tentativa automática após 2s; em erros definitivos (`auth_permission`, `repo_not_found`, `no_space`, `destination_conflict`), limpa apenas a pasta temporária e falha imediatamente com orientação.
- **FA03 - Clone sumiu ou foi corrompido antes de rodar um job:**
  1. Se no momento do job a pasta estiver ausente (`missing`), não for repo git (`invalid_git`) ou tiver outro `origin` (`origin_mismatch`), o job falha com `error_code = "clone_missing"` e envia `CLONE_MISSING`; o backend recoloca o item em `waiting_clone` (ou fila se outra máquina tiver o clone) e persiste o alerta na máquina.

## 7. Fluxos de Exceção e Erros
| Código / Status | Condição | Comportamento Esperado |
|---|---|---|
| `403 forbidden` | Tentativa de operar `runner_id` pertencente a outro usuário | Recusa sem revelar dados da máquina. |
| `409 already_cloned` | Acionar `POST .../clones/{runner_id}` em máquina que já tem o clone | Recusa para nunca reclonar por cima. |
| `409 runner_offline` | Máquina desconectada ao solicitar clone ou rescan | Recusa operação. |
| `409 repository_unlinked` | Solicitar clone ou rescan de vínculo desvinculado | Recusa informando que o vínculo está desvinculado. |
| `409 runner_outdated` | Planejamento ou geração multi-repositório apenas com runners `< v16` | Falha pedindo atualização do Local Runner. |
| `409 conflict` | Pedido de confirmação já atendido/cancelado em outra aba, ou máquina desconectada antes de confirmar | Primeira aba vence; se desconectou antes, status vira `cancelled` e itens voltam para `queued`/novo pedido. |

## 8. Regras de Negócio
- **RN01:** Nenhuma credencial ou token do GitHub trafega do servidor para o runner em `CLONE_REQUEST`; o clone usa exclusivamente `git` e `gh` locais do usuário.
- **RN02:** Há no máximo um `CloneRequest` ativo por par `(repository_id, runner_id)` (garantido por índice único parcial no banco).
- **RN03:** Não existe polling em disco: o runner só inspeciona a pasta raiz na conexão/reconexão, após clone/exclusão ou sob demanda via **Verificar agora**.

## 9. Contratos e Referências Técnicas
- **Endpoints / Tools / Comandos / Mensagens WS:** `GET /api/v1/projects/{project_id}/clones`, `POST .../clones/{runner_id}`, `POST .../clones/{runner_id}/rescan`, `GET .../clone-requests/pending`, `POST .../clone-requests/{request_id}/confirm`, `POST .../clone-requests/{request_id}/refuse`, WS `CLONE_REQUEST`, `CLONE_PROGRESS`, `CLONE_RESULT`, `CLONE_MISSING`, `REPO_STATS`, `CLONE_STATE`, `CLONE_REQUEST_STATE`, `RUNNER_RESCAN`, `RUNNER_REPOS`.
- **Modelos / Tabelas Principais:** `clone_requests`, `runner_repo_stats`, `runners`.
- **Arquivos de Referência no Código:** `backend/app/api/v1/clones.py`, `backend/app/services/clones.py`, `backend/app/models/clone.py`, `runner/agentic_runner/cloner.py`, `runner/agentic_runner/repo_stats.py`, `frontend/src/components/projects/ProjectMachines.tsx`, `frontend/src/components/projects/CloneConfirmationModal.tsx`.
- **Specs e ADRs Relacionados:** `docs/adr/3a00a718-D1-deteccao-de-clone-ausente-no-dispatch-e.md`, `docs/adr/3a00a718-D2-representacao-de-waiting-clone-para-card.md`, `docs/adr/3a00a718-D3-persistencia-clone-requests-e-runner-rep.md`, `docs/adr/3a00a718-D5-protocolo-backendrunner-v9.md`, `docs/adr/2866c246-D5-monitoramento-sob-demanda-substituindo-o.md`, `docs/adr/2866c246-D6-deteccao-de-pasta-removida-invalidada-ex.md`.
