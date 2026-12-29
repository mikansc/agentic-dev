# ADR: Protocolo v23 com contexto por passo

## Contexto
A cadeia de uma coluna roda num único job do Runner. O repasse entre passos é a resposta bruta (`chain_previous`), e só o último passo produz handoff, recuperado por LLM no backend no `JOB_FINISHED`. O PRD exige que qualquer passo possa produzir e consumir handoff estruturado (RF-09), gravação a cada agente concluído (RF-08), falha de produtor intermediário (RF-07) e registro do texto exato entregue (RF-17).

## Decisão
Manter um job por cadeia, com uma ida e volta por passo. O Runner envia `AGENT_RUN_FINISHED` (idempotente) e o backend recupera, grava, compõe e responde `STEP_CONTEXT` para o próximo passo, ou `JOB_CANCEL` com `HANDOFF_INVALID`. O passo 0 recebe o contexto no dispatch. O protocolo sobe para 23, e jobs de card exigem 23, ficando na fila com aviso em Runners antigos. Saem `chain_previous`, `previous_output`, `produce_handoff`, `chained_input` e `handoff_chars`.

## Consequências
- O backend é o único compositor e o único gravador. O Runner só injeta texto e extrai blocos.
- Entra latência entre passos e o Runner passa a esperar resposta com timeout e reenvio na reconexão.
- Runners desatualizados param de executar cards até atualizar (RF-22).

## Alternativas
- **Um job por passo:** isolamento maior, mas custo de worktree e sessão por passo.
- **Composição e recuperação no Runner:** lógica duplicada e texto exato fora do backend.
- **Contexto pré-montado:** inviável, porque o passo seguinte depende do anterior.