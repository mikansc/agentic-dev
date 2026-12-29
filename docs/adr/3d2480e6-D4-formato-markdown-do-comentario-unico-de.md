# ADR: Upsert idempotente do comentário único de ADRs via GitHub Issues Comments API

## Contexto
No modo sem arquivos de ADR, cada PR de feature preparado deve receber um único comentário contendo todas as ADRs aplicáveis ao repositório (próprias e de nível do projeto), atualizado no lugar a cada reaprovação ou retentativa, recriado se alguém o apagar, nunca publicado parcialmente e sem notificar seguidores do PR nas atualizações (`RF-16` a `RF-20`, `RNF-06`). Como o `gh` CLI no Runner opera autenticado com o usuário GitHub do desenvolvedor, mecanismos baseados apenas no «último comentário do autor» (`gh pr comment --edit-last`) correm risco de sobrescrever comentários humanos feitos pelo próprio usuário no PR.

## Decisão
- Montar o corpo completo do comentário no backend (`epic_execution.adr_comment`), prefixado por `<!-- agentic-dev:epic-adrs epic_id=<uuid> -->` e aviso de geração automática em `pt-BR`.
- Rejeitar integralmente corpos com mais de 65.536 caracteres (`MAX_GITHUB_COMMENT_CHARS`), sem truncar.
- No Runner (`tools/github.py`), resolver o PR da feature branch via `gh pr view <branch> --json number,url` e realizar upsert via `gh api` com `--input` em arquivo JSON temporário:
  1. Com `adr_comment_id` conhecido: `PATCH repos/{owner}/{repo}/issues/comments/{id}` (se `404`, descartar o ID e seguir para o passo 2).
  2. Sem ID válido: buscar em `GET repos/{owner}/{repo}/issues/{number}/comments` (`--paginate`) comentário contendo o marcador HTML do épico; se existir, atualizar com `PATCH`; caso contrário, criar com `POST`.
- Quando uma reaprovação deixar zero ADRs aplicáveis num repositório que já possuía `adr_comment_id`, remover o comentário antigo via `DELETE`.

## Consequências
- Apenas o `POST` inicial gera notificação no GitHub; atualizações via `PATCH` são silenciosas.
- Edições manuais são sobrescritas mesmo que o marcador HTML tenha sido apagado (via `adr_comment_id`), comentários excluídos são recriados (`404` → `POST`) e quedas de conexão não duplicam comentários (descoberta pelo marcador HTML).
- Nenhum comentário humano do desenvolvedor corre risco de ser alterado.

## Alternativas
- `gh pr comment --edit-last`: descartado por risco real de sobrescrever comentários humanos do mesmo usuário no PR.
- Comentário por decisão: descartado pelo PRD (polui a timeline e multiplica notificações).