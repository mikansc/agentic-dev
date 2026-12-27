# ADR: Título da ideia independente do texto depois do registro

## Contexto
No Discover, o título da ideia é gerado da primeira linha preenchida do texto (`idea_title`, até 120 caracteres). Hoje `update_idea_text` o recalcula a cada edição, e com isso qualquer nome dado à ideia se perderia. O PRD do épico decidiu que, depois do registro, editar o texto nunca altera o título.

## Decisão
`update_idea_text` (`PATCH /api/v1/ideas/{id}`) deixa de recalcular o título. `idea_title()` passa a ser usado só no registro (`create_idea`). Não há migração: a coluna `discover_ideas.title` já existe e os valores atuais são mantidos.

## Consequências
- O significado do contrato `PATCH /ideas/{id}` muda: o título deixa de acompanhar o texto. A documentação, a descrição da ferramenta `update_idea_text` e a nota de versão são atualizadas.
- As ideias que aguardam refinamento passam à regra nova no deploy.
- Corrigir a primeira linha não corrige o título. Um aviso na edição do texto explica isso.
- Registro, importações e o caminho até o épico não mudam.

## Alternativas
- **Manter o título automático até o primeiro ajuste**, com a coluna `title_customized`. Foi rejeitada pelo usuário: são duas regras para explicar e exigiria migração.
- **Recalcular só quando a primeira linha muda.** Ainda sobrescreveria um título ajustado.