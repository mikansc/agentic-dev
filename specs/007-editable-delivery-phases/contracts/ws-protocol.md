# WebSocket Contract: Fases de Entrega Editáveis

## Canal de clientes (`/ws/projects/{id}`)

### Novo: `PHASES_UPDATED`

```json
{ "type": "PHASES_UPDATED", "project_id": "…", "version": 4 }
```

- **Quando**: emitido depois do commit de cada `PUT /phases` bem-sucedido (FR-015, SC-007).
- **Ação do cliente**: invalidar `['phases', projectId]`, `['pipeline', projectId]` e `['agents', projectId]` (as usages mudam de nome ou desaparecem).
- **Editor da aba com rascunho sujo e `version` diferente**: mantém o rascunho e mostra o aviso "A configuração de fases mudou. Recarregue para continuar". Um salvamento nesse estado receberia `409 phases_changed`.

### Alterados

- **`DELIVERY_UPDATED`**: `phase` vira `string` (key). O cliente passa a invalidar também `['phases', projectId]`, porque `editable` e `active_deliveries` mudam quando uma entrega é criada ou arquivada.
- **`DELIVERY_DELETED`**: idem, invalida `['phases', projectId]`.
- **`STAGE_LOG`**: `phase` vira `string` (key).

O desarquivamento não emite mais nada, porque a rota sempre responde 409.

## Canal do runner (`/ws/runners`)

### `STAGE_DISPATCH` (cloud → runner)

```json
{
  "type": "STAGE_DISPATCH",
  "job_id": "…", "delivery_id": "…",
  "phase": "p_9f3a1c20",
  "phase_name": "Revisão de Segurança",
  "title": "…", "objective": "…",
  "context": { "Discovery": "…", "Estudos Técnicos": "…" },
  "steps": [ /* StepSpec */ ]
}
```

- **`phase`**: o key. O valor é igual ao de hoje para as fases padrão.
- **`phase_name`** (novo, opcional no runner): usado no cabeçalho do prompt.
- **`context`**: indexado pelo **nome** das fases aprovadas, na ordem da configuração.
- **Compatibilidade**:
  - Um runner antigo ignora `phase_name` e continua funcionando.
  - O runner continua tratando `phase == "task_breakdown"` de forma especial, e esse key é imutável.

### `LOG_STREAM` e `STAGE_FINISHED` (runner → cloud)

Nenhuma mudança no fio. `phase` ecoa o key recebido e é validado como `str` (até 40 caracteres).
