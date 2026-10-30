# Contract: Runner protocol v5

Sobe de v4 para v5. Runners com `protocol_version < 5` são recusados no `RUNNER_REGISTER`, com a mensagem existente "Runner outdated: upgrade agentic-runner (protocol 5 required)" ([research R13](../research.md#r13--protocolo-v5)).

## Nuvem → runner: `JOB_DISPATCH`

```diff
+class DispatchHandoff(BaseModel):
+    column_key: ColumnKey
+    column_name: str
+    version: int
+    content: HandoffContent          # {summary, decisions, pending, risks}

 class JobDispatch(_Msg):
     type: Literal["JOB_DISPATCH"] = "JOB_DISPATCH"
     …
     previous_output: str | None = None
+    # The column produces a handoff: the last step gets the fixed instruction and its answer must end
+    # with a valid <handoff> block (feature 027).
+    produce_handoff: bool = False
+    # Latest handoff of the last other column that produced one; rendered only for step_index == 0.
+    handoff: DispatchHandoff | None = None
```

- `produce_handoff` = `column.handoff_produces`.
- `handoff` só é enviado quando `column.handoff_consumes`. Se a coluna consome e não há handoff, o job **não é enviado** (R6).

## Runner → nuvem: `AGENT_RUN_FINISHED`

```diff
 class AgentRunFinished(_Msg):
     …
     usage: RunUsage | None = None
+    # Only on the last step of a producing column, status "success": the extracted, validated block.
+    handoff: dict[str, Any] | None = None
```

`warnings` pode trazer `{"code": "handoff_truncated", "detail": "…"}` no passo 0.

## Comportamento do runner

| Situação | Comportamento |
|---|---|
| `step_index == 0` e `job.handoff` presente | `build_card_prompt` acrescenta `## Handoff da coluna <column_name>` com as quatro subseções, truncado em `MAX_CHAIN_CHARS` |
| Último passo e `produce_handoff` | `build_card_prompt` acrescenta a instrução fixa `## Handoff` (formato + exemplo) |
| Último passo, `produce_handoff`, agente terminou com sucesso | `extract_handoff(output)`: válido → `handoff` no `AGENT_RUN_FINISHED`; inválido → run `failed`, `error = "Invalid handoff: <motivo>"`, o job termina `failed` |
| Coluna sem flags | idêntico ao v5 |

`JOB_FINISHED`, `JOB_CANCEL` e as demais mensagens não mudam.

## Instrução fixa (texto de referência)

```text
## Handoff
The next Kanban column will receive a summary of this column's work. End your answer with exactly one
block in this format (valid JSON, all four keys required, lists may be empty):

<handoff>{"summary": "What was done, in a few sentences.", "decisions": ["…"], "pending": ["…"], "risks": ["…"]}</handoff>
```
