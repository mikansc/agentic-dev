# ADR: Tools do MCP para contexto e início do refinamento

## Contexto
Os assistentes externos precisam do mesmo fluxo da web (RNF-05). `create_idea` hoje dispara o agente. O início exige o ‘ok’ explícito do usuário (RF-32, RNF-10), como já acontece em `discard_idea(confirm=true)`.

## Decisão
- `create_idea` registra a ideia aguardando, sem disparo.
- Tools novas: `update_idea_text`, `add_idea_files`, `get_idea_file`, `delete_idea_file`, `add_idea_link`, `delete_idea_link` e `start_idea_refinement`.
- `start_idea_refinement` exige `confirm=true` e o `expected_revision` lido para o resumo.
- As instruções do servidor e a nota de lançamento descrevem o passo de iniciar.

## Consequências
- Os mesmos limites, validações e congelamento valem nos dois canais.
- O resumo aprovado pelo usuário é o que vai para o agente.
- Automações existentes precisam se adaptar.

## Alternativas
- Token de pré-visualização.
- Início sem confirmação.
- Tool única de contexto.