# Contract: Runner protocol — `JOB_DISPATCH`

A mudança é compatível com runners antigos (research R15, padrão do ADR-0005 para `phase_name`).

```diff
 class JobDispatch(_Msg):
     type: Literal["JOB_DISPATCH"] = "JOB_DISPATCH"
     task_id: uuid.UUID
     job_id: uuid.UUID
     delivery_id: uuid.UUID | None = None
-    column: KanbanColumn
+    column: str                      # chave da coluna no quadro do card
+    # Nomes para exibição; opcionais para o runner, que usa a chave quando faltarem.
+    column_name: str | None = None
+    board_name: str | None = None
     branch_name: str
     …
     actions: list[str] = Field(default_factory=list)   # "ensure_pull_request" só para a chave "review" (R8)
```

**Runner** (`runner/agentic_runner/executor.py`): onde hoje se usa `job['column']` no prompt (`Kanban column: …`) e no resumo, passa a usar `job.get('column_name') or job['column']`. O nome do quadro entra no prompt quando estiver presente.

**Mensagens do runner para a nuvem**: não mudam. `JOB_FINISHED` e `AGENT_RUN_*` continuam identificados por `task_id`/`job_id`, e a nuvem resolve o quadro pelo card.
