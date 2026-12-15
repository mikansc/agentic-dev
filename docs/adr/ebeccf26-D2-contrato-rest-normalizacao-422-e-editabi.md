# ADR: Contrato REST e normalização de `github_issue_number`

## Contexto
Os endpoints `POST /projects/{project_id}/cards`, `POST /epics/{epic_id}/cards` e `PATCH /cards/{card_id}` compartilham `TaskCardCreate`, `TaskCardUpdate`, `TaskCardRead` e `card_service` (`RF-02`, `RF-03`). O `RNF-03` exige que entradas em formato de número, `#XXX` ou URL de issue do GitHub sejam validadas e normalizadas tanto no frontend quanto no backend, retornando 422 para números não positivos ou strings malformadas.

## Decisão
1. Criar um parser puro `_parse_github_issue_number(value: Any) -> int | None` em `backend/app/schemas/task_card.py` aplicado via `BeforeValidator` em `TaskCardCreate.github_issue_number` e `TaskCardUpdate.github_issue_number`:
   - `None` → `None`;
   - `bool` → `ValueError` (evita coerção implícita de `True`/`False` para `1`/`0`);
   - `int` → exige `> 0`;
   - `str` → `strip()`; se vazio retorna `None`; senão exige correspondência exata com `^#?([1-9][0-9]*)$` ou `^https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/issues/([1-9][0-9]*)(?:/)?(?:[?#].*)?$` e retorna `int(group(1))`;
   - qualquer outro tipo ou formato → `ValueError` (HTTP 422).
2. Em `TaskCardUpdate._not_empty`, manter apenas `("title", "description", "type")` na checagem de não-nulo, permitindo `{"github_issue_number": null}` para desvincular a issue.
3. Em `TaskCardRead`, adicionar `github_issue_number: int | None = None`, garantindo presença automática em todas as respostas REST e no broadcast `CARD_UPDATED`.
4. Em `card_service.update_card`, aplicar `if "github_issue_number" in fields: card.github_issue_number = data.github_issue_number` sem alterar `type_only = fields == {"type"}`, preservando a restrição de Backlog ocioso em épico ativo.

## Consequências
- **Positivas**: contrato único e determinístico entre UI, REST API e MCP; nenhuma nova rota necessária; broadcast WebSocket e leitura de épicos (`EpicRead.cards`) herdam o campo automaticamente.
- **Negativas**: URLs de issues de outros repositórios GitHub válidas sintaticamente têm seu número extraído sem verificação contra `project.repo_url`, assumindo que o usuário referencia o repositório do projeto.

## Alternativas
- **Aceitar apenas `int | None` no backend**: descartado por não atender a normalização de `#XXX`/URL no backend citada em `RNF-03`.
- **Validar `owner/repo` contra `project.repo_url` no serviço**: descartado para manter a validação autossuficiente na borda Pydantic e evitar falhas falsas em repositórios renomeados/transferidos.