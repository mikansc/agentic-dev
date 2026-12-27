# ADR: Controle de concorrência do título pelo valor esperado

## Contexto
O PRD exige que quem salva depois de outra pessoa seja avisado com o título atual, sem perder o que digitou (RF-12), e que cliques repetidos resultem num único ajuste (RF-14). `context_revision` já protege o texto, o contexto e Iniciar refinamento. `updated_at` muda a cada atividade da conversa.

## Decisão
`PUT /ideas/{id}/title` recebe `expected_title`, o título lido ao começar a editar. Quando o título informado é igual ao gravado, a resposta é `200` sem efeito. Caso contrário, se o gravado difere de `expected_title`, a resposta é `409 idea_title_changed` com `current_title` no corpo. Não há coluna nova.

## Consequências
- Não há migração nem campo novo nas leituras.
- Envios repetidos são idempotentes.
- A sequência A→B→A não é detectada, o que é aceitável para um rótulo.
- O controle é diferente do usado no texto (revisão numérica). A interação na tela segue o mesmo padrão.

## Alternativas
- **Coluna `title_revision`.** Migração e campo novo sem ganho de produto.
- **`context_revision`.** Conflitos falsos no início e no texto.
- **`updated_at`.** Muda com mensagens e turnos.
- **Último a salvar vence.** Viola RF-12.

## Notas de implementação
- O serviço compara primeiro o título normalizado com o gravado (igual devolve `200` sem efeito e sem evento) e só depois `expected_title` com o gravado (`IdeaTitleChangedError`, código `idea_title_changed`, `current_title` no corpo). A comparação é exata. Testes: `backend/tests/test_discover_api.py`, `test_rename_checks_for_no_change_before_the_conflict`, `test_rename_with_a_stale_expected_title_is_a_conflict_with_the_current_title`, `test_rename_compares_the_expected_title_exactly`.
- Na tela, `useIdeaTitleEdit` mantém o rascunho e mostra o título atual no conflito (`idea-title-conflict`).
