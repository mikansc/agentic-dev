# ADR: Diagnósticos com códigos de erro e repositórios nomeados

## Contexto
RNF-04 exige que todo bloqueio de permissão, de clone, de desvínculo ou de preparação parcial nomeie os repositórios e o próximo passo, em pt-BR (RNF-05). Os erros de domínio (`DomainError`) já aceitam campos extras no corpo da resposta.

## Decisão
- Códigos novos ou estendidos em `services/errors.py`: `repo_access_denied` (com `repositories`), `duplicate_repository`, `duplicate_alias`, `last_repository`, `repository_unlink_blocked` (com `blockers`), `repository_required`, `repository_unlinked`, `issue_repository_mismatch`, `no_affected_repositories` e `runner_outdated` para planejamento multi-repo.
- Mensagens em pt-BR nomeiam os repositórios pelo rótulo e dizem o próximo passo; falhas de clone e de preparação são gravadas com o repositório.
- O frontend mapeia os códigos, e os documentos citam só códigos que existem (gates de docs-contracts).

## Consequências
- Clientes REST e MCP recebem listas estruturadas para agir.

## Alternativas
- Mensagem genérica sem lista: não atende RNF-04.