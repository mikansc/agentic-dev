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

## Notas de implementação
- `update_idea_text` (`backend/app/services/discover.py`) não recalcula mais o título; `idea_title()` só é chamado no registro da ideia (`create_idea`). Testes: `backend/tests/test_discover_api.py`, `test_editing_the_first_line_of_a_never_adjusted_idea_keeps_the_title` e `test_editing_the_text_keeps_a_title_that_differs_from_the_first_line`.
- A tela avisa na edição do texto que o título não acompanha mais o texto (`frontend/src/components/discover/IdeaAwaitingPanel.tsx`, `idea-title-detached`).
- Documentação: README, UC014 (passo 8, FA16, RN04), US016 (CA03, CA12), `specs/019-product-discover-flow/contracts/discover-api.md` e `docs/releases/titulo-da-ideia-no-discover.md`.
