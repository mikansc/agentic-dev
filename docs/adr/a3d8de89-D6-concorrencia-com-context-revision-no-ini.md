# ADR: Revisão do contexto para início e edição concorrentes

## Contexto
Várias pessoas podem preparar a mesma ideia. O início precisa enviar exatamente o resumo confirmado (RF-29a, RNF-02). Edições simultâneas do texto não podem se perder em silêncio (Questão em aberto 4).

## Decisão
- `discover_ideas.context_revision` sobe a cada alteração de texto, arquivos ou links.
- `POST /start` e `PATCH /ideas/{id}` exigem `expected_revision`; se divergir, a resposta é 409 `idea_changed`.
- Adições e exclusões de arquivos e links não exigem revisão e são verificadas de novo sob trava.
- O editor da web adota a revisão nova sem avisar quando o texto base não mudou.

## Consequências
- O que é confirmado é o que vai para o agente.
- Conflitos de texto aparecem para o usuário, em vez de sobrescrever.
- Toda operação nova precisa chamar `bump_revision`, coberto por teste.

## Alternativas
- Última gravação prevalece.
- Hash do contexto.
- `updated_at` como versão.