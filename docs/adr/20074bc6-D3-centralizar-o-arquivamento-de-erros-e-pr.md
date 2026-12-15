# ADR: Arquivamento transacional centralizado de erros ativos em start_turn

## Contexto
Hoje apenas `discover.retry_turn` arquiva a mensagem `ERROR` do turno anterior. Ações como `retry_message`, `close_idea`, `close_round`, `send_message`, `answer_questions` e `restart_from` (para erros anteriores ao corte) deixam mensagens `kind='error'` e linhas `kind='prd_status'` com `status='failed'` visíveis na conversa. Além disso, o arquivamento precisa ocorrer na mesma transação do novo turno (`RNF-01`) e nunca pode acontecer se alguma pré-condição falhar (`RNF-02`).

## Decisão
1. Criar `archive_active_errors(session, idea_id, *, now)` em `backend/app/services/discover.py`, buscando mensagens ativas (`archived_at IS NULL`) com `kind IN (ERROR, PRD_STATUS)` e marcando `archived_at = now` nas linhas `ERROR` e nas `PRD_STATUS` com `(payload or {}).get('status') == 'failed'`.
2. Chamar `archive_active_errors` dentro de `start_turn`, mantendo o novo `PRD_STATUS` intacto porque ele entra com `status == 'generating'` (e preservando `PRD_STATUS` anteriores com `status == 'ready'`).
3. Não usar operadores JSON específicos de dialeto SQL, mantendo compatibilidade idêntica entre SQLite e PostgreSQL.

## Consequências
- Garantia estrutural de que toda e qualquer via que inicia um novo turno limpa erros e status falhos anteriores na mesma transação.
- Nenhuma alteração de dados ocorre se `check_can_start_turn`, `check_discover_ready` ou `check_round_open` falharem antes de `start_turn`.
- Em `restart_from`, erros no ramo descartado mantêm `restart_id`, enquanto erros anteriores ao corte (caso existam) são arquivados sem `restart_id`.
- Nenhuma migração de banco de dados é necessária.

## Alternativas
- **Espalhar chamadas de limpeza por cada serviço**: mais propenso a esquecimento em `epic_technical.py` ou futuras operações.
- **Ocultar erros apenas no frontend**: violaria RNF-01 e faria os erros reaparecerem ao recarregar a página.
- **Deletar fisicamente as linhas de erro**: quebraria o padrão de arquivamento auditável (`archived_at`) já adotado em `discover_messages`.