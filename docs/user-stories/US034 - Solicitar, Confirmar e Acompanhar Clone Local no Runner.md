# US034 - Solicitar, Confirmar e Acompanhar Clone Local no Runner

## 1. Identificação e Enquadramento
- **ID:** US034
- **Épico / Domínio:** Local Runner, Clones Locais e Execução Isolada
- **Prioridade:** P1
- **Superfícies:** Interface Web (`ProjectMachines` em `/projects/:projectId/settings`, `CloneConfirmationModal` global), API REST (`GET /api/v1/projects/{project_id}/clones`, `POST .../repositories/{repository_id}/clones/{runner_id}`, `POST .../repositories/{repository_id}/clones/{runner_id}/rescan`, `GET .../clone-requests/pending`, `POST .../clone-requests/{request_or_batch_id}/confirm`, `POST .../clone-requests/{request_or_batch_id}/refuse`), WebSocket (`/ws/runners`, `/ws/clients`)
- **Casos de Uso Relacionados:** [UC032](../use-cases/UC032%20-%20Gerenciar%20Clones%20Locais%20e%20Solicitar%20Confirmacao%20de%20Clone.md)

## 2. História de Usuário
> **Como** operador de Local Runner trabalhando com múltiplos projetos e máquinas,
> **Quero** clonar um repositório diretamente pelas Propriedades do projeto ou confirmar em modal quando um despacho encontrar máquina sem o clone (`waiting_clone`), além de verificar clones manuais sob demanda (`Verificar agora`) e receber alertas caso um clone suma do disco,
> **Para que** nunca ocorra escrita inesperada em disco sem meu consentimento e o trabalho em fila retome automaticamente após o clone.

## 3. Contexto e Motivação
- Clonar repositórios sem confirmação ao disparar um card surpreendia o usuário e poluia a máquina (`specs/033`, `docs/adr/3a00a718-*`).
- Além disso, substituir polling em disco por escaneamento sob demanda e detecção `CLONE_MISSING` economiza I/O mantendo estado fiel (`docs/adr/2866c246-D5`, `D6`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Clone direto em **Propriedades → Geral → Máquinas**
- **Dado** uma máquina própria online conectada em protocolo v14+ ainda sem o clone do repositório alvo,
- **Quando** o usuário clica em **Clonar** na linha da máquina do repositório em `ProjectMachines` (`POST .../repositories/{repository_id}/clones/{runner_id}`),
- **Então** o Runner executa `git`/`gh` locais sem credenciais vindas do servidor em pasta temporária oculta enviando `CLONE_PROGRESS` (máx. 1/s + mudanças de fase), renomeia atomicamente para `<raiz>/<repo>`, mede disco (`REPO_STATS`) e emite `CLONE_RESULT` + `RUNNER_REPOS`.

### CA02 - Confirmação global no despacho sem clone (`waiting_clone` e lote multi-repositório)
- **Dado** despacho de card/preparação sem o clone do repositório alvo, ou despacho de Discover/Técnico/geração em projeto multi-repositório sem todos os clones em uma máquina v16,
- **Quando** o item entra em `waiting_clone` e cria `CloneRequest` ou lote (`batch_id`) em `awaiting_confirmation` pré-selecionando a máquina com menos faltantes,
- **Então** todas as abas abertas do usuário exibem `CloneConfirmationModal` listando os repositórios faltantes e a contagem por máquina; ao confirmar, clona apenas os faltantes (encerrando os já presentes como `succeeded`) e devolve os itens à fila mantendo ordem FIFO (ou falha nomeando o repositório se recusar ou falhar).

### CA03 - Clone manual detectado por `Verificar agora` e aviso de `CLONE_MISSING`
- **Dado** usuário que clonou manualmente no terminal ou apagou/corrompeu a pasta em disco,
- **Quando** clica em **Verificar agora** (`POST .../clones/{runner_id}/rescan`) ou tenta rodar job com pasta ausente/inválida/outro origin,
- **Então** **Verificar agora** liquida eventual pedido pendente (`settle_found_clone`) e retoma itens; e na ausência em disco o Runner emite `CLONE_MISSING`, recolocando o item em `waiting_clone`/fila e exibindo o alerta de remoção externa na UI.

## 5. Regras e Restrições de Negócio
- **RN01:** Nenhuma credencial GitHub trafega do plano de controle em `CLONE_REQUEST`; o clone utiliza exclusivamente `git`/`gh` autenticados localmente.
- **RN02:** Há no máximo um `CloneRequest` ativo por `(repository_id, runner_id)` e `Cloner` não ocupa vaga de `max_parallel`. Actions multi-repositório de planejamento/geração falham com `runner_outdated` se houver apenas runners `< v16`, e rotas por repositório retornam `409 repository_unlinked` quando o vínculo estiver desvinculado.
- **RN03:** Operar máquinas exige `runner.owner_id == user.id` (`403 forbidden` para terceiros).

## 6. Cenários de Borda e Segurança
- **CB01 - Confirmação concorrente em múltiplas abas:** A primeira resposta vence (`409 conflict` na segunda) fechando o modal em todas as abas via `CLONE_REQUEST_STATE`.
- **CB02 - Falha transitória de rede vs erro definitivo:** O `Cloner` faz 1 tentativa automática após 2s em falhas transitórias e limpa a pasta temporária em erros definitivos (`auth_permission`, `repo_not_found`, `no_space`, `destination_conflict`).
- **CB03 - Máquina pré-selecionada desconecta antes da confirmação:** Pedido vira `cancelled` e itens voltam a ser avaliados.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Clone direto e por `waiting_clone`, modal sincronizado entre abas, `rescan` sob demanda, `CLONE_MISSING`, limpeza atômica de pasta temporária e isolamento por dono.
- **Referências no Código:** `backend/app/api/v1/clones.py`, `backend/app/services/clones.py`, `runner/agentic_runner/cloner.py`, `runner/agentic_runner/repo_stats.py`, `frontend/src/components/projects/ProjectMachines.tsx`, `frontend/src/components/projects/CloneConfirmationModal.tsx`.
- **Specs e ADRs Associados:** `docs/adr/3a00a718-D1-deteccao-de-clone-ausente-no-dispatch-e.md`, `docs/adr/3a00a718-D2-representacao-de-waiting-clone-para-card.md`, `docs/adr/3a00a718-D5-protocolo-backendrunner-v9.md`, `docs/adr/2866c246-D5-monitoramento-sob-demanda-substituindo-o.md`, `docs/adr/2866c246-D6-deteccao-de-pasta-removida-invalidada-ex.md`.
