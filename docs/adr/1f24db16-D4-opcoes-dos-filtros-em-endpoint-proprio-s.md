# ADR: Endpoint de opções dos filtros de Finalizados

## Contexto
Os filtros de épico e de usuário só devem oferecer valores que existem nos cards arquivados do projeto (RF-10, RF-11). Eles não podem depender de `GET /users`, que exige `users.manage` (RF-17).

## Decisão
Criar `GET /api/v1/projects/{project_id}/cards/archived/filters`, que devolve:
- `epics`, com `id`, `title` e `archived`;
- `requesters`, com `id` e `name`, via `RequestedByRead`;
- `has_unrequested`.

As opções são sempre calculadas sobre todos os arquivados do projeto, sem cascata. O acesso é o mesmo da listagem.

## Consequências
- As opções ficam estáveis enquanto o usuário filtra e são buscadas uma vez por visita, separadas das páginas da listagem.
- Qualquer usuário autenticado vê o nome ou login de quem disparou cards do projeto. O card já expõe isso em `requested_by`.
- O `status` da conta não é exposto.

## Alternativas
- Opções na resposta da listagem: recalculadas a cada página.
- Opções em cascata: com seleção única, podem esconder o próprio valor escolhido.
- Montar as opções no cliente: `GET /users` exige `users.manage`, e as listas de épicos não dizem quais têm cards finalizados.