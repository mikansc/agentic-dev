# ADR: Observabilidade multi-repositório

## Contexto
RNF-06 pede dados de adoção, de conclusão e falhas parciais por repositório, de bloqueios por clone ou permissão parcial e de custo por repositório. Quase tudo fica no estado persistido pelas outras decisões; só os bloqueios por permissão não são gravados hoje.

## Decisão
- Derivar do estado: vínculos ativos, `epic_repositories` (estados, `attempts`, `failures`), pedidos de clone por repositório e lote, e consumo por repositório.
- Gravar o bloqueio por permissão como `AuditEventType.DISPATCH_ACCESS_DENIED` (ator, projeto, repositórios, ação), visível na trilha de auditoria.
- `GET /operations/multi-repo` com indicadores do período, e logs estruturados com nomes estáveis.

## Consequências
- Nenhuma tabela nova de eventos; a trilha de auditoria passa a ter um evento operacional de negação de acesso.
- Os indicadores são calculados sob demanda e limitados ao período pedido.

## Alternativas
- Só logs: bloqueios não consultáveis sem agregador.
- Tabela genérica de eventos: duplica estado e auditoria.