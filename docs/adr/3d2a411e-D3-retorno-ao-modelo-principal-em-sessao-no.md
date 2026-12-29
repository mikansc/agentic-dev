# ADR: Ciclo de sessão pós-fallback em conversas e recuperação estruturada sem terceira tentativa

## Contexto
Em `backend/app/services/discover.py`, `finish_turn` atualiza `idea.agent_session_id = session_id` sempre que o Runner reporta `session_id`, e `resumed_session_id` só descarta a retomada (`--resume`) quando `DiscoverTurn.agent_snapshot` muda de `harness`, `model` ou `provider_profile_id` entre turnos. Como `agent_snapshot` reflete sempre o modelo principal configurado no agente, um turno atendido pelo fallback gravaria o `session_id` da CLI do fallback em `idea.agent_session_id` e o turno seguinte tentaria retomar essa sessão com o modelo principal — falhando ou reutilizando contexto incompatível (`RF-05`). Além disso, `finish_turn` pode reprovar uma resposta `status="success"` do Runner por `EMPTY_REPLY`, `INVALID_CLOSE_REPLY` ou erro de validação em `epic_technical.apply_decisions` (`RF-03`, `RF-10`).

## Decisão
1. **Reset determinístico de sessão após fallback (`RF-04`, `RF-05`):**
   - Em `finish_turn`, se `turn.fallback_info is not None`, definir `idea.agent_session_id = None` (nunca persistindo o `session_id` emitido pelo fallback e descartando a sessão anterior do principal, que não contém o turno respondido pelo fallback).
   - Em `resumed_session_id`, buscar `(DiscoverTurn.agent_snapshot, DiscoverTurn.fallback_info)` do turno mais recente da ideia e retornar `None` caso `fallback_info is not None`.
   - Com `resumed_session_id = None`, o próximo `DiscoverDispatch` envia `session_id = None` ao modelo principal e o Runner reconstrói o prompt completo com `idea_context`, `context` técnico e `transcript` visível atualizado (`build_discover_prompt(..., with_context=True)`).
2. **Normalização estruturada e falha pós-execução do fallback (`RF-03`, `RF-10`):**
   - Saídas vazias ou malformadas do modelo principal continuam ocorrendo após `code == 0` e `is_error == False` no Runner, portanto nunca disparam fallback.
   - Quando o fallback conclui no Runner com `status == "success"` e entrega envelope malformado, `_turn_agent_model` resolve o identificador do modelo do fallback (para orientar `structured_output.extract_or_fail` quando não há modelo global fixado) e executa uma única vez `normalize_discover_envelope`.
   - Se a saída do fallback for vazia ou continuar inválida após a normalização (ou falhar em `apply_decisions`), o turno transita para `DiscoverTurnStatus.FAILED` sem novo fallback: `turn.fallback_info` é atualizado para `status = "failed"` e `error = <motivo>`, e `turn.error` (bem como a mensagem `DiscoverMessageKind.ERROR` exibida no chat) recebe `compose_failure(primary_error, fallback_label, error)`, preservando os dois motivos na ordem principal → fallback e mantendo `retry_turn` / `retry_message` disponíveis.

## Consequências
- **Positivas:** transições `principal -> fallback -> principal` funcionam entre quaisquer harnesses (`claude` ↔ `agy`) e perfis de provedor sem erro de sessão; coerência total entre o erro exibido no chat, `turn.fallback_info` e o `run_status="failed"` gravado em `usage_records`.
- **Negativas / Riscos:** o primeiro turno de retorno ao modelo principal reenvia o `transcript` completo como entrada (custo de tokens de sessão nova, contrapartida explicitamente aceita no PRD).

## Alternativas
- **Manter `idea.agent_session_id` antigo do modelo principal e tentar `--resume` nele:** rejeitada porque a sessão antiga do principal não possui a pergunta nem a resposta processadas pelo fallback no turno intermediário.
- **Permanecer no modelo de fallback nos turnos seguintes:** rejeitada por contrariar `RF-05` e a preferência explícita do usuário pelo modelo principal.