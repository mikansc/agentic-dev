# Runbook: medir o peso do primeiro turno dos agentes

Etapa 1 de D14 do épico "Enxugar o prompt dos agentes e aproveitar o cache" (decisão D1: medição por scripts
versionados, sem tela). Mede, **antes de qualquer mudança de plataforma**, quanto do primeiro turno de um agente
vem de ações (MCP), skills, instruções permanentes e da base do Claude. Dois instrumentos:

1. `runner/scripts/measure_first_turn.py` — experimento controlado no Claude real.
2. `backend/app/scripts/first_turn_report.py` — relatório a partir do banco, com o que já aconteceu em produção.

Nenhum dos dois cria rota, tela ou tabela. O relatório só lê o banco.

## 1. Experimento controlado

Ambiente: a máquina do runner, com o `claude` logado e no `PATH`, e um clone limpo do repositório a medir.
A CLI roda com `--setting-sources project,local` (como o runner), sem as variáveis `CLAUDECODE` e
`CLAUDE_CODE_ENTRYPOINT`, e o script nunca lê `~/.claude`.

```bash
cd runner
uv run python scripts/measure_first_turn.py --repo /caminho/do/clone --access read --model <modelo-do-agente> > saida-leitura.md
uv run python scripts/measure_first_turn.py --repo /caminho/do/clone --access write --model <modelo-do-agente> > saida-escrita.md
```

- `--access read|write`: flags de agente sem e com escrita (`read_only_tool_flags`/`write_tool_flags`); rode os dois.
- `--model`: o modelo do agente medido; sem ele vale o padrão da CLI. Rode uma vez por modelo relevante.
- `--repeat N` (padrão 3): repetições por variante, intercaladas; o peso é a mediana.
- `--skip-mechanisms`: só as cinco variantes de peso. `--work-dir DIR`: diretório vazio para as worktrees.

Cada execução cria duas worktrees destacadas do `HEAD` (uma intacta, outra sem `CLAUDE.md`/`AGENTS.md`) fora do
repositório e as remove no fim; o clone original não é alterado. O prompt é mínimo e a CLI roda com `--max-turns 1`.

Variantes de peso: `full` (como o runner), `no_actions` (`mcp__agentic-dev__*` dentro do `--disallowedTools`
existente), `no_skills` (`--disable-slash-commands`), `no_instructions` (instruções removidas só na cópia) e `bare`
(as três: a base do Claude). O peso de uma parte é `full − variante`; o peso de cada variante é a mediana de
entrada + leitura de cache + gravação de cache do **passo 1**, lido com o `AgentOutputParser` do runner.

Variantes de mecanismo (validam o que o épico assume): `skill_overrides` (D7), `append_prompt_file`,
`exclude_dynamic` e `system_prompt_file` (D10). A saída registra "suportado" (com a variação de peso e, no D7, se o
evento `init` ainda lista skills), "não suportado/inválido" (a CLI recusou a flag, com o stderr) ou "indeterminado"
(o `init` não traz `skills`). Se um mecanismo não existir na versão instalada, o épico segue para o plano B.

O cabeçalho da saída traz a versão da CLI e o modelo usado: sem eles a medição não vale como linha de base.

## 2. Relatório do banco

A partir de `backend/`, com o `.env` apontando para o banco a medir. Nesta máquina o `.env` local quebra o pytest,
mas o relatório usa só `DATABASE_URL`; use um banco de produção somente leitura quando houver.

```bash
cd backend
uv run python -m app.scripts.first_turn_report \
  --period antes=2026-12-01:2026-12-10 --period depois=2026-12-11:2026-12-20 \
  [--tz America/Sao_Paulo] [--agent NOME ...] [--project NOME_OU_UUID]
```

