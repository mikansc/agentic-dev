# Plano de Implementação: Referências no handoff entre colunas

**Branch**: `040-handoff-references` | **Spec**: [spec.md](./spec.md)

## Resumo

Um épico com decisões D1–D12, entregue em cards sequenciais. Este plano registra onde cada parte vive no código.

## Contexto técnico

- **Linguagens**: Python 3.12+ (backend, Runner, servidor MCP); TypeScript/React (frontend).
- **Armazenamento**: duas colunas anuláveis em `card_handoffs` (`refs`, `agent_refs_status`) e uma em `agent_runs`
  (`consumed_handoff_chars`), na migração `0059_handoff_refs.py`.
- **Protocolo**: Runner 19 (mínimo 19), campos novos opcionais.
- **Testes**: `uv run pytest` em `backend/`, `runner/` e `mcp-server/`; `npm run lint` e `npm test` em `frontend/`.

## Mapa por decisão

| Decisão | Onde |
| --- | --- |
| D1 coluna `refs` | `backend/app/models/handoff.py`, `backend/app/schemas/handoff.py` (`HandoffRefs`) |
| D2 referências do sistema | `runner/agentic_runner/executor.py` (levantamento), `JOB_FINISHED.handoff_system_refs` |
| D3 fusão | `merge_refs` em `backend/app/services/handoffs.py`, chamada por `_finish_card_job` |
| D4 referências do agente | `runner/agentic_runner/handoff.py`, `runner/agentic_runner/executor.py`, `contracts/handoff-cases.json` |
| D5 entrega a todos | `runner/agentic_runner/executor.py` (`build_card_prompt`), `backend/app/services/orchestrator.py` (`_dispatch_card_job`) |
| D6 protocolo 19 | `backend/app/schemas/ws_messages.py`, `runner/agentic_runner/client.py` |
| D7 herança nas edições | `CardHandoffCreate`, `create_human` |
| D8 interface | `frontend/src/components/runs/HandoffReferences.tsx`, `CardHandoff.tsx`, `AgentRunList.tsx` |
| D9/D10 métricas | `backend/app/services/handoff_metrics.py`, `GET /usage/handoff-metrics` |
| D12 textos e documentação | `frontend/src/components/boards/handoff.ts`, descrições MCP, `docs/` e esta pasta |

## Verificações

- Gates de documentação: `mcp-server/tests/contract/test_docs_contracts*.py`.
- Texto da ajuda travado por `frontend/src/components/settings/PhaseFormModal.test.tsx`.

## Estrutura da especificação

```text
specs/040-handoff-references/
├── spec.md
├── plan.md
├── data-model.md
├── adr-0025-handoff-references.md
└── contracts/
    ├── ui.md
    ├── runner-protocol.md
    └── rest-api.md
```
