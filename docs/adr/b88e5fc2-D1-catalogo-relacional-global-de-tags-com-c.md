# ADR: Catálogo relacional global de tags com chave normalizada e isolamento de versão

## Contexto
O catálogo de agentes combina agentes locais de cada projeto (`agents.project_id IS NOT NULL`) e agentes globais (`agents.project_id IS NULL`). Hoje apenas `skills` agrupa capacidades, mas `skills` integra `EXECUTION_FIELDS`: alterá-la sobe `Agent.version`, entra em `Agent.snapshot()` e restringe o que o runner executa. O épico exige tags compartilhadas em toda a instância, com renomeação, troca de cor e exclusão refletindo imediatamente em todos os projetos, sem incrementar versão nem afetar execução. Além disso, a suíte de testes roda em SQLite enquanto a produção roda em PostgreSQL, onde `LOWER()` tem semântica diferente para caracteres acentuados.

## Decisão
- Criar a tabela global `agent_tags` (`id`, `name` até 40 caracteres, `name_key` `UNIQUE`, `color`, `created_at`, `updated_at`) e a tabela associativa `agent_tag_links` (`agent_id`, `tag_id` como PK composta, com `ON DELETE CASCADE` para `agents.id` e `agent_tags.id`, mais índice em `tag_id`).
- Calcular `name_key` de forma determinística na aplicação removendo espaços nas pontas, decompondo Unicode em `NFD` sem marcas diacríticas (`Mn`) e aplicando `casefold()`. A edição da própria tag (`PATCH`) ignora o próprio `id` na verificação de unicidade, permitindo ajustar maiúsculas e acentos.
- Limitar cada agente a no máximo 20 tags e ordenar tags sempre por `(name_key, name, id)`.
- Manter `EXECUTION_FIELDS`, `Agent.snapshot()`, `AgentSummary`, `StepSpec` e `RUNNER_PROTOCOL_VERSION` sem qualquer referência a tags.

## Consequências
- Renomear, recolorir ou excluir uma tag reflete atomicamente em todos os agentes locais e globais vinculados, sem risco de referências órfãs.
- Promover um agente local a global (`project_id = None`) preserva seus vínculos automaticamente.
- Nenhuma operação de tag altera `Agent.version` ou o histórico de `agent_runs`.
- Não é possível cadastrar duas tags cujos nomes difiram apenas por caixa ou acento (ex.: `Revisão` e `revisao`).

## Alternativas
- **Coluna JSON `tags` na tabela `agents`:** rejeitada por exigir varredura e atualização em massa de linhas em cada renomeação/exclusão de tag e não garantir integridade referencial.
- **Unicidade apenas por `LOWER(name)` no SQL:** rejeitada por inconsistência entre SQLite (apenas ASCII) e PostgreSQL em caracteres acentuados do português.