# ADR: Acesso no GitHub exigido em todos os repositórios do projeto

## Contexto
Hoje `require_dispatch_access` e `GET /projects/{id}/repository-access` consideram um único repositório. O PRD exige acesso a todos os repositórios do projeto para qualquer disparo, e um aviso que nomeie os repositórios sem acesso (RF-07, US-08).

## Decisão
- Verificação por projeto em paralelo, com o cache existente de 5 minutos por usuário e repositório.
- `repository-access` devolve o agregado e a lista por repositório, sem falhar por causa do GitHub.
- `require_dispatch_access` recusa com 403 `repo_access_denied` e `repositories` quando algum repositório é negado; `unknown` deixa passar.
- Disparos automáticos não são verificados de novo, e os bloqueios geram o evento de auditoria `dispatch_access_denied`.

## Consequências
- Mais chamadas ao GitHub por usuário e projeto, amortizadas pelo cache.
- Quem perde acesso a um repositório não dispara nenhuma ação no projeto até recuperá-lo.

## Alternativas
- Verificar só os repositórios da ação: contraria o PRD.
- Bloquear em `unknown`: uma instabilidade do GitHub pararia a plataforma.