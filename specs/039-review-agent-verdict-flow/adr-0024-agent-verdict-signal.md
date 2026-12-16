# ADR-0024: Sinal de Veredito do Agente (`<agent_status>`) e Resultado por Execução

- **Status**: Aceito
- **Data**: 2026-12-16
- **Feature**: `039-review-agent-verdict-flow`

> Implementado em 2026-12-16: `runner/agentic_runner/verdict.py` (protocolo v14, runner `0.7.0`),
> migração `0039_agent_run_outcome`, derivação em `orchestrator._derive_run_outcome`, exposição em
> `AgentRunRead`/MCP e provisionamento dos três agentes globais na coluna `review` do quadro `AD`.
> `docs/adr/` guarda apenas exportações de decisões de épico (`<hash>-D<n>-<slug>.md`); esta ADR
> numerada permanece em `specs/`, sem entrada espelhada.

## Contexto

O avanço de um card só depende do código de saída do processo e do parser do harness. O texto da resposta nunca é lido, exceto o bloco `<handoff>`. Por isso um revisor que reprova o PR não consegue impedir o `auto_advance`, e a coluna Review não pode, de fato, barrar um PR. Também não há registro, por execução de agente, de se terminou com sucesso ou erro por decisão do agente.

## Decisão

1. **Bloco estruturado no output final**: `<agent_status>{"status":"success"|"error","reason":"..."}</agent_status>`, no mesmo estilo do `<handoff>`. Vale para qualquer agente em qualquer coluna. Ausência do bloco equivale a `success`. Vale o último bloco válido. Bloco inválido é ignorado com o warning `agent_status_invalid`.
2. **Interpretação no `runner`**: `verdict.py` (stdlib) lê `parser.output`, comum aos harnesses `claude` e `agy`. `error` levanta `AgentFailed(reason)` antes do finalizador de handoff, reutilizando o caminho de falha existente: cadeia interrompida, passos restantes `skipped`, card `FAILED` com `last_error = reason`, sem `auto_advance`, `retry_card` disponível. O veredito `error` tem precedência sobre o handoff.
3. **Instrução em todos os prompts**: `VERDICT_INSTRUCTION` curta anexada em `build_card_prompt`, informando o formato e que omitir significa sucesso.
4. **Protocolo WebSocket v14**: `AGENT_RUN_FINISHED` ganha `outcome` e `outcome_reason` opcionais. `MIN_RUNNER_PROTOCOL_VERSION` sobe de 9 para 14: runners mais antigos são recusados com close `4426` e a orientação de atualização existente, pois ignorariam o veredito `error` e deixariam um PR reprovado avançar para o Staging (que faz merge). O `runner` recebe bump minor de SemVer.
5. **Esquema `0039_agent_run_outcome`**: `agent_runs.outcome` (`success`/`error`, nulo) e `agent_runs.outcome_reason` (texto, nulo). O `backend` deriva `outcome` do `status` quando o `runner` não o envia; execuções antigas permanecem nulas.
6. **Exposição**: `AgentRunRead` (`GET /cards/{id}/runs`, `/chain`) e as tools MCP `list_card_runs` e `get_card_chain`. Sem mudança no frontend.
7. **Fluxo de revisão por configuração**: três agentes globais (Mapeador, Corretor, Juiz) na coluna `review` do quadro `AD`, após o `PR writer`. O Juiz reprova com `error`. O loop até aprovar é manual (reexecução da coluna), com o PR como fonte da verdade.

## Alternativas descartadas

- **Tool MCP para sinalizar**: o MCP não é garantido nos agentes e só vale para `claude`.
- **Código de saída**: o agente não controla o processo da CLI.
- **Palavra-chave no texto**: ambígua e propensa a falso positivo.
- **Desligar apenas o `auto_advance` da review**: não distingue aprovado de reprovado e não serve a outras colunas.
- **Loop automático na cadeia**: fora do escopo desta feature; o sinal o torna possível depois.

## Consequências

- Qualquer coluna pode passar a condicionar o fluxo ao veredito do agente, sem nova infraestrutura.
- `_run_steps` também serve à geração de cards de épico; um `error` ali interrompe aquele job.
- Todos os runners precisam ser atualizados junto com o `backend`; runners ≤ 13 deixam de conectar (mecanismo de recusa já existente). Alternativas descartadas: manter o mínimo em 9 documentando o risco, ou apenas avisar no card (o bloco continuaria não sendo aplicado).
- O `reason` do veredito é truncado em 500 caracteres e passa por redação de segredos.
- Prompts de todos os agentes crescem em poucas linhas.
- Documentação (README, UC028/029/030/037, US030/031/032/039) é atualizada na mesma entrega.
