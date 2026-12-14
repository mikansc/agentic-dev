# ADR: Coluna `github_issue_number` em `task_cards`

## Contexto
O modelo `TaskCard` (`backend/app/models/task_card.py`) já possui a coluna `number` para a numeração sequencial por quadro (`SPEC-7`), mas não armazena nenhuma referência estruturada a uma issue do GitHub. O PRD exige um campo opcional inteiro positivo (`RF-01`) com migração retrocompatível que preserve todos os cards existentes com valor `NULL` (`RNF-01`).

## Decisão
Adicionar em `TaskCard` o campo `github_issue_number: Mapped[int | None] = mapped_column(Integer, nullable=True, default=None)` e criar a migração `0037_card_github_issue.py` (revisando `0036`) usando `op.batch_alter_table("task_cards")` para adicionar a coluna `sa.Column("github_issue_number", sa.Integer(), nullable=True)` sem backfill, sem índice e sem `CHECK`.

## Consequências
- **Positivas**: migração instantânea e retrocompatível em SQLite (testes) e PostgreSQL (produção); nomenclatura sem ambiguidade com `TaskCard.number`; downgrade limpo via `batch.drop_column("github_issue_number")`.
- **Negativas**: não há índice para buscas por número de issue nem constraint `CHECK` no banco; caso futuramente surjam filtros por issue no board, um índice poderá ser adicionado em migração posterior.

## Alternativas
- **`issue_number`**: descartado pela proximidade semântica com `TaskCard.number`.
- **Armazenar texto/URL (`String`/`Text`)**: descartado por divergir de `RF-01` e por duplicar o `repo_url` do projeto.
- **Adicionar `CHECK (github_issue_number > 0)`**: descartado para manter alinhamento com o padrão adotado em `0034_card_type.py` (validação concentrada na camada Pydantic/serviços).