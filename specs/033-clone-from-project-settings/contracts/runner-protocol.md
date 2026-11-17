# Contract: Runner protocol v9

Épico 3a00a718 (Entrega 2: clone automático e gestão de projetos na pasta raiz), decisões D5, D6, D7, D13 e D15.
Parte do [contrato v8](../../029-epics-replace-deliveries/contracts/runner-protocol.md); só as mudanças estão aqui.

`RUNNER_PROTOCOL_VERSION = 9`. Tudo trafega na WSS aberta pelo runner.

## Corte da v8 (RF-35, CA-17)

Um `RUNNER_REGISTER` com `protocol_version < 9` recebe, antes de qualquer alteração no banco:

```json
{"type": "ERROR", "detail": "Runner desatualizado: o servidor exige o protocolo 9. Atualize o agentic-runner e execute `agentic-runner setup` para configurá-lo com um token de usuário"}
```

e a sessão é fechada com o código `4426`. Não há negociação de capacidades nem compatibilidade com a v8.

## CLONE_REQUEST (nuvem → runner)

```json
{
  "type": "CLONE_REQUEST",
  "request_id": "uuid",
  "project_id": "uuid",
  "repo_url": "https://github.com/acme/demo",
  "attempt": 1
}
```

- Nenhuma credencial trafega (RNF-01): `repo_url` é a URL do projeto sem `user:senha@`. O runner clona com o git e o gh
  da própria máquina, sem prompt interativo (`GIT_TERMINAL_PROMPT=0`).
- Enviado só quando o pedido é novo: dois cliques em "Clonar" para o mesmo projeto e máquina geram um só pedido (RF-21).
- O clone roda fora do limite de jobs simultâneos da máquina (RNF-05).

### Execução no runner

1. Destino `<raiz>/<repo>`, com `<repo>` tirado de `repo_url` como o `git clone` o nomeia.
2. Lock por pasta de destino (RF-22): um segundo pedido para a mesma pasta espera o primeiro e passa pela pré-checagem.
   Um `request_id` já em andamento é ignorado.
3. Pré-checagem (RF-13, RNF-08):
   - pasta é clone com o mesmo `origin` (comparado como `owner/repo`): `CLONE_RESULT` `success` com `cloned: false`, sem clonar;
   - pasta é clone com outro `origin`, ou existe e não está vazia: `CLONE_RESULT` `failed`, `category:
     "destination_conflict"`, mensagem com o caminho, o `origin` encontrado e a orientação de renomear ou mover a pasta.
     A pasta não é tocada;
   - pasta vazia ou ausente: segue.
4. `git clone --filter=blob:none --progress <repo_url> <raiz>/.agentic-clone-<repo>-<request_id>` (D7). Ao concluir, a
   pasta temporária é renomeada para `<raiz>/<repo>`; numa falha ou cancelamento, a pasta temporária é removida.
5. Ao concluir, `RUNNER_REPOS` sai na hora, sem esperar a varredura de 60 s (RF-15), seguido do `CLONE_RESULT`.
6. A medição de tamanho é pedida em segundo plano e chega por `REPO_STATS`.

A varredura da raiz ignora pastas ocultas, incluindo as temporárias `.agentic-clone-*`.

## CLONE_PROGRESS (runner → nuvem)

```json
{"type": "CLONE_PROGRESS", "request_id": "uuid", "project_id": "uuid", "phase": "Receiving objects", "percent": 42}
```

`phase` é o texto da fase como o git o escreve (`Counting objects`, `Compressing objects`, `Receiving objects`,
`Resolving deltas`, `Updating files`…); `percent` vai de 0 a 100. O runner envia no máximo uma mensagem por segundo
(RF-14, RNF-06). O backend grava e repassa ao navegador no máximo uma por segundo por pedido, além de toda mudança de fase.

## CLONE_RESULT (runner → nuvem)

```json
{
  "type": "CLONE_RESULT",
  "request_id": "uuid",
  "project_id": "uuid",
  "status": "success | failed",
  "cloned": true,
  "path": "/home/dev/code/demo",
  "category": "auth_permission | repo_not_found | network | no_space | destination_conflict | other | null",
  "message": "texto para o usuário | null"
}
```

`cloned: false` com `success` indica que a pasta já era o clone (RNF-08). Em `failed`, a categoria vem de
`classify_failure` no runner (RF-18), e a mensagem traz o rótulo da categoria, a orientação ao usuário e a saída
relevante do git; causas não reconhecidas são `other`. Só `network` ganha uma nova tentativa automática, depois de
2 s (RF-19), e o `CLONE_RESULT` sai uma vez, com o resultado da última tentativa. Em falha, o runner apaga só a pasta
temporária que o clone em curso criou, nunca o destino (RF-17, RNF-03). O backend ainda grava `clone_failed` quando a
categoria não vem, para compatibilidade.

## REPO_STATS (runner → nuvem)

```json
{"type": "REPO_STATS", "project_id": "uuid", "size_bytes": 123456789, "measured_at": "2026-11-17T12:00:00Z", "dirty": false, "branch": "main"}
```

- Medido em segundo plano, fora do loop de mensagens (RF-31). Medições do mesmo projeto são coalescidas: pedidos que
  chegam durante uma medição geram uma única medição a seguir (RF-32).
- Uma medição que falha não envia nada: o backend mantém o último valor (RF-33).
- O backend guarda em `runner_repo_stats` por (máquina, projeto).
- `dirty` e `branch` descrevem o checkout do clone (RF-29) e são opcionais (D15): `dirty` é `true` quando
  `git status --porcelain` lista algo; `branch` é `null` com HEAD desanexado. Sem `dirty`, o checkout é desconhecido
  (runner antigo ou git não leu o clone) e as propriedades não mostram aviso.
- O runner pede uma medição ao fim de cada job de card, job de épico e turno de discover, depois de enviar
  `JOB_FINISHED`, `EPIC_FINISHED` ou `DISCOVER_FINISHED`, fora das vagas de job (D13, RNF-04).

## Evento de navegador: CLONE_STATE

Enviado a todas as sessões do dono da máquina (D9, D11), com o mesmo corpo de uma linha de
`GET /projects/{id}/clones`:

```json
{"type": "CLONE_STATE", "project_id": "uuid", "runner_id": "uuid", "machine": {"…": "MachineCloneRead"}}
```

## Observabilidade (RNF-07)

Pedido, progresso gravado e resultado ficam no log do backend e do runner com `request_id`, projeto e máquina.
