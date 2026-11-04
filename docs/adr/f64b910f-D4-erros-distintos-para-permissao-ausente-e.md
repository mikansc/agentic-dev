# ADR: Erros de permissão e limite do GitHub

## Contexto

O cliente atual trata limite e queda como `github_unavailable` e não reconhece limite secundário. A modal precisa explicar permissão ausente, autorização inválida e limites.

## Decisão

Adicionar o código `github_issues_permission_missing`, detectado pela chamada de labels. Manter `github_unavailable` para limites, com `reason` e `retry_after` no corpo.

## Consequências

A modal distingue os casos sem quebrar clientes atuais. A lista espera a resposta de labels. A sonda depende de um comportamento do GitHub que ainda precisa ser confirmado.

## Alternativas

- Detectar pela busca: pode devolver vazio sem erro.
- Código próprio para limite: mais claro, mas muda o contrato atual.
- Consultar as permissões da instalação: exigiria credenciais do App, e hoje não há private key.