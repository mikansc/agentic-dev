# Contrato runner ↔ nuvem: protocolo 19

Épico 3d19367b (Referências no handoff entre colunas), decisão D6. Fonte do código:
`backend/app/schemas/ws_messages.py` (nuvem) e `runner/agentic_runner/client.py` (Runner).

## Versões

| Constante | Valor | Onde |
| --- | --- | --- |
| `RUNNER_PROTOCOL_VERSION` | 19 | `backend/app/schemas/ws_messages.py` |
| `MIN_RUNNER_PROTOCOL_VERSION` | 19 (era 14) | `backend/app/schemas/ws_messages.py` |
| `PROTOCOL_VERSION` | 19 | `runner/agentic_runner/client.py` |

## Recusa de Runners anteriores

Ao receber `RUNNER_REGISTER` com `protocol_version` menor que 19 (ou ausente), `backend/app/api/websocket.py`
responde `ERROR` com "Runner desatualizado: o servidor exige o protocolo 19. Atualize o agentic-runner…" e fecha o
socket com o código `4426`. A lógica não muda: só o mínimo sobe. Um Runner 19 conecta normalmente.

## Mensagens (todos os campos novos são opcionais)

| Mensagem | Campo | Tipo | Notas |
| --- | --- | --- | --- |
| `AGENT_RUN_FINISHED` | `handoff.refs` | objeto dentro de `handoff` | Referências do agente já conferidas pelo Runner (forma de `HandoffRefs`). `handoff` segue sendo um dict. |
| `AGENT_RUN_FINISHED` | `handoff_chars` | inteiro >= 0 ou nulo | Tamanho, em caracteres, do corpo do handoff extraído. |
| `JOB_FINISHED` | `handoff_system_refs` | objeto ou nulo | Referências de sistema (PR, issue, arquivos, commits, checks) coletadas pelo Runner. |
| `AGENT_RUN_FINISHED.warnings[]` | `reason` | texto ou nulo | Motivo do aviso. Omitido na serialização quando ausente, preservando os avisos já gravados. |

Os campos são dict/opcionais de propósito: um valor malformado não derruba a mensagem. Quem consome revalida com
`parse_refs`. Preencher e consumir os campos é trabalho dos cards seguintes do épico.

## Ordem de implantação

1. Publicar e atualizar o Runner 19 em todas as máquinas.
2. Só então implantar o backend com o mínimo 19.

Backend primeiro recusa todas as máquinas até a atualização. Rollback: voltar `MIN_RUNNER_PROTOCOL_VERSION` para 14.