Seções: mediana de `cache_write_tokens` da posição 1 por período, agente e versão (só passos de coluna cujo
harness resolvido é `claude`: `agent_snapshot.harness`, ausente = claude, na tentativa 1; `fallback_info.harness`
na tentativa 2); execuções concluídas sem erro, tentativas extras (`retry_of_run_id`) e custo médio; primeiro turno
por agente; `outcome` dos jobs da coluna Review nos cards em que o agente rodou; e a contagem de registros deixados
de fora (sem execução, fora de coluna, outro harness, sem passos). Os dias dos períodos são dias locais
(`app/services/local_days.py`, `--tz`, padrão `America/Sao_Paulo`); data inválida ou extrema encerra com código 2.

Virada das ações e skills (migração `0060`, D9): o relatório traz a seção **Virada das ações e skills**, com o
`rollout_summary` de todos os agentes que o têm (skills anteriores, ações e skills preenchidas, retiradas por
proibido, janela, versão da virada e se a versão atual ainda é a dela), e a seção **Sinais de piora: antes × virada**,
que compara por agente as chamadas das versões anteriores à da virada com as da versão da virada em diante
(concluídas sem erro, tentativas extras, custo médio e primeiro turno) e marca a piora. Só cobre chamadas de coluna
no harness `claude` e ignora `--period`.

Ordem do texto do agente de card (etapa 3 de D14, D10): o relatório termina com a seção **Ordem do texto do agente
de card**, que registra o que está na parte fixa e na variável, as variáveis que não puderam ser movidas (cwd, data
e `git status`, tratadas por `--exclude-dynamic-system-prompt-sections`) e o plano B. Para **separar o efeito das
etapas 2 e 3**, use três períodos, cada um entre as datas de deploy:

```bash
uv run python -m app.scripts.first_turn_report \
  --period antes=AAAA-MM-DD:AAAA-MM-DD --period etapa2=AAAA-MM-DD:AAAA-MM-DD --period etapa3=AAAA-MM-DD:AAAA-MM-DD
```

`antes → etapa2` é o efeito da virada das ações e skills; `etapa2 → etapa3`, o da ordem do texto. Compare
`cache_write_tokens` da posição 1, as concluídas sem erro, as tentativas extras e o custo. **Plano B:** se a etapa 3
não mostrar ganho ou mostrar mudança de resultado, suba o runner com `AGENTIC_AGENT_COMMAND` sem
`{system_prompt_flags}` (só reordena a mensagem). Publique a comparação no PR (seção 3).

Modo de comparação original × cópia (validação da virada, US-08):

```bash
uv run python -m app.scripts.first_turn_report --project NOME_OU_UUID --original "Dev" --copy "Dev (enxuto)" \
  [--switch-at AAAA-MM-DD] [--reference-runs N]
```

A troca é a primeira execução da cópia no projeto (ou `--switch-at`). A referência são as N últimas execuções do
original imediatamente antes da troca, com N igual ao número de execuções da cópia (ou `--reference-runs`), no
mesmo projeto; se o original for um agente global, as execuções dele em **outros projetos**. A tabela mostra o
primeiro turno do original e da cópia lado a lado, com a linha **queda** (percentual da mediana por coluna;
negativo = aumento), e a subseção **Sinais da validação** (concluídas sem erro, tentativas extras, custo, falhas
técnicas, reprovações, mínimo de 20 execuções e 14 dias e sinais de piora). O procedimento completo está em
[lean-agent-copies.md](lean-agent-copies.md).

Garantias: a transação é `READ ONLY` no PostgreSQL e termina em rollback; a URL do banco nunca é impressa.

## 3. Publicar a saída no PR

Cole as saídas na descrição do PR (ou em comentário), cada uma com o comando exato e o ambiente (RNF-06):

- o comando, com os argumentos usados;
- a versão da CLI e o modelo (já no cabeçalho do experimento) e a data da execução;
- para o relatório: o banco (ambiente, não a URL), os períodos e o fuso;
- o Markdown sem edição, dentro de um bloco `<details>` quando for longo.

Não publique nomes de clientes, caminhos locais sensíveis nem a URL do banco.

## Testes

`backend/tests/test_first_turn_report.py` (cálculo, filtros, datas, comparação) e
`runner/tests/test_measure_first_turn.py` (variantes e pesos com um `claude` falso). O experimento real e o relatório
de produção não rodam em teste: são feitos pelo operador conforme este runbook.
