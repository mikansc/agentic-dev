# Fluxo: agentes de Review (Mapeador, Corretor e Juiz)

Guia do fluxo de revisão de Pull Request executado por três agentes encadeados na coluna de **Review** de um
quadro Kanban. O fluxo comenta, corrige e aprova/reprova o PR usando o **veredito do agente**
(`<agent_status>`), que interrompe a cadeia em caso de erro.

## Objetivo dos três agentes

A coluna de Review encadeia os agentes na ordem abaixo, com "usar resposta do passo anterior"
(`chain_previous = true`) a partir do segundo:

**[downstream][OR] PR writer** → **[downstream][OR] Review - Mapeador** → **[downstream][OR] Review - Corretor** → **[downstream][OR] Review - Juiz**

- **PR writer** (primeiro passo, quando a coluna consome handoff): reescreve o corpo do PR a partir do
  handoff da coluna anterior.

Em coluna que consome handoff, **todos** os agentes da cadeia (PR writer, Mapeador, Corretor e Juiz) recebem o handoff
da última coluna que produziu, com as referências (arquivos alterados e lidos, commits, PR, testes e lint), inclusive
em Play e reinício de passo. Os revisores começam pelos arquivos listados em vez de redescobrir o que mudou.
- **Review - Mapeador**: relê o PR e publica **apenas os achados novos** como comentários no PR (não repete
  achados já comentados ou resolvidos).
- **Review - Corretor**: corrige os achados apontados, roda a validação, commita com
  `fix(review): …` e responde `Resolvido em <sha>` para cada correção.
- **Review - Juiz**: relê o PR, roda a validação de novo, publica **exatamente um** resumo
  `<!-- review-pass -->` e emite o veredito:
  - `success` quando **aprova**;
  - `error` com o motivo em uma frase quando **reprova**.

Os agentes são globais (reutilizáveis em qualquer projeto/quadro), com escrita no repositório
(`can_write = true`) e modelo OpenRouter DeepSeek.

## Critério de aprovação

O Juiz aprova quando:

- não há nenhum achado **crítica**, **alta** ou **média** em aberto no PR; e
- a validação está verde — ou só falha em problemas comprovadamente pré-existentes (que já falhavam antes
  do PR).

Reprovado, o Juiz termina a resposta final com
`<agent_status>{"status":"error","reason":"…"}</agent_status>`. O veredito de erro interrompe a cadeia, falha
o card (`last_error` = motivo) e bloqueia o avanço automático.

## Como reprocessar uma passada

Depois de uma reprovação, rode **Tentar novamente** (`retry_card`, MCP `retry_card` ou o botão na interface).
A cadeia roda de novo do início; o **Mapeador pula** os achados já resolvidos ou existentes, o Corretor
reprocessa e o Juiz emite um novo veredito. Cada passada publica um único resumo `<!-- review-pass -->`.

## Aplicar o fluxo a outro quadro

1. Crie os três agentes como globais e com escrita:

   - `create_agent(is_global=true, can_write=true)` para **Review - Mapeador**;
   - `create_agent(is_global=true, can_write=true)` para **Review - Corretor**;
   - `create_agent(is_global=true, can_write=true)` para **Review - Juiz**.

2. Na coluna de Review do quadro, defina a cadeia com `set_pipeline`, encadeando os agentes com
   `chain_previous=true` a partir do segundo (o primeiro é o `PR writer` quando a coluna consome handoff):

   ```
   PR writer → Review - Mapeador → Review - Corretor → Review - Juiz
   ```

   Via MCP, `set_pipeline` recebe `board_id` (UUID ou prefixo) e a lista de `steps` da coluna; veja a
   configuração atual com `get_pipeline`.

O fluxo não exige nada além da cadeia de agentes e do veredito: a parada por erro, o resumo
`<!-- review-pass -->` e a reexecução por `retry_card` são o comportamento padrão.
