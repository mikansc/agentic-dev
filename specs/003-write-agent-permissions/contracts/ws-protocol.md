# WebSocket Contract: aviso `permission_denied` (protocolo v2, sem nova versão)

Só acrescenta um código de aviso e esclarece o conteúdo de `output` em falhas. As mensagens e a versão de protocolo da 002 ([002 ws-protocol](../../002-agent-catalog/contracts/ws-protocol.md)) continuam iguais.

## Runner → Cloud: `AGENT_RUN_FINISHED`

Exemplo de passo com escrita que teve ações negadas:

```json
{
  "type": "AGENT_RUN_FINISHED", "job_id": "…", "step_index": 0,
  "status": "failed",
  "output": "Não consegui enviar a branch: o push foi negado. …",
  "skills_called": ["speckit-specify"],
  "warnings": [
    {"code": "permission_denied", "detail": "Denied 1 action(s): Bash git push origin main"}
  ],
  "chained_input": null,
  "error": "Agent 'Definição técnica' was denied 1 action(s); see the permission_denied warning",
  "finished_at": "2026-10-24T23:00:00Z"
}
```

### Códigos de `warnings[].code`

| Código | Origem | Novo? |
|--------|--------|-------|
| `write_attempt` | WorkspaceGuard desfez alterações de agente sem escrita | não |
| `chain_input_truncated` | entrada encadeada passou de `MAX_CHAIN_CHARS` | não |
| `permission_denied` | `result.permission_denials` não vazio | **sim** |

O formato de `detail` de `permission_denied` é `Denied <N> action(s): <tool> <alvo>; <tool> <alvo>…`, com no máximo 20 itens e o sufixo `; … (+<resto> more)`. Veja [research.md](../research.md) R5.

### `output` em falhas

Quando `status = "failed"` e o agente chegou a rodar, `output` e `skills_called` trazem o que o agente produziu. Antes vinham vazios. O backend já grava esses campos em qualquer status.

## Compatibilidade

- Runner antigo com backend novo: o código novo nunca aparece, e nada muda.
- Runner novo com backend antigo: `RunWarning.code` já aceita qualquer string, então o aviso é gravado. O frontend antigo mostra o código cru (`permission_denied`) no lugar do texto.
