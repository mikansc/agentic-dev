# ADR: Isolamento por proprietário e autorização via AuthMiddleware

## Contexto

Notas são estritamente privadas ao criador (`RF-02`) e devem reutilizar integralmente os escopos existentes de `TokenScope` (`read`, `write`, `runner`) em REST e MCP (`RNF-01`). No repositório, `AuthMiddleware` (`backend/app/core/auth.py`) já aplica essas regras de forma centralizada para todo path sob `/api/v1/*` (exceto `/api/v1/auth/*` e `/api/v1/tokens*`) e para `/mcp`.

## Decisão

1. Não modificar `AuthMiddleware` nem `TokenScope`: expor o módulo em `/api/v1/notes*` garante enforcement automático de `read` (`GET/HEAD/OPTIONS`), `write` (leitura/escrita) e recusa de `runner` (`403 runner_scope_not_allowed`).
2. Escopar toda operação em `services/notes.py` com `Note.user_id == user.id`, sem exceção para `UserRole.ADMIN`.
3. Ao buscar uma nota por `note_id` fora do escopo do usuário autenticado, responder `404 NotFoundError` (`code="not_found"`) para evitar enumeração de recursos privados.
4. Ao validar `project_id` opcional, verificar apenas a existência do registro em `projects` (`projects.get_project`), delegando a checagem de `repo_access` ao momento em que o usuário efetivamente inicia uma ideia no Discover (`create_idea`).

## Consequências

- Zero duplicação de lógica de autenticação/escopo entre REST e MCP.
- Isolamento garantido por construção na camada de serviço, impedindo vazamento cross-user mesmo para administradores.
- Captura rápida de notas funciona offline do GitHub e sem Local Runner ativo.

## Alternativas

- **Responder `403 forbidden` para notas de outros usuários**: informa ao chamador que o ID existe; `404` é mais seguro para recursos privados e atende `CA-02`.
- **Criar novo escopo de token (`notes`)**: explicitamente descartado pelo PRD (`RNF-01`).
- **Validar `repo_access` ao salvar nota**: introduz dependência síncrona do GitHub na captura rápida.