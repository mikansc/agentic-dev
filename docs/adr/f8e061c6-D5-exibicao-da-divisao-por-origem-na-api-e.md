# ADR: Divisão por origem na API e no painel de Consumo

## Contexto
O PRD pede a origem de cada passo no detalhe da chamada e a divisão de tokens por origem na tabela por agente/versão e nos Candidatos, com “origem não identificada” à parte e o aviso de desde quando. O PRD também diz que nada mais no painel muda. O precedente é `steps_since` com “Detalhe por passo disponível desde [data]”. O `RunUsage.truncated` não é gravado.

## Decisão
- O detalhe da chamada expõe a origem por passo e um `origin_split` com passos e tokens por origem.
- `UsageAgentRow` e `AgentCallGroupRead` expõem `origin_split`: principal e subagente somados dos contadores das chamadas informadas, não identificada pelos totais das demais, e Plataforma e chamadas sem uso fora.
- `origin_since` acompanha o resumo e a lista de grupos.
- A divisão parcial é derivada de `steps_count >= 500`.
- A parcela do total não atribuída a passos não é exibida.
- Não há rotas, permissões, filtros nem ordenações novas.

## Consequências
- O Orquestrador pode ser decomposto no próprio painel.
- O US$ continua por chamada.
- O balde não identificado mistura base de totais com base de passos, e o texto do painel deixa isso claro.
- O cache do frontend não muda, porque os endpoints são os mesmos.

## Alternativas
- Endpoint dedicado.
- Gravar `truncated`.
- Exibir a parcela não atribuída.
- Dividir o custo em US$.

## Notas de implementação
- `origin_since` é o menor `occurred_at` das chamadas com `origin_reported = true`: restringe-se ao projeto (quando há) e ignora período e filtros de agente, origem e status.
- Na linha e no grupo, `main` e `subagent` somam contadores e `unidentified` soma os **totais** das demais chamadas; no detalhe da chamada, `unidentified` soma os **passos** coletados. O texto do painel (`frontend/src/components/usage/labels.ts`) deixa a diferença clara.
- `tokens_reported` por passo é derivado na leitura (os quatro contadores em zero) e não é gravado; ver o ADR `f8e061c6-D6`.
- Contrato dos campos: `specs/020-claude-usage-dashboard/contracts/usage-api.md`.
