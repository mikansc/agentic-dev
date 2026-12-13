# ADR: contrato MCP do tipo de card

## Contexto
RF-02, RF-09, RF-11 e RF-15; US-04 e US-05. O MCP espelha a API REST. `create_card` hoje aceita título, descrição, épico, quadro e flag de execução; `update_card` aceita título, descrição, épico e unlink e é documentado como Backlog-only. As leituras devolvem o JSON bruto da API. `delete_card` é a única operação que exige `confirm=true`.

## Decisão
- `create_card` ganha parâmetro opcional `type`, repassado no corpo; omitido, a API aplica Tarefa.
- `update_card` ganha parâmetro opcional `type`, no mesmo corpo dos demais campos. Payload só com `type` funciona em qualquer coluna/status e em card arquivado; payload misto continua exigindo card editável no Backlog, e o backend recusa tudo atomicamente fora disso.
- As ferramentas de leitura `get_card`, `get_kanban_board` e `list_epic_cards` passam a expor `type` sem lógica nova, porque repassam o JSON da API; só as descrições citam o campo e os quatro valores.
- Não há confirmação explícita para alterar o tipo de card arquivado: a operação é reversível e não destrutiva, e `confirm` permanece reservado às operações irreversíveis, como `delete_card`.
- Valores inválidos viram `ToolError` de categoria `validacao` pelo mapeamento 422 existente.

## Consequências
- O catálogo de ferramentas não cresce; agentes passam a criar, ler e reclassificar cards com as ferramentas que já usam.
- A descrição de `update_card` precisa explicar a exceção do tipo para não induzir o agente a achar que título e descrição funcionam fora do Backlog.
- US-05 é atendida via `update_card` com `type` isolado e `resolve_card` aceitando chave ou UUID de card arquivado.
- Testes de contrato e integração cobrem corpo, rota e leitura do campo.

## Alternativas
- Nova ferramenta `set_card_type`: rejeitada; aumenta o catálogo e o PRD pede que as ferramentas de criação e edição aceitem o tipo.
- Exigir `confirm=true` para card arquivado: rejeitada; o tipo é reversível e não destrutivo, e o padrão do MCP reserva confirmação para exclusão.
- Não aceitar `type` em `update_card` e expor só na criação: rejeitada; viola RF-11 e RF-09.