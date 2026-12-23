# ADR: Estágio `awaiting` e registro sem disparo

## Contexto
Hoje `create_idea` cria a ideia em `refining`, grava o texto como 1ª mensagem e dispara o 1º turno. Por isso exige agente e Runner (`check_discover_ready`). O PRD separa registrar de iniciar e quer permitir o registro sem Runner.

## Decisão
- `IdeaStatus.AWAITING` (`awaiting`), gravado como VARCHAR (`str_enum`), sem DDL para o valor.
- `create_idea` cria a ideia em `awaiting`, sem mensagem, sem turno e sem `check_discover_ready`; só faz broadcast.
- `require_dispatch_access` continua no registro (RF-02) e é repetido no início.
- `discover_ideas.started_at` e `started_by_id` ficam nulos até o início.
- `discard_idea` aceita `awaiting`.
- A conversa técnica e a reabertura do épico continuam em `refining`.

## Consequências
- Registrar não depende de Runner nem de agente.
- `create_idea`, no REST e no MCP, deixa de disparar o agente: é uma mudança perceptível para automações.
- Ideias existentes ficam como estão; `started_at` nulo identifica as anteriores à entrega.

## Alternativas
- Representar a espera como `refining` sem mensagens: exceções espalhadas pelo código.
- Registro sem verificação de acesso no GitHub: contraria RF-02.