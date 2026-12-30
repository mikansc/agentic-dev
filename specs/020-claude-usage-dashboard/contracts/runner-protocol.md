# Contract: Consumo no protocolo do runner

**Feature**: 020-claude-usage-dashboard | Protocolo continua na **versão 4** (mudança aditiva, research R3).

## Mensagens alteradas (Runner → Cloud)

`AGENT_RUN_FINISHED` e `DISCOVER_FINISHED` ganham o campo opcional `usage`.

```json
{
  "type": "AGENT_RUN_FINISHED",
  "job_id": "…",
  "step_index": 1,
  "status": "success",
  "output": "…",
  "usage": {
    "state": "complete",
    "input_tokens": 1200,
    "output_tokens": 3400,
    "cache_read_tokens": 85000,
    "cache_write_tokens": 9100,
    "cost_usd": 0.4213,
    "duration_ms": 61234,
    "num_turns": 7,
    "models": [
      {"model": "claude-opus-5-5", "input_tokens": 1100, "output_tokens": 3300,
       "cache_read_tokens": 85000, "cache_write_tokens": 9100, "cost_usd": 0.4101},
      {"model": "claude-haiku-5-5", "input_tokens": 100, "output_tokens": 100,
       "cache_read_tokens": 0, "cache_write_tokens": 0, "cost_usd": 0.0112}
    ]
  }
}
```

Regras:

| Situação | `usage` enviado |
|---|---|
| Evento `result` recebido | `state: "complete"`, valores do `result` (`usage`, `total_cost_usd`, `modelUsage`, `duration_ms`, `num_turns`) |
| Sem `result`, com `usage` em eventos `assistant` (cancelada, processo morto, timeout) | `state: "partial"`, tokens somados **por `message.id`** (último valor de cada), `models` por `message.model`, `cost_usd: null`, `duration_ms`/`num_turns: null` |
| Saída não-JSON (comando customizado) ou nenhum `usage` | campo **omitido** (backend registra `state = none`) |
| Discover com `session_reset` (duas tentativas) | soma das tentativas; `complete` só se todas forem `complete`, senão `partial` com custo nulo |

Normalização feita pelo runner (`modelUsage` usa camelCase): `inputTokens → input_tokens`, `outputTokens → output_tokens`, `cacheReadInputTokens → cache_read_tokens`, `cacheCreationInputTokens → cache_write_tokens`, `costUSD → cost_usd`.

## `RunStep.origin` (origem do passo)

Cada item de `usage.steps` pode trazer `origin`, aditivo e sem subir `RUNNER_PROTOCOL_VERSION` (continua 18): quem fez o passo (`runner/agentic_runner/tools/agent_output.py`, `_step_origin`; schema em `backend/app/schemas/ws_messages.py`, `RunStep`).

| `parent_tool_use_id` do evento `assistant` | `origin` |
|---|---|
| presente e `null` | `"main"` (agente principal) |
| texto não vazio (id da chamada `Task` que lançou o subagente) | `"subagent"` |
| ausente, vazio, de outro tipo ou erro ao ler | `null` (origem desconhecida) |

O parser do Claude sempre envia a chave (`null` quando desconhecida); o `agy` não a envia. O backend aceita qualquer valor: o que não for `"main"` nem `"subagent"` vira `null`, sem rejeitar `AGENT_RUN_FINISHED`.

| Runner | Backend | Resultado |
|---|---|---|
| antigo (sem `origin`) | novo | Aceito; a chamada fica com `origin_reported = false` |
| novo | antigo | `origin` ignorado (`extra="ignore"`) |
| novo | novo | `origin` gravado por passo; `origin_reported = true` só se todos os passos têm origem e os passos não foram cortados no limite |

Passos cortados: quando o Runner corta os passos em `MAX_STEPS` (500) e liga `usage.truncated`, a origem dos passos descartados é desconhecida. O backend trata como não identificada (`origin_reported = false`, contadores `NULL`) a chamada com `truncated = true` e 500 passos (`MAX_RUN_STEPS`); com menos de 500 passos, `truncated` vem só do corte de tools ou alvos e a origem continua valendo.

Persistência (`backend/alembic/versions/0059_usage_step_origin.py`): `usage_record_steps.origin` e, em `usage_records`, `origin_reported`, `main_steps`, `subagent_steps` e os contadores de tokens `main_*` e `subagent_*`, calculados uma vez, na inserção (`backend/app/services/usage.py`, `record_usage`). Sem preenchimento retroativo; chamadas da Plataforma e do `agy` ficam com `origin_reported = false`. A origem é exposta em `usage-api.md` (seção "Origem dos passos").

