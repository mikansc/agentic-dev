# ADR-0011: Reiniciar a cadeia de um card a partir de um agente

**Status**: Aceito | **Data**: 2026-10-27 | **Feature**: 016-agent-run-retry-stop

## Contexto

Um card só podia ser cancelado ou reexecutado por inteiro: `retry_card` despacha todos os passos da cadeia da coluna. A feature 016 pede reiniciar e parar um agente específico, retomando a cadeia a partir dele com o artefato do agente anterior e a configuração atual dos agentes, também com runner offline (fila).

A constituição exige ADR para mudanças de esquema e de protocolo do runner.

## Decisão

1. **Esquema**: `task_cards.resume_step_index INTEGER NULL` (migração `0009_card_resume_step`). Guarda o ponto de retomada só enquanto um reinício espera na fila; `NULL` mantém o comportamento atual.
2. **Protocolo**: `JOB_DISPATCH` aceita `steps` que começam em `step_index > 0` e ganha `previous_output: str | null`, a entrada inicial da cadeia no runner. `RUNNER_PROTOCOL_VERSION` sobe para **3**; runners v2 são recusados no registro (close 4426), porque ignorariam `previous_output` e rodariam o agente encadeado sem a entrada.
3. **Execução**: reiniciar cria um job novo (novo `job_id`) só com os passos `N..fim`, sem alterar runs anteriores. Parar um agente cancela o job do card (mesmo caminho de `cancel_card`).
4. **Regras** num serviço só (`services/card_chain.py`), expostas em `GET /cards/{id}/chain` e aplicadas nas rotas `POST /cards/{id}/steps/{i}/restart|stop`, usadas pela interface e pelo MCP.

## Consequências

- Runners instalados precisam ser atualizados para conectar (mensagem clara de "Runner outdated"). Backend e runner estão no mesmo repositório e são lançados juntos.
- O histórico passa a ter jobs parciais (começando no passo `N`); a interface rotula "retomada a partir do passo N".
- Nenhum novo evento WebSocket para o navegador; o frontend refaz a visão da cadeia a partir dos eventos já existentes.
- Princípio I intacto: o cloud continua só respondendo pela conexão aberta pelo runner. Princípio II intacto: o reinício segue a cadeia e o `auto_advance` da coluna.

## Alternativas rejeitadas

- Mensagem `STEP_DISPATCH` para um passo isolado: duplicaria checkout, ações e encerramento no runner e não continuaria a cadeia.
- Negociar capacidade por runner em vez de subir o protocolo: mais ramos para um estado transitório.
- Criar `AgentRun` `pending` já na fila em vez da coluna nova: muda o significado de `pending` e conflita com `recover_after_restart`.
