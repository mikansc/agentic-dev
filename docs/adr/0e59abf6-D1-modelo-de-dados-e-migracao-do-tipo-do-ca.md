# ADR: tipo de card como coluna obrigatória em task_cards

## Contexto
O PRD exige um tipo obrigatório por card, entre quatro valores fixos, com padrão Tarefa, migrando todos os cards existentes e preservando o downgrade. Hoje `task_cards` não tem classificação; o contrato de leitura é `TaskCardRead`, carregado no board, nas listas de épico, na leitura por id/chave e no evento `CARD_UPDATED`. O repositório grava enums como VARCHAR sem constraint (`models/types.py:str_enum`), com valores em inglês (`CardStatus`, `PipelineScope`, colunas `backlog`, `production`).

## Decisão
- Novo `CardType(StrEnum)` com `TASK = task`, `EPIC = epic`, `BUG = bug` e `STUDY = study`.
- Coluna `task_cards.type` (`str_enum(CardType)`, comprimento 32), `nullable=False`, `default=CardType.TASK` e `server_default=task`.
- Migração `0034_card_type` adiciona a coluna com `server_default` e `NOT NULL` via `batch_alter_table`; o default preenche os cards preexistentes. O downgrade remove a coluna. Nenhum índice é criado, porque não há filtro nem ordenação por tipo nesta entrega.
- Os rótulos Tarefa/Épico/Bug/Estudo vivem na UI; a API serializa as chaves estáveis em inglês.
- Sem CHECK constraint, seguindo o padrão dos demais enums; a validação de domínio é feita pelas schemas Pydantic na borda.

## Consequências
- Cards preexistentes e inserts diretos, incluindo os cards gerados pela preparação de Épico, que não passam por `create_card`, recebem `task`.
- A leitura não ganha query nem join: o campo vem na linha já carregada, atendendo RNF-04.
- Escritas diretas no banco ainda podem gravar valor inválido; a API e o MCP recusam valores desconhecidos, nulos ou vazios com 422 na borda.
- O contrato de serialização é estável e independente do rótulo exibido, permitindo tradução e futuras superfícies sem migração de dados.

## Alternativas
- Tabela de catálogo editável: rejeitada; o escopo do PRD proíbe catálogo, rename e CRUD de tipos.
- Enum nativo do PostgreSQL: rejeitado; aumenta o custo de migração/downgrade e diverge do padrão `native_enum=False` do repositório.
- Coluna anulável com default só na aplicação: rejeitada; deixaria cards antigos e inserts diretos sem valor, violando RF-01.
- Valores em português na API: rejeitada; quebra a convenção de enums em inglês e acopla a serialização ao rótulo.
- CHECK constraint para os quatro valores: rejeitada; o repositório não usa constraints nos enums e o downgrade em SQLite ficaria mais pesado sem ganho de contrato.