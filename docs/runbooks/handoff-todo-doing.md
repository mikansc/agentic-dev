# Runbook: ativar o handoff To Do → Doing e medir no quadro medido

Épico 3d19367b (referências no handoff entre colunas), decisões D9, D10 e D11; RF-29, RNF-09, US-08 e US-09.
O procedimento liga a **To Do** (produz handoff) e a **Doing** (consome handoff) no quadro medido, levanta a
linha de base e faz a remedição. É só procedimento operacional: não há mudança de código nem migração de dados,
e o padrão de quadros novos continua com o handoff desligado. Automatizar a ativação está fora do escopo.

## Quem

O responsável pelo projeto no Agentic Dev (quem pode editar as colunas do quadro medido). Ele executa a
ativação, levanta as medições e decide sobre o rollback.

## Quando

Só ative quando **todas** as condições valem:

1. O backend com o protocolo 19 está no ar (D6: runners anteriores são recusados) e todos os Runners do projeto
   estão atualizados. Um Runner antigo não grava as referências nem informa o tamanho do handoff consumido, e
   contamina a remedição.
2. A **linha de base** já foi levantada (seção abaixo) e anotada.
3. Não há card executando (`RUNNING`) nem na To Do nem na Doing. Confira no quadro; a edição de handoff de um card
   em execução também é recusada (`CardRunningError`).
4. A To Do do quadro medido **não é a coluna inicial** e tem agentes no pipeline. A API recusa as duas situações
   (`column_handoff_initial` e `column_handoff_requires_agents`,
   `backend/app/services/boards.py`, função `_handoff_error`). Se a To Do for a coluna inicial, a ativação está
   bloqueada: escolha outra coluna produtora ou ajuste o quadro antes.

## Como ativar

Ordem obrigatória: **primeiro** a To Do produz, **depois** trate os cards parados, **por último** a Doing consome.
Ligar a Doing antes faz todo card que chega nela sem handoff falhar.

### 1. Ligar `handoff_produces` na To Do

Por uma das vias (todas equivalentes e só mudam as flags enviadas; as omitidas mantêm o valor):

- **Tela de configuração de colunas** do quadro: marque "produz handoff" na To Do e salve.
- **REST**: `PUT /api/v1/boards/{board_id}/columns/todo/handoff` com corpo `{"handoff_produces": true}`
  (`backend/app/api/v1/boards.py`, rota `set_handoff`).
- **MCP**: `set_column_handoff(project_id, column="todo", produces=true, board_id=...)`
  (`mcp-server/agentic_mcp/tools/config.py`).

### 2. Tratar os cards parados na Doing

Cards que já estão na Doing (ou que chegarão a ela) sem nenhum handoff gravado falham ao despachar quando a Doing
passa a consumir: o card vai para `FAILED` com `last_error` "Handoff indisponível: nenhuma coluna produziu
handoff para este card." (`handoff_service.HANDOFF_UNAVAILABLE`, aplicado em `orchestrator.py` no despacho de
coluna consumidora). Antes de ligar a Doing, liste os cards da Doing e, para cada um sem handoff
(`GET /api/v1/cards/{card_id}/handoffs` sem versão na To Do), escolha **uma** saída:

- **Handoff criado à mão, sem referências.** Grave uma versão humana na To Do:
  `POST /api/v1/cards/{card_id}/handoffs` com `{"column_key": "todo", "content": {"summary": "...",
  "decisions": [], "pending": [], "risks": []}}`, ou a tool MCP `update_card_handoff`. `summary` é obrigatório e
  não vazio; as listas podem ser vazias. Resumo curto do que já foi feito basta. Só funciona com a To Do já
  produzindo (passo 1) e com o card fora de execução.
- **Voltar o card para a To Do**, para que a execução da To Do produza o handoff e o card avance de novo. Isso também
  conta como retrabalho nas métricas (D10, execução em coluna anterior à execução anterior do card), o que é
  esperado durante a ativação.

### 3. Ligar `handoff_consumes` na Doing

Igual ao passo 1, na coluna `doing`: corpo `{"handoff_consumes": true}`, ou
`set_column_handoff(..., column="doing", consumes=true)`, ou a tela de colunas. Confira o resultado com
`GET /api/v1/boards/{board_id}/columns`: To Do com `handoff_produces=true`, Doing com `handoff_consumes=true`.

