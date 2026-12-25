# ADR-0025: Referências no handoff e entrega a todos os agentes da coluna

- **Status**: Aceito
- **Feature**: `040-handoff-references`
- **Épico**: `3d19367b` (Referências no handoff entre colunas)

> Este é um índice consolidado. As decisões completas ficam em `docs/adr/3d19367b-D*.md`, exportadas do épico.

## Contexto

Até aqui o handoff levava só quatro textos e chegava apenas ao primeiro agente da coluna consumidora. Na Review, o primeiro
agente é o PR writer, enquanto quem lê o código são o Mapeador, o Corretor e o Juiz. Eles redescobriam arquivos, commits
e resultados de testes que a coluna anterior já conhecia.

## Decisão

1. **Referências são apontadores, nunca conteúdo**, guardadas em `card_handoffs.refs`, fora de `HandoffContent`
   ([D1](../../docs/adr/3d19367b-D1-referencias-em-coluna-propria-de-card-ha.md)).
2. **O Runner levanta** arquivos alterados, commits e PR
   ([D2](../../docs/adr/3d19367b-D2-runner-levanta-arquivos-alterados-commit.md)).
3. **O backend funde** sistema, agente e `card.pr_url` em `merge_refs`
   ([D3](../../docs/adr/3d19367b-D3-fusao-das-referencias-no-backend-em-todo.md)).
4. **O agente declara** arquivos lidos e checks no bloco `<handoff>`, conferidos em formato e existência na tentativa única
   ([D4](../../docs/adr/3d19367b-D4-bloco-handoff-com-referencias-do-agente.md)).
5. **Todo agente da coluna consumidora recebe o handoff completo**, em qualquer ponto de partida
   ([D5](../../docs/adr/3d19367b-D5-handoff-completo-a-todos-os-agentes-da-c.md)).
6. **Protocolo 19**, com recusa de Runners anteriores
   ([D6](../../docs/adr/3d19367b-D6-protocolo-19-com-recusa-de-runners-anter.md)).
7. **Edições herdam as referências e recusam `refs`** (`handoff_refs_read_only`)
   ([D7](../../docs/adr/3d19367b-D7-edicao-a-mao-e-mcp-herdam-as-referencias.md)).
8. **Acompanhamento por coluna e período** em `GET /usage/handoff-metrics`
   ([D9](../../docs/adr/3d19367b-D9-consulta-de-acompanhamento-por-coluna-e.md)).
9. **Textos em pt-BR e documentação de produto** descrevem a entrega a todos os agentes e as referências (D12).

## Consequências

- Efeito imediato em todos os quadros, sem configuração por coluna; handoffs antigos são entregues sem a seção.
- Mais texto por passo e por turno; o corte `MAX_CHAIN_CHARS` é mantido e o tamanho entregue é medido.
- Play ou reinício de passo `N > 0` sem handoff passa a falhar com “Handoff indisponível”.
- Runners anteriores ao protocolo 19 são recusados na conexão.

## Alternativas rejeitadas

- **Só referências para os demais agentes**: tira pendências e riscos de quem revisa.
- **Ativação por coluna**: contraria a abrangência automática do PRD.
- **Referências dentro de `content`**: mistura dados editáveis e herdados e as expõe à recuperação por LLM.
