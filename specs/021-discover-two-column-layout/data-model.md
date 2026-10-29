# Data Model: Layout em duas colunas na tela de discover

Nenhuma entidade, campo, migração ou endpoint novo. O card lê o `Idea` já retornado por
`GET` da ideia (`api.getIdea`), tipado em `frontend/src/types/api.ts`.

## Idea (existente) — campos usados

| Campo | Tipo | Onde aparece | Regra |
|-------|------|--------------|-------|
| `title` | `string` | Cabeçalho do topo | Quebra em várias linhas (`overflow-wrap: anywhere`) |
| `project_id` | `string` | Links (voltar, Revisar PRD, Ver Entrega) | — |
| `status` | `'refining' \| 'closed' \| 'discarded'` | Card: `IdeaStatusBadge` | Define quais ações aparecem |
| `created_at` | ISO string | Card: "Criada em" | `formatDate` (pt-BR, curto) |
| `updated_at` | ISO string | Card: "Atualizada em" | `formatDate`; tocado pelo backend a cada mensagem/turno |
| `active_turn` | `IdeaTurn \| null` | Card: habilitação | Turno ativo desabilita Fechar e Descartar |
| `draft` | `IdeaDraft \| null` | Card: "Revisar PRD" | Só em `refining` com draft |
| `delivery_id` | `string \| null` | Card: "Ver Entrega" | Só em `closed` com entrega |

Entrada externa ao `Idea`: `runnerOnline` (de `useRunnerOnline`) — runner offline desabilita "Fechar ideia".

## Matriz de ações do card por status

| Status | Revisar PRD | Fechar ideia | Descartar | Ver Entrega |
|--------|-------------|--------------|-----------|-------------|
| `refining` | se `draft` | habilitado se sem turno, runner online e sem fechamento em curso | habilitado se sem turno | — |
| `closed` | — | — | — | se `delivery_id` |
| `discarded` | — | — | — | — |

Essas regras são as atuais de `IdeaHeader` e não mudam (FR-005).

## Transições de estado

Inalteradas: `refining → closed` (Fechar ideia → PRD → confirmar) e `refining → discarded` (Descartar,
com confirmação). O card reflete a transição quando a query da ideia é atualizada.
