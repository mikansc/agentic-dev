# Contract: Discover REST API

Base: `/api/v1`. Autenticação e checagem de acesso ao projeto seguem as rotas atuais. Erros usam o formato de erro com código já existente (`{detail: {code, message}}`).

## Tipos

```ts
type IdeaStatus = "awaiting" | "refining" | "closed" | "discarded";   // awaiting: registrada, sem agente nem conversa

interface IdeaSummary {
  id: string; project_id: string; title: string; status: IdeaStatus;
  created_at: string; updated_at: string;          // updated_at = última atividade
  delivery_id: string | null;
  has_active_turn: boolean;
}

interface DiscoverOption { label: string; description: string; recommended?: boolean }
interface DiscoverQuestion { question: string; header: string; options: DiscoverOption[]; multiSelect: boolean }
interface DiscoverAnswer { index: number; selected: string[]; other?: string | null }

interface IdeaMessage {
  id: string; seq: number;
  author: "user" | "agent" | "system";
  kind: "text" | "questions" | "answers" | "error" | "prd_status";
  body: string | null;
  payload:
    | { questions: DiscoverQuestion[]; answered: boolean }                // kind=questions
    | { question_message_id: string; answers: DiscoverAnswer[] }          // kind=answers
    | { status: "generating" | "ready" | "failed" }                       // kind=prd_status
    | null;
  state: "normal" | "interrupted" | "failed";
  turn_id: string | null;
  created_at: string;
}

interface IdeaTurn {
  id: string; kind: "chat" | "close";
  status: "running" | "succeeded" | "failed" | "cancelled";
  agent_name: string | null; started_at: string; finished_at: string | null;
}

interface Idea extends IdeaSummary {
  initial_text: string;
  messages: IdeaMessage[];                 // ordenadas por seq
  active_turn: IdeaTurn | null;
  draft: { title: string; objective: string; prd: string; drafted_at: string } | null;
  closed_at: string | null; discarded_at: string | null;
  started_at: string | null;               // nulo até o início do refinamento (e nas ideias anteriores ao fluxo em dois passos)
  context_revision: number;                // 0 por padrão
}
```

## Endpoints

| Método e rota | Corpo | Resposta | Erros |
|---|---|---|---|
| `GET /projects/{pid}/ideas?status=&limit=&offset=` | | `{items: IdeaSummary[], next_offset}`, ordenado por `updated_at desc` | 404 |
| `POST /projects/{pid}/ideas` | `{text}` | `201 Idea` em `awaiting`, sem mensagens nem turno | 422 texto vazio ou longo demais; 403 `repo_access_denied`; 404 |
| `GET /ideas/{id}` | | `Idea` | 404 |
| `PATCH /ideas/{id}` | `{text, expected_revision}` | `200 Idea` com `initial_text`, `title` e `context_revision` novos; só em `awaiting` | 409 `idea_changed`, `idea_already_started`, `idea_not_refining`, `technical_conversation`; 422 texto vazio, longo demais ou `expected_revision` negativa; 404 |
| `POST /ideas/{id}/messages` | `{text}` | `202 Idea` | 409 `idea_not_started`, `idea_not_refining`, `turn_in_progress`, `questions_pending`, `runner_offline`, `discover_agent_missing`; 422 |
| `POST /ideas/{id}/answers` | `{question_message_id, answers: DiscoverAnswer[]}` | `202 Idea` | 409 (como acima, exceto `questions_pending`); 422 `answers_invalid` |
| `POST /ideas/{id}/messages/{mid}/retry` | | `202 Idea` | 409 `not_retryable` e os de turno |
| `POST /ideas/{id}/turns/{tid}/cancel` | | `200 Idea` | 409 `turn_not_running` |
| `POST /ideas/{id}/close` | | `202 Idea` (turno `close` em andamento) | 409 de turno |
| `POST /ideas/{id}/confirm` | `{title, objective, prd}` | `201 {idea: Idea, delivery_id}` | 409 `idea_not_refining`, `turn_in_progress`, `no_draft`; 422 (título vazio, PRD vazio) |
| `POST /ideas/{id}/discard` | | `200 Idea` (aceita `awaiting` e `refining`) | 409 `idea_not_refining`, `turn_in_progress` |

Notas:

- `POST /projects/{pid}/ideas` só registra a ideia (`initial_text`, título e autor) em `awaiting`: não verifica agente nem runner, não cria mensagem nem turno e não despacha nada; só emite `DISCOVER_UPDATED`. Mantém a checagem de acesso ao repositório (`repo_access_denied`).
- `PATCH /ideas/{id}` edita o texto de uma ideia `awaiting` sob o lock da ideia: valida o texto (1 a 20 mil caracteres após strip), troca `initial_text`, recalcula `title`, incrementa `context_revision`, atualiza `updated_at` e emite `DISCOVER_UPDATED`; não aciona agente nem runner e não exige acesso ao repositório, então qualquer usuário autenticado edita, mesmo quem não registrou a ideia. A ordem das guardas é: ideia de produto (uma conversa técnica responde `409 technical_conversation`), estágio (`refining` responde `409 idea_already_started`; `closed`/`discarded`, `409 idea_not_refining`), revisão (`expected_revision` diferente de `context_revision` responde `409 idea_changed` e registra o log `discover.idea_changed`) e, por fim, a escrita. Texto igual ao atual devolve `200` sem alterar nada. `context_revision` é incrementada por toda mudança do que a ideia diz antes de começar (hoje, o texto); quem leu a ideia manda a revisão que viu e relê a ideia ao receber `idea_changed`.
- Nas demais ações de conversa (mensagens, respostas, reenvio, recomeço, fechar, confirmar), uma ideia `awaiting` responde `409 idea_not_started` ("Inicie o refinamento para conversar com o agente"). Esta versão não traz a ação que inicia o refinamento.
- Ideias existentes (`refining`, `closed`, `discarded`) não são migradas: mantêm status e histórico, com `started_at` nulo.
- `confirm` usa os valores do corpo, que são os editados na revisão, e não o rascunho. O rascunho só pré-preenche a tela.
- Toda escrita bem-sucedida emite `DISCOVER_UPDATED {idea_id}` no WS de clientes do projeto. `confirm` também emite `DELIVERY_UPDATED`.

## Pipelines (alteração)

`GET /projects/{pid}/pipeline` e `PUT /projects/{pid}/pipeline` passam a incluir:

```json
{ "phases": {...}, "columns": {...}, "discover": [ { "agent_id": "…" } ] }
```

- `discover` tem no máximo um item.
- No `PUT`, se o campo for omitido, nada muda. Se vier `[]`, o vínculo é removido.
- Erros `422`:
  - `discover_agent_can_write`: o agente tem `can_write`;
  - `discover_agent_custom_command`: o agente tem `command`;
  - `discover_too_many_steps`: mais de um item.

## Deliveries (alteração)

`DeliveryRead` ganha `source_idea_id: string | null`.