### Consequência para os cards

- Um card que chega à Doing sem handoff da To Do falha com **"Handoff indisponível"**. Corrija como no passo 2
  (handoff à mão ou voltar à To Do) e use **"Tentar novamente"** no card. O retry conta como retrabalho nas
  métricas (D10), o que é esperado durante a ativação.
- O card que falha assim não ocupa vaga na fila de execução.

### Rollback

Ordem inversa: desligue `handoff_consumes` na Doing (`{"handoff_consumes": false}`) e depois, se for o caso,
`handoff_produces` na To Do. As versões de handoff já gravadas são preservadas; só o comportamento de despacho
volta ao anterior. Não há dado a reverter.

## Linha de base

Mede o quadro **antes** da ativação, de **02/12/2026 a 23/12/2026** (22 dias, contagem inclusiva), com a consulta do endpoint de
métricas (D9):

```
GET /api/v1/usage/handoff-metrics?from=2026-12-02&to=2026-12-23&tz=America/Sao_Paulo&board_id={board_id}
```

Qualquer usuário autenticado pode consultar. Os dias são locais e inclusivos. Use **o mesmo `tz` e o mesmo
`board_id` na remedição**: mudar o fuso invalida a comparação. Da resposta (`columns[]`), anote para a Doing
(e para a To Do, quando houver): `executions`, `failures`, `failures_per_100`, `rework`, `rework_per_card` e
`consumed_chars` (`samples`, `median`, `p90`, `max`). Campos de referências (`accepted_pct`, `files_read_pct`)
vêm `null` na linha de base, pois são anteriores à gravação das referências. Guarde os números no card de
acompanhamento do épico (fora do repositório), com a URL exata usada.

## Remedição

Janela de **3 semanas (21 dias)**, contada a partir do primeiro dia local em que a ativação estava completa e
**só com Runners atualizados** (protocolo 19), depois da instrumentação da issue 505 (que grava
`consumed_handoff_chars`; a partir do protocolo 23 o tamanho do contexto entregue fica em `agent_run_contexts.chars`). Execuções de antes da instrumentação ou de Runner antigo não entram:

```
GET /api/v1/usage/handoff-metrics?from={inicio}&to={inicio+20 dias}&tz=America/Sao_Paulo&board_id={board_id}
```

Só `from` e `to` mudam em relação à linha de base. Anote os mesmos campos e, além deles, `accepted_pct`,
`files_read_pct`, `discards_by_reason`, `retries`, `unrecoverable` e `versions_by_agent`. Falhas esperadas de
"Handoff indisponível" da fase de ativação contam como retrabalho; registre quantas foram para interpretar o
resultado.

### Definições (D10), as mesmas nas duas medições

A fonte da verdade é `backend/app/services/handoff_metrics.py`; o resumo do contrato está em
`specs/040-handoff-references/contracts/rest-api.md`.

- **Execução de coluna**: job com escopo de coluna e card, sem corrida `isolated` (Play), cancelada ou ainda
  `pending`/`running`; pertence ao período da sua primeira corrida.
- **Falha**: execução com ao menos uma corrida `failed` cujo `outcome` não é `error` (inclui `NULL`), ou cujo
  `error` começa com `Invalid handoff:`. Veredito de erro e cancelamento não contam.
- **Retrabalho**: execuções de "Tentar novamente" (`retry_of_run_id`) somadas às execuções em coluna de posição
  menor que a da execução anterior do mesmo card e quadro; cada execução conta uma vez.

### Gatilhos de revisão

Compare a remedição com a linha de base, na Doing. Reavalie a decisão D11 (e considere o rollback) se:

- **Falhas**: `failures_per_100` subir **2 pontos percentuais** ou mais.
- **Retrabalho**: `rework / executions × 100` subir **2 pontos percentuais** ou mais.
- **Tamanho** (limite provisório, sem ADR de origem confirmado): `consumed_chars.p90` da Doing de **50.000** ou
  mais, ou `consumed_chars.max` de **100.000** ou mais (`MAX_CHAIN_CHARS` no runner, `executor.py`), ponto em que
  o handoff começa a ser truncado com o aviso `chain_input_truncated`.

Se nenhum gatilho disparar, a ativação permanece e o resultado é registrado no card de acompanhamento.
Com poucas amostras (`samples` baixo ou `executions` baixo), registre a ressalva em vez de concluir.
