# ADR: Tabelas de arquivos e links do contexto da ideia

## Contexto
O contexto da ideia tem até 5 arquivos Markdown (200 mil caracteres no total) e 10 links, com nome e endereço únicos por ideia. A leitura da ideia é refeita por todos os participantes a cada `DISCOVER_UPDATED`. O repositório não tem armazenamento de objetos.

## Decisão
- `discover_idea_files`: nome, `name_key` (casefold), conteúdo em `Text`, `char_count`, `byte_size`, autor e data; único por (`idea_id`, `name_key`).
- `discover_idea_links`: `url`, `url_key` normalizada, título e descrição opcionais, autor e data; único por (`idea_id`, `url_key`).
- `discover_ideas.context_revision` para controle de concorrência.
- As listagens leem só os metadados; o conteúdo só sai no endpoint do arquivo e no despacho.

## Consequências
- A leitura da ideia continua leve.
- A unicidade é garantida pelo banco, além da verificação sob trava.
- Ideias antigas ficam com contexto vazio, sem migração de dados.

## Alternativas
- Coluna JSON na ideia: leitura pesada e sem unicidade.
- Tabela polimórfica: colunas anuláveis misturadas.
- Armazenamento de objetos: infraestrutura nova para volumes pequenos.