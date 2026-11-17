# Contract: REST do clone pelas propriedades

Épico 3a00a718, decisões D9, D11 e D12. Só as máquinas do usuário autenticado aparecem ou são aceitas (RNF-02).

## GET /api/v1/projects/{project_id}/clones

```json
{
  "machines": [
    {
      "runner_id": "uuid",
      "runner_name": "laptop",
      "online": true,
      "path": "/home/dev/code/demo",
      "cloned": false,
      "clone": {
        "id": "uuid", "status": "pending | cloning | succeeded | failed",
        "phase": "Receiving objects", "percent": 42,
        "category": null, "message": null, "attempt": 1,
        "created_at": "…", "finished_at": null
      },
      "size_bytes": 123456789,
      "measured_at": "2026-11-17T12:00:00Z",
      "dirty": false,
      "branch": "main",
      "off_default_branch": false,
      "can_clone": false
    }
  ]
}
```

- `path`: `<raiz>/<repo>` com a raiz informada pela máquina no registro; `null` se ela nunca informou.
- `cloned`: a máquina reportou o clone (`RUNNER_REGISTER`/`RUNNER_REPOS`).
- `clone`: o último pedido da máquina para o projeto, ou `null`.
- `dirty` / `branch`: o checkout do clone na última medição (`REPO_STATS`); `branch` é `null` com HEAD desanexado ou
  checkout desconhecido, e `dirty` é `null` quando o runner não o informou.
- `off_default_branch`: o checkout conhecido está fora do branch padrão do projeto (ou desanexado). Aviso
  informativo (RF-29): os jobs rodam em worktrees próprias e nada é bloqueado.
- `can_clone`: online, sem o clone e sem pedido ativo.

## POST /api/v1/projects/{project_id}/clones/{runner_id}

Já confirma o clone (sem modal, D9) e devolve `202` com a linha da máquina. Um segundo clique enquanto o pedido está
ativo devolve o mesmo pedido, sem novo `CLONE_REQUEST` (RF-21).

| Situação | Resposta |
| --- | --- |
| máquina inexistente | `404 not_found` |
| máquina de outro usuário | `403 forbidden` |
| máquina offline | `409 runner_offline` |
| projeto já clonado na máquina | `409 already_cloned` (RF-11: sem reclonar) |

Todas as sessões do dono recebem `CLONE_STATE` (ver `runner-protocol.md`) a cada mudança: pedido, progresso gravado
(no máximo um por segundo), resultado e tamanho medido.
