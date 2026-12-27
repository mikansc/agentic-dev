# ADR: Repositório do card, padrão do quadro e issue por repositório

## Contexto
Hoje os cards herdam o repositório do projeto. O PRD exige exatamente um repositório por card, quadros livres com repositório padrão opcional, troca só no Backlog e issues resolvidas contra o repositório do card (RF-16 a RF-18).

## Decisão
- `task_cards.repository_id`, com CHECK que só admite nulo para o card controlador (`type = 'epic'`, D8); a migração preenche com o vínculo legado.
- `kanban_boards.default_repository_id` opcional, limpo no desvínculo.
- Na criação, vale o repositório informado; senão, o padrão do quadro; senão, o único vínculo ativo; senão, 422 `repository_required`.
- A troca de repositório só é aceita com o card parado no Backlog. A troca de quadro preserva repositório, branch, commit e PR.
- Issue numérica é resolvida no repositório do card, e URL de outro repositório é recusada com `issue_repository_mismatch`. Trocar o repositório de um card com issue exige enviar `github_issue_number` na mesma requisição.

## Consequências
- O despacho do card usa URL, branch base e comando de preparo do seu vínculo.
- Agentes que criam cards pelo MCP em projetos multi-repo sem padrão no quadro precisam informar o repositório.

## Alternativas
- Repositório inferido do quadro: os quadros são livres.
- Limpar a issue em silêncio na troca: perda sem aviso.
- Repositório opcional para qualquer card: cards sem onde rodar.