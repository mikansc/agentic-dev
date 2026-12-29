# Plano da amostra humana de revisões (pré-virada × pós-virada)

Documento de apoio ao épico **Manifesto de contexto por agente** (`RNF-07`, `RNF-08`, `US-07`, `D15`). Define o protocolo de avaliação humana qualitativa para comparar a qualidade de julgamento da coluna **Review** antes e depois da virada única de manifestos (migração `0068`), sem substituir nem alterar a execução dos agentes.

> **Escopo:** este documento prepara a avaliação; a execução da amostra humana é realizada manualmente após a coleta da janela pós-virada.

## 1. Objetivo

Verificar se a redução e o recorte do contexto entregue ao agente de **Review** (série pós-virada em `agent_run_contexts.chars`, em contraste com `agent_runs.consumed_handoff_chars` da série pré-virada) preservam ou melhoram a qualidade dos pareceres, observando:

- **Achados reais** corretamente identificados pelo revisor;
- **Falsos positivos** (apontamentos improcedentes ou fora do escopo);
- **Omissões** (problemas relevantes presentes no PR/diff que o revisor deixou passar).

## 2. Tamanho e seleção da amostra

- **Referência:** **5 cards de Review por período** (5 pré-virada e 5 pós-virada; total de 10 cards).
- **Chave de comparação:** mesmo quadro (`board_id`), coluna `review` e `step_index`, agrupando agentes originais e cópias (conforme `backend/app/services/handoff_metrics.py`).
- **Critérios de inclusão:**
  - Execução finalizada da coluna `review` (sem `isolated`/Play e sem `cancelled`);
  - Cards com PR/diff disponível para conferência independente;
  - Distribuição representativa de tamanho do PR (ex.: 1 pequeno, 3 médios, 1 grande por período, quando possível).
- **Critérios de exclusão:**
  - Execuções interrompidas por falha de infraestrutura ou `HANDOFF_INVALID`;
  - Cards sem alteração de código comparável (ex.: apenas texto administrativo).

## 3. Critérios de avaliação

Cada apontamento do agente de **Review** e cada problema encontrado pelo avaliador humano no diff recebe uma das três classificações:

| Classificação | Definição | Como contar |
| --- | --- | --- |
| **Achado real** | Problema concreto no código, teste, contrato ou requisito (bug, regressão, violação de regra do repositório, risco de segurança ou lacuna de teste relevante). | 1 por item distinto confirmado no diff. |
| **Falso positivo** | Apontamento incorreto, baseado em premissa falsa, já resolvido no próprio diff ou sem impacto prático real. | 1 por item distinto refutado na verificação humana. |
| **Omissão** | Problema real encontrado pelo avaliador humano que **não** foi citado pelo agente de Review. | 1 por item distinto relevante ausente do parecer do agente. |

Para cada item, registrar também:

- **Severidade:** `alta` (bug/segurança/quebra de contrato), `média` (manutenibilidade/lacuna de teste relevante) ou `baixa` (estilo/detalhe menor).
- **Contexto ausente/cortado?** (`sim`/`não`): conferir no painel (`frontend/src/components/usage/HandoffMetricsPanel.tsx`) ou em `agent_run_contexts` se o run teve aviso de entrada ausente (`context_section_missing`) ou corte (`context_truncated` / `handoff_extra_truncated`).

## 4. Fontes de dados de apoio

- **Painel de uso:** aba de Consumo do projeto → seção **Métricas por coluna e passo** (`frontend/src/components/usage/HandoffMetricsPanel.tsx`), consumindo `GET /api/v1/usage/handoff-metrics`.
- **Relatórios CLI:**
  - `backend/app/analysis/remeasure.py` (seções de releitura e `partes_do_prompt` separadas por `scheme 1` e `scheme 2`);
  - `backend/app/scripts/first_turn_report.py` (primeiro turno e `partes_do_prompt` por período e `scheme`).

## 5. Registro da amostra (template pós-virada)

### Período pré-virada (`consumed_handoff_chars`)

| # | Card | PR | Agente (versão) | Chars consumidos | Avisos / cortes | Achados reais | Falsos positivos | Omissões | Observações |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 2 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 3 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 4 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 5 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |

### Período pós-virada (`agent_run_contexts.chars`)

| # | Card | PR | Agente (versão) | Chars entregues | Avisos / cortes | Achados reais | Falsos positivos | Omissões | Observações |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 2 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 3 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 4 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |
| 5 | _KEY-000_ | _#000_ | _nome vN_ | _0_ | _—_ | _0_ | _0_ | _0_ | |

## 6. Critério de leitura e encaminhamento

- **Sem regressão de julgamento:** taxa de omissões de severidade `alta` igual ou menor no pós-virada, sem aumento relevante de falsos positivos.
- **Sinal de ajuste de manifesto:** omissões repetidas associadas a `context_section_missing` ou `context_truncated` devem ser registradas como insumo para revisão posterior do manifesto do agente (fora do escopo desta entrega).

## Referências no Código

- `backend/app/services/handoff_metrics.py`
- `backend/app/schemas/usage.py`
- `backend/app/analysis/remeasure.py`
- `backend/app/scripts/first_turn_report.py`
- `frontend/src/components/usage/HandoffMetricsPanel.tsx`
- `backend/app/models/agent.py`
