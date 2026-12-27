# ADR: Geração de cards multi-repositório

## Contexto
Hoje o gerador roda na worktree do épico, com comando de preparo, e devolve cards sem repositório. O PRD pede que cada card gerado tenha um repositório do projeto (RF-14), com agentes somente leitura (RNF-01).

## Decisão
- A geração roda no workspace de planejamento (D4), com os repositórios afetados em `origin/<feature_branch>`, sem comando de preparo, numa máquina v16 com os clones afetados (lote de D5).
- O contexto lista os repositórios afetados, e o envelope ganha `cards[].repository`, obrigatório quando há mais de um afetado.
- Referência fora do conjunto afetado ou desconhecida falha a geração nomeando o repositório; «Tentar de novo» refaz.
- `_create_cards` grava `repository_id`. O prompt e o `CARDS_ENVELOPE` do Runner e o preset Gerador de cards passam a tratar repositórios.

## Consequências
- Cards só nascem em repositórios com branch de feature, coerentes com as decisões aprovadas.
- A geração deixa de rodar o comando de preparo, inclusive em projetos de um repositório.

## Alternativas
- Todos os repositórios do projeto no workspace: mais clones e cards fora das decisões.
- Gerar sem ler código: cards piores.
- Remapear referências inválidas em silêncio: esconde erros.