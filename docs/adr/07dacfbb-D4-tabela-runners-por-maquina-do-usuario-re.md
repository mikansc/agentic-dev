# ADR: Runner por máquina e por usuário no modelo de dados

## Contexto
A tabela `runners` é por projeto (`project_id`, `name`), e a autenticação usa `runner_tokens`. O limite de paralelismo é `projects.max_parallel`. A Entrega 1 torna o runner por máquina, autenticado por token do usuário, com limite próprio.

## Decisão
`runners` passa a ter `owner_id`, `token_id` único, `name`, `max_parallel` (1..8, padrão 2), `version`, `system_info`, `online` e `last_seen_at`. `runner_tokens` e `projects.max_parallel` são removidos. A migração `0025` apaga os runners existentes, sem migrar dados.

## Consequências
- Uma linha por token e máquina, e o limite sobrevive a reconexões.
- Rotacionar o token cria um runner novo.
- O downgrade da migração não restaura tokens nem runners antigos.

## Alternativas
- **`machine_id` local independente do token:** rejeitado por permitir o mesmo token em várias máquinas.
- **Manter `projects.max_parallel` como teto:** rejeitado por gerar dois limites concorrentes.