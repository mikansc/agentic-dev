# ADR: Remoção do ciclo ready_for_merge / polling de PR e preservação de compatibilidade histórica

## Contexto
O ciclo atual acopla a conclusão de épicos a um loop em background (`run_pr_poller` a cada 30 s) que despacha `finalize_pr` e `check_pr` para runners locais consultarem o GitHub. Com `RF-08`, esse fluxo e o status `ready_for_merge` deixam de existir. Contudo, épicos já arquivados possuem `report_snapshot` imutável em JSON (`schema_version = 2`) que pode conter `status: "ready_for_merge"`, e `feature_pr_state` ainda existe em épicos históricos e na preparação do PR draft.

## Decisão
1. Remover `EpicStatus.READY_FOR_MERGE` e todo o código de finalização/polling de PR no backend (`epic_execution.py`, `orchestrator.py`, `main.py`, `cards.py`, `epic_technical.py`, `ws_messages.py`), frontend (`types/api.ts`, `EpicStatusBadge.tsx`, `ApprovalBar.tsx`, `EpicHeader.tsx`) e MCP (`tools/read.py`).
2. Remover os handlers `_epic_finalize_pr`/`_epic_check_pr` e helpers órfãos em `runner/agentic_runner/`, mantendo `PROTOCOL_VERSION` (o cloud apenas deixa de enviar essas ações) e realizando bump `patch` SemVer no pacote `runner/`.
3. Substituir o entry `2: EpicReport.model_validate` em `SNAPSHOT_SCHEMAS` por um adaptador que normaliza `epic.status == 'ready_for_merge'` para `'executing'` antes da validação Pydantic.
4. Manter `Epic.feature_pr_state` somente como leitura histórica/passiva, preenchido como `OPEN` na criação do PR draft em `PREPARE`, sem poller de atualização.

## Consequências
- Eliminação completa da task periódica `pr_poller` e da dependência de runner online para concluir épicos.
- Relatórios arquivados anteriormente continuam abrindo sem erro de validação.
- `EpicHeader.tsx` exibe o link do PR de feature sem depender de `ready_for_merge`.

## Alternativas
- **Dropar a coluna `feature_pr_state` do banco:** rejeitada por perda de histórico e quebra desnecessária de contrato de leitura.
- **Incrementar `PROTOCOL_VERSION` no runner:** rejeitada porque remover envio de ações do cloud para o runner não quebra runners antigos.