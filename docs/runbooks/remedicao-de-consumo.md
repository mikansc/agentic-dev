# Runbook: remedição de consumo de tokens

Análise somente leitura do épico f8e061c6 (card 5cd122a7, decisão D9). Ela reproduz as medidas do estudo da #501
e acrescenta as que a instrumentação nova torna possíveis, para comparar o consumo antes e depois de cada plano
(1 a 4 da #501). Não há endpoint, tela, ferramenta do MCP nem permissão nova: quem opera a instância roda o módulo
com acesso ao banco.

## Como executar

```bash
cd backend
uv run --no-dev python -m app.analysis.remeasure \
  --project <uuid> --from AAAA-MM-DD --to AAAA-MM-DD --tz <zona IANA> \
  [--recorded-before <ISO 8601 com fuso>] [--format markdown|json]
```

- `--from` e `--to` são dias locais inclusivos na zona `--tz` (`services/local_days.py`, DST incluído). Um dia fora do
  intervalo suportado, uma zona desconhecida ou `--from` depois de `--to` terminam com código 2.
- `--recorded-before` descarta as execuções registradas (`created_at`) a partir do corte. É o que reproduz uma
  leitura anterior sobre dados que foram completados depois. O corte aparece no relatório; sem ele, o relatório
  diz “sem corte”. O corte exige fuso (`2026-12-23T23:18:14Z`).
- Saída padrão: Markdown. `--format json` imprime o mesmo relatório como JSON (chaves ordenadas, UTF-8).
- Códigos de saída: `0` relatório completo; `2` entrada inválida (projeto inexistente, UUID, datas, zona, corte),
  com mensagem em português no stderr; `1` falha do banco ou erro inesperado. Em qualquer falha, a saída padrão
  fica vazia: nunca há relatório parcial.
- Em produção a imagem já tem o ambiente no `PATH`: `python -m app.analysis.remeasure ...`. Use `uv run --no-dev`
  para o `uv` não tentar sincronizar o grupo de desenvolvimento.
- A URL do banco é a de sempre (`AGENTIC_DATABASE_URL`). A conexão abre uma transação
  `SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY` (Postgres) ou `PRAGMA query_only = ON` seguido de
  `BEGIN` (SQLite): uma escrita é recusada pelo próprio banco, e todas as consultas leem o mesmo instante, mesmo
  numa instância em uso (no SQLite, outro commit espera o fim da leitura). O módulo só usa consultas (Core), sem
  sessão do ORM e sem `flush`.

## Garantias do relatório

- **Só agregados.** Contagens, somas, medianas e percentis; nunca prompt, resposta, trecho de arquivo, caminho ou
  texto de handoff. Os caminhos lidos entram só em memória, para contar releituras. As chaves de agrupamento são
  nomes de agente e de coluna.
- **Determinístico.** Sem a hora da execução. Linhas ordenadas por chaves fixas, percentuais com 1 casa, dólar com
  2 casas e somas feitas em ordem fixa. Duas execuções sobre os mesmos dados geram o mesmo texto.
- **Medidas novas só com instrumentação nova.** Cada medida nova diz quantas execuções cobre. Sem nenhuma, o
  relatório escreve “sem chamadas medidas” e cobertura 0, e não estima nada.

## Universo e unidades

- **Execução** = linha de `usage_records` com `source = card`, qualquer `state`, `occurred_at` dentro de
  `[início, fim)` do período local, no projeto, e `created_at` anterior ao corte. A tentativa 2 de um fallback
  (`attempt_index = 2`) é uma execução à parte.
- **Tokens de entrada** de uma execução ou passo = `input + cache_read + cache_write`.
- **Custo** = soma de `cost_usd` (`NULL` conta 0; o relatório diz quantas execuções não têm custo).
- **Passo** = linha de `usage_record_steps`. Um passo com os quatro contadores em 0 é **não informado pelo
  provedor** (`f8e061c6-D6`) e é ignorado em toda medida por passo (`backend/app/analysis/remeasure.py`, propriedade `reported` do passo); ele nunca altera totais por execução.
- Percentis por posto mais próximo: `p50` = mediana, `p90`; ambos devolvem um valor observado.

## Provedor

Pelo harness e pelo modelo do `agent_snapshot` da execução (a tentativa 2 usa `fallback_harness`,
`fallback_model` e `fallback_provider_profile_id`), na ordem:

1. `source = backend` → **Plataforma**.
2. Harness `agy` → **Gemini (AGY)**; harness `litellm` → **Plataforma**.
3. Harness `claude` (também o padrão de snapshot sem harness): perfil de provedor do snapshot `anthropic` →
   **Claude**, `openrouter` → **OpenRouter**; outro perfil ou nenhum, pelo modelo: **Claude** se é da Anthropic
   (começa com `claude-` ou é `opus`, `sonnet` ou `haiku`, com ou sem sufixo `[...]`; um identificador com `/`,
   como `vendor/modelo`, nunca é) e **OpenRouter** se não é.
4. Execução sem snapshot (a execução foi apagada): vale o modelo registrado em `usage_record_models`, com a mesma
   regra de modelo; sem nenhum, **Não classificado**.

Por provedor: execuções, custo, tokens de entrada (e, no Markdown, a soma de saída).

## Medidas do estudo

Todas usam só os passos informados das execuções com `steps_reported`. O relatório diz quantas execuções e
passos ficaram de fora.

### Origem da entrada

Cada turno reenvia o contexto inteiro. Para saber de onde veio o que cada turno consumiu, mantenho a composição
do contexto, em tokens, por origem:

1. Primeiro turno: o contexto inteiro é **prompt inicial**.
2. Turno seguinte com entrada maior ou igual à anterior: o crescimento (`entrada(t+1) − entrada(t)`) é atribuído às
   ferramentas do turno `t`, em partes iguais; um turno sem ferramenta atribui a **texto do modelo**.
3. Turno seguinte com entrada menor (compactação): a composição inteira é reduzida na mesma proporção.
4. O consumo do turno é distribuído pela composição: a origem `o` recebe `consumo × composição[o] / entrada`.
   O consumo do **Claude** é o custo de entrada em unidades de entrada: `input × 1 + cache_read × 0,1 +
   cache_write × 1,25`. O dos demais provedores é a soma de tokens de entrada.

A origem de uma ferramenta vem do nome e do alvo gravado: **leitura de código** (`Read`, `read_file`,
`view_file`; e, pelo terminal, `cat`, `sed`, `head`, `tail`, `nl`, `rtk read`), **cd** (comando cujo alvo é só o
prefixo `cd`, `export` ou `pushd`: o que a instrumentação anterior ao D1 do épico não conseguia abrir), **busca**
(`Grep`, `Glob`, `grep_search`, `find_by_name`, `list_dir`, `grep`, `rg`, `find`, `ls`, `tree` e `rtk` dessas),
**edição** (`Edit`, `Write`, `MultiEdit`, `NotebookEdit` e equivalentes do agy), **subagente** (`Task`, `Agent`),
**MCP** (nome com prefixo `mcp__`), **terminal (outros)** (`Bash`, `run_command`) e **outras ferramentas**.

Com origem (`origin`) informada, a conta roda por pista: a pista do agente principal e a dos subagentes têm
composições próprias, e uma queda de entrada na pista de subagentes abre um novo subagente (nova composição, com o
turno como **prompt de subagente**). Sem origem, todos os turnos formam uma pista só (o estudo excluía 32
execuções do Claude intercaladas; aqui elas entram, sem separação).

O relatório traz, por provedor, a parcela de cada origem sobre o total (percentual do custo de entrada no Claude;
dos tokens nos demais). Limitação: a divisão em partes iguais entre as ferramentas de um turno e a proporção de
contexto são aproximações; por isso os percentuais derivados (38,4%, 16,3% e 43,4% do estudo) podem divergir um
pouco.

### Primeiro turno

Tokens de entrada do primeiro passo informado do agente principal, por provedor: execuções, mediana, p90, e a
mediana de `cache_write` desse turno. A parcela do prompt inicial reenviado em todos os turnos é a linha “prompt
inicial” da origem da entrada.

### Saída encadeada

Execuções com `agent_runs.chained_input` não vazio (só o tamanho em caracteres é lido): quantidade, percentual das
execuções, mediana, p90 e máximo, e a parcela estimada da entrada = `caracteres / 4 × passos informados` somados,
divididos pelos tokens de entrada (`input + cache_read + cache_write`) dos passos informados, ambos só nas execuções
com ao menos um passo informado (estimativa de 4 caracteres por token).

### Handoff consumido

Execuções cujo `consumed_handoff_id` aponta um handoff existente: quantidade, percentual, e mediana, p90 e máximo
do tamanho, em caracteres, de `summary`, `decisions`, `pending` e `risks` somados.

## Releitura por card

Para cada card, as execuções do período são ordenadas por `occurred_at`, `created_at`, `attempt_index` e `id`.
Cada execução tem o conjunto de arquivos **distintos** que leu. Um arquivo é **relido** na execução quando alguma
execução anterior do mesmo card, dentro do período, o leu. Taxa = relidos / lidos, somando pares (execução,
arquivo). O histórico fora do período não conta. A coluna é a da execução (`stage_key`), ordenada pela posição no
quadro.

Dois métodos, lado a lado:

- **Ferramentas de arquivo** (o método do estudo): só `Read`, `read_file` e `view_file`.
- **Ampliado**: também as leituras por terminal (`cat`, `sed`, `head`, `tail`, `nl`, `rtk read`) cujo alvo traz
  caminhos; esse alvo só existe nas execuções instrumentadas depois do D1 do épico. O relatório informa quantas
  leituras por terminal têm caminho (cobertura) e quantas só mostram o programa.

A **linha de base do estudo** acompanha cada coluna: `todo` 0,1%, `doing` 53,1%, `review` 56,8%, `staging`
49,0% e total 29,5% (1.916 de 6.492). Os tokens de entrada atribuídos a leituras relidas usam a composição da
origem da entrada com a marca de releitura de cada método (parcela do total de entrada do provedor).

## Medidas novas

Usam só execuções instrumentadas; o relatório diz a cobertura de cada uma (instrumentadas / execuções).

### Principal × subagentes

Execuções com `origin_reported`. Por provedor e por agente (`agent_name`): execuções medidas, passos e tokens de
entrada e saída do principal e dos subagentes (colunas `main_*` e `subagent_*` de `usage_records`), a parcela dos
subagentes e o **custo estimado por origem** = `cost_usd × unidades da origem / unidades totais`, com unidades =
`input + 0,1 × cache_read + 1,25 × cache_write + 5 × output` no Claude e a soma de tokens nos demais. Zero de
subagente numa execução informada é dado real.

### Passos não informados

Por provedor, nas execuções com `steps_reported`: passos, passos não informados (os quatro contadores em 0),
percentual, execuções com algum passo não informado e execuções em que todos são. Os ignorados nas demais medidas
por passo ficam aqui contados.

### Tamanho das partes do prompt

Execuções com linha em `usage_record_prompt_parts`. Cada `scheme` é um grupo à parte, nunca misturado (uma
delimitação diferente muda o que cada parte inclui). Por `scheme`: execuções e, para `agent`, `card`, `epic`,
`instructions`, `handoff`, `chained` e o total, a mediana, o p90 e a parcela do total, em caracteres.

## Como reproduzir o estudo da #501

Período do estudo: 02/12 a 23/12/2026, projeto Agentic Dev. O estudo leu o banco de produção por volta de
23/12/2026 23:18 UTC; execuções registradas depois dessa leitura (ou completadas depois, como os custos) não estão
nos números dele. Rode:

```bash
uv run --no-dev python -m app.analysis.remeasure --project <uuid do Agentic Dev> \
  --from 2026-12-02 --to 2026-12-23 --tz America/Sao_Paulo --recorded-before 2026-12-23T23:18:14Z
```

Resultado do estudo: 1.385 execuções, US$ 355,04, 2,01 bilhões de tokens de entrada; Claude US$ 230,63, Gemini
(AGY) US$ 114,30, OpenRouter 752 execuções e US$ 10,11. A zona (`America/Sao_Paulo`) e o corte são premissas
(a #501 não os registra): se os totais não baterem, varie primeiro o corte e a zona, e explique a diferença
restante por dados registrados depois (`created_at` posterior ao corte) ou por custos que só chegaram depois.

## Resultado da reprodução

_A preencher por quem operar a instância, com a saída do comando acima (só agregados), no PR e na #501._