## `RunUsage.prompt_parts` (tamanho das partes do prompt de card)

O `usage` de cada tentativa de uma execução de **card** pode trazer `prompt_parts`, aditivo e sem subir `RUNNER_PROTOCOL_VERSION` (continua 18): o tamanho, em caracteres, das seis partes do prompt que a plataforma monta (`runner/agentic_runner/executor.py`, `build_card_prompt_parts`; schema em `backend/app/schemas/ws_messages.py`, `RunPromptParts`). Só tamanhos: nenhum conteúdo do prompt trafega nem é guardado.

```json
{"scheme": 1, "agent": 120, "card": 340, "epic": 0, "instructions": 1850, "handoff": 0, "chained": 0}
```

Delimitação `scheme: 1` (ADR D8). Cada trecho do prompt pertence a uma parte, com o cabeçalho da seção contando na própria parte; o tamanho é o `len` do texto em caracteres, somado por parte, **sem** os separadores `\n\n` entre os trechos. Uma parte que não se aplica vale `0`.

| Parte | O que conta |
|---|---|
| `agent` | O prompt do agente (ou `You are <nome>.` quando não tem) |
| `card` | `## Task: <título>`, a linha `Card: <CHAVE>` (com ` · Issue: #<N>` quando há issue vinculada; ausente sem `card_key` no `JOB_DISPATCH`, protocolo 25), a descrição e a linha `Work on git branch ... (Kanban column: ...)` |
| `epic` | A seção `## Épico: ...` (zero em card sem épico) |
| `instructions` | `## Workspace rules` (agente de escrita), `Allowed skills: ...`, `## Handoff` (última etapa de coluna que produz handoff) e `## Agent verdict`; na tentativa de fallback de um agente de escrita, soma a seção `## Continuing after a failed attempt` |
| `handoff` | A seção `## Handoff da coluna ...` consumida (só no primeiro agente), já truncada se passou do limite |
| `chained` | `## Output of the previous agent` e a saída encadeada |

Regras:

- O campo vai no `usage` de cada tentativa: na primária (`usage` do passo, ou `primary_attempt.usage` quando o fallback rodou) e na de fallback (`usage` do passo). Só vem quando a tentativa tem `usage`; a nova tentativa de handoff (`--resume`) não entra.
- Só em `JOB_DISPATCH`. Discover, refinamento técnico e geração de cards não enviam o campo.
- Melhor esforço (ADR D10): uma falha no cálculo no Runner é registrada no log do Runner e o campo fica ausente, sem interromper a execução.
- O backend só aceita o campo inteiro: `scheme` inteiro de 1 a 32767 e as seis partes inteiras de 0 a 2^31−1. Qualquer outra coisa (chave ausente, tipo errado, fora da faixa) vira `null`, sem rejeitar `AGENT_RUN_FINISHED`.
- Uma mudança de delimitação sobe o `scheme`; o consumidor compara o `scheme` antes de somar execuções.

| Runner | Backend | Resultado |
|---|---|---|
| antigo (sem `prompt_parts`) | novo | Aceito; a chamada fica sem linha em `usage_record_prompt_parts` |
| novo | antigo | `prompt_parts` ignorado (`extra="ignore"`) |
| novo | novo | Uma linha por chamada de card, com `scheme` e as seis partes |

Persistência: `usage_record_prompt_parts` (1:1 com `usage_records`, `backend/alembic/versions/0060_usage_prompt_parts.py`), gravada por `record_usage` (`backend/app/services/usage.py`) só em chamadas de card. Execuções antigas e de Runners antigos ficam sem linha, sem estimativa. Nenhuma API ou tela lê a tabela ainda (a análise de remedição, em linha de comando, é a consumidora prevista).

## Compatibilidade

| Runner | Backend | Resultado |
|---|---|---|
| antigo (sem `usage`) | novo | Run registrada com `state = none` ("sem dados de uso"); execução inalterada |
| novo | antigo | `usage` ignorado (`extra="ignore"`) |
| novo | novo | Consumo completo |

## Testes (pytest)

- Runner: parser com `result` (complete), só `assistant` com `message.id` repetido (partial, sem dupla contagem), saída raw (sem usage), `modelUsage` com dois modelos; `_run_step` cancelado emite `usage` parcial.
- Backend: `AgentRunFinished`/`DiscoverFinished` aceitam e validam `usage`; ausente → `state = none`; valores inválidos → registro saneado sem falhar a run.
