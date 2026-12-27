# Contract: Discover REST API

Base: `/api/v1`. Autenticação e checagem de acesso ao projeto seguem as rotas atuais. Erros de domínio usam o formato com código já existente, `{detail: <mensagem>, code, ...extra}` (campos extras como `repositories` ficam no mesmo nível de `code`); os `422` de validação do corpo vêm como `{detail: [...]}`, a lista de erros por campo, sem `code`.

## Tipos

```ts
type IdeaStatus = "awaiting" | "refining" | "closed" | "discarded";   // awaiting: registrada, sem agente nem conversa

interface IdeaSummary {
  id: string; project_id: string; title: string; status: IdeaStatus;
  created_at: string; updated_at: string;          // updated_at = última atividade
  epic_id: string | null;                  // o épico em que a ideia foi confirmada; nulo antes
  has_active_turn: boolean;
}

interface DiscoverOption { label: string; description: string; recommended?: boolean }
interface DiscoverQuestion { question: string; header: string; options: DiscoverOption[]; multiSelect: boolean }
interface DiscoverAnswer { index: number; selected: string[]; other?: string | null }

interface IdeaMessage {
  id: string; seq: number;
  author: "user" | "agent" | "system";
  kind: "text" | "questions" | "answers" | "error" | "prd_status" | "context";
  body: string | null;
  payload:
    | { questions: DiscoverQuestion[]; answered: boolean }                // kind=questions
    | { question_message_id: string; answers: DiscoverAnswer[] }          // kind=answers
    | { status: "generating" | "ready" | "failed" }                       // kind=prd_status
    | { files: { id: string; name: string; char_count: number }[];
        links: { id: string; url: string; title: string | null }[] }      // kind=context (author=system)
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
  context: IdeaContext;                    // vazio nas ideias anteriores; nunca traz o conteúdo dos arquivos
  retry_turn_id: string | null;            // o último turno quando falhou e pode ser tentado de novo (Tentar novamente)
}

interface RestartPreview {
  message_id: string;
  messages_count: number;                  // a resposta escolhida e tudo o que veio depois
  draft_discarded: boolean;                // o rascunho do PRD veio da parte descartada
  reopens_product: boolean;                // ideia já confirmada em épico em planejamento: o recomeço reabre o produto
  rounds_reverted: number[];               // só na conversa técnica
  decisions_reverted: string[];            // só na conversa técnica
}

interface IdeaContext {
  files: IdeaFile[];                       // na ordem em que foram anexados
  links: IdeaLink[];                       // na ordem em que foram adicionados
  limits: {
    files: { used: number; max: number };  // max 5
    chars: { used: number; max: number };  // max 200000
    links: { used: number; max: number };  // max 10
  };
}

interface IdeaFile {
  id: string; name: string;
  char_count: number;                      // code points do texto guardado (BOM removido)
  byte_size: number;                       // bytes UTF-8 do texto guardado
  created_by: { id: string; email: string; github_login: string | null } | null;
  created_at: string;
}

interface IdeaLink {
  id: string;
  url: string;                             // como foi digitado, sem os espaços das pontas
  title: string | null;                    // até 120 caracteres; em branco vira nulo
  description: string | null;              // até 300 caracteres; em branco vira nulo
  created_by: { id: string; email: string; github_login: string | null } | null;
  created_at: string;
}
```

## Endpoints

| Método e rota | Corpo | Resposta | Erros |
|---|---|---|---|
| `GET /projects/{pid}/ideas?status=&limit=&offset=` | | `{items: IdeaSummary[], next_offset}`, ordenado por `updated_at desc` | 404 |
| `POST /projects/{pid}/ideas` | `{text}` | `201 Idea` em `awaiting`, sem mensagens nem turno | 422 texto vazio ou longo demais; 403 `repo_access_denied`; 404 |
| `GET /ideas/{id}` | | `Idea` | 404 |
| `PATCH /ideas/{id}` | `{text, expected_revision}` | `200 Idea` com `initial_text` e `context_revision` novos (o `title` não muda); só em `awaiting` | 409 `idea_changed`, `idea_already_started`, `idea_not_refining`, `technical_conversation`; 422 texto vazio, longo demais ou `expected_revision` negativa; 404 |
| `POST /ideas/{id}/files` | `{files: [{name, content}]}` (1 a 20 itens; `name` até 1000 e `content` até 1 milhão de caracteres) | `200 {idea: Idea, rejected: [{name, code, message}]}`, sempre 200: os arquivos válidos entram e os recusados voltam em `rejected`, com o motivo | 409 `idea_already_started`, `idea_not_refining`, `technical_conversation`; 422 corpo fora do formato (lista vazia, mais de 20 itens, nome ou conteúdo grande demais, campo extra), sem repetir o conteúdo enviado; 404 |
| `PUT /ideas/{id}/title` | `{title, expected_title}` (cada um até 1000 caracteres no corpo) | `200 Idea` com o `title` normalizado; em `awaiting` e `refining` | 409 `technical_conversation`, `idea_not_refining`, `idea_title_changed` (corpo com `current_title`); 422 `idea_title_invalid`, ou corpo fora do formato (campo ausente ou extra, acima de 1000); 401; 403 (token só de leitura); 404 |
| `POST /ideas/{id}/links` | `{url, title?, description?}` | `201 Idea` com o link em `context.links`; só em `awaiting` | 409 `idea_already_started`, `idea_not_refining`, `technical_conversation`, `idea_context_limit`; 422 `link_invalid`, `link_duplicate`, ou corpo fora do formato (sem `url`, campo extra, `url` acima de 10000 ou título/descrição acima de 5000 caracteres); 404 |
| `DELETE /ideas/{id}/links/{link_id}` | | `200 Idea` sem o link; só em `awaiting` | 409 `idea_already_started`, `idea_not_refining`, `technical_conversation`; 404 ideia ou link inexistente (ou de outra ideia) |
| `GET /ideas/{id}/files/{file_id}` | | `200 IdeaFile & {content: string}`, em qualquer estágio da ideia, com o mesmo acesso de `GET /ideas/{id}` (só autenticação); é o único lugar de onde o conteúdo sai | 404 ideia ou arquivo inexistente, ou arquivo de outra ideia; 422 id malformado |
| `DELETE /ideas/{id}/files/{file_id}` | | `200 Idea` sem o arquivo (os limites voltam a contar sem ele); só em `awaiting`, sem `expected_revision` | 404 ideia ou arquivo (já excluído ou de outra ideia); 409 `idea_already_started`, `idea_not_refining`, `technical_conversation`; 422 id malformado |
| `POST /ideas/{id}/start` | `{expected_revision}` (inteiro ≥ 0, sem outros campos) | `202 Idea` em `refining`, com `started_at`, o texto como 1ª mensagem (`user`/`text`), a linha de contexto lido (`system`/`context`, só com contexto) e o turno de chat em andamento (`active_turn`), ou em `waiting_clone` quando nenhuma máquina de quem iniciou tem o clone; `context_revision` não muda | 403 `repo_access_denied` (com `repositories`); 409 `idea_changed`, `idea_already_started`, `idea_not_refining`, `technical_conversation`, `discover_agent_missing`, `runner_offline`, `runner_outdated`; 422 `expected_revision` ausente, negativa ou não inteira, ou campo extra; 401; 404 |
| `POST /ideas/{id}/messages` | `{text}` | `202 Idea` | 403 `repo_access_denied`; 409 `idea_not_started`, `idea_not_refining`, `turn_in_progress`, `questions_pending`, `runner_offline`, `runner_outdated`, `discover_agent_missing`; 422 |
| `POST /ideas/{id}/answers` | `{question_message_id, answers: DiscoverAnswer[]}` | `202 Idea` | 403 `repo_access_denied`; 409 (como acima, exceto `questions_pending`); 422 `answers_invalid` |
| `POST /ideas/{id}/messages/{mid}/retry` | | `202 Idea` (a última mensagem do usuário que falhou, num novo turno) | 403 `repo_access_denied`; 409 `idea_not_started`, `idea_not_refining`, `not_retryable` e os de turno e de prontidão (`turn_in_progress`, `questions_pending`, `discover_agent_missing`, `runner_offline`, `runner_outdated`); 404 ideia ou mensagem (ou de outra ideia) |
| `POST /ideas/{id}/turns/{tid}/retry` | | `202 Idea` (o último turno que falhou roda de novo, do mesmo tipo: `chat`, `close` ou `tech_close`; é o que **Tentar novamente** chama, a partir de `retry_turn_id`) | 403 `repo_access_denied`; 409 `idea_not_started`, `idea_not_refining`, `not_retryable` (não é o último turno, não falhou ou a mensagem que o disparou foi arquivada), `technical_conversation` (turno `close` de conversa técnica) e os de turno e de prontidão; 404 ideia ou turno (ou de outra ideia) |
| `GET /ideas/{id}/messages/{mid}/restart-preview` | | `200 RestartPreview`: o que o recomeço descartaria; nada é gravado | 409 `idea_not_started`, `idea_not_refining`, `epic_state`, `epic_archived`, `product_in_review` (épico fora de planejamento, arquivado ou com o produto em revisão), `turn_in_progress` (refinamento técnico do épico); 422 `message_not_restartable` (mensagem do usuário, de sistema ou de erro, já arquivada ou de outra ideia); 404 ideia ou mensagem |
| `POST /ideas/{id}/messages/{mid}/restart` | | `202 Idea`: a resposta do agente e tudo o que veio depois são arquivados (`archived_at`, nunca apagados) e o agente responde de novo à mensagem anterior | 403 `repo_access_denied`; os do `restart-preview`, mais `turn_in_progress` (turno em andamento na ideia), `discover_agent_missing`, `runner_offline` e `runner_outdated`, todos checados antes de arquivar qualquer coisa |
| `POST /ideas/{id}/turns/{tid}/cancel` | | `200 Idea` | 409 `turn_not_running`; 404 |
| `POST /ideas/{id}/close` | | `202 Idea` (turno `close` em andamento) | 403 `repo_access_denied`; 409 `idea_not_started`, `idea_not_refining`, `technical_conversation` e os de turno e de prontidão |
| `POST /ideas/{id}/confirm` | `{title, objective, prd}` | `201 {idea: Idea, epic_id}` | 409 `idea_not_started`, `idea_not_refining`, `turn_in_progress`, `no_draft`, `technical_conversation`; 422 (título vazio, PRD vazio) |
| `POST /ideas/{id}/discard` | | `200 Idea` (aceita `awaiting` e `refining`); descartar na espera não chama agente nem runner, e a ideia fica somente para leitura | 409 `idea_not_refining`, `turn_in_progress`, `epic_state` (ideia reaberta de um épico), `technical_conversation` |

Notas:

- `POST /projects/{pid}/ideas` só registra a ideia (`initial_text`, título e autor) em `awaiting`: não verifica agente nem runner, não cria mensagem nem turno e não despacha nada; só emite `DISCOVER_UPDATED`. Mantém a checagem de acesso ao repositório (`repo_access_denied`).
- `PATCH /ideas/{id}` edita o texto de uma ideia `awaiting` sob o lock da ideia: valida o texto (1 a 20 mil caracteres após strip), troca `initial_text`, não altera `title` (o título é independente do texto depois do registro), incrementa `context_revision`, atualiza `updated_at` e emite `DISCOVER_UPDATED`; não aciona agente nem runner e não exige acesso ao repositório, então qualquer usuário autenticado edita, mesmo quem não registrou a ideia. A ordem das guardas é: ideia de produto (uma conversa técnica responde `409 technical_conversation`), estágio (`refining` responde `409 idea_already_started`; `closed`/`discarded`, `409 idea_not_refining`), revisão (`expected_revision` diferente de `context_revision` responde `409 idea_changed` e registra o log `discover.idea_changed`) e, por fim, a escrita. Texto igual ao atual devolve `200` sem alterar nada. `context_revision` é incrementada por toda mudança do que a ideia diz antes de começar (o texto, os arquivos e os links do contexto); quem leu a ideia manda a revisão que viu e relê a ideia ao receber `idea_changed`.
- `PUT /ideas/{id}/title` ajusta o título de uma ideia `awaiting` ou `refining` sob o lock da ideia (`backend/app/api/v1/discover.py`, `update_idea_title`; `backend/app/services/discover.py`, `update_idea_title`). A ordem das verificações é: ideia de produto (`409 technical_conversation`, o título da conversa técnica vem do épico), situação (`closed` e `discarded` respondem `409 idea_not_refining`), validação do novo título (`422 idea_title_invalid`), ausência de mudança (título normalizado igual ao atual devolve `200` sem efeito, sem evento) e concorrência (`expected_title` diferente do título guardado responde `409 idea_title_changed` com `current_title` no corpo). `normalize_idea_title` troca cada sequência de quebras de linha e tabulações por um espaço e apara as pontas; vazio, acima de 120 caracteres (`IDEA_TITLE_MAX`) ou com outro caractere de controle é recusado inteiro, sem cortar. Só `title` e `updated_at` mudam (`context_revision`, mensagens, turnos, rascunho e épico ficam como estão), nada é despachado, não há exigência de Runner, agente ou acesso ao repositório, e a escrita emite `DISCOVER_UPDATED`. Qualquer usuário autenticado com escopo de escrita pode ajustar. Dois títulos iguais em ideias diferentes são aceitos. Os logs levam ideia, usuário e canal (`web` para sessão, `assistant` para token pessoal), nunca o título. Testes: `backend/tests/test_discover_api.py`, `test_rename_an_awaiting_idea_without_runner_agent_or_repository_access`, `test_rename_a_refining_idea_with_an_active_turn_leaves_the_conversation_alone`, `test_rename_a_finished_idea_is_refused`, `test_rename_a_technical_conversation_is_refused_with_its_own_message`, `test_rename_refuses_an_invalid_title_whole`, `test_rename_checks_for_no_change_before_the_conflict`, `test_rename_with_a_stale_expected_title_is_a_conflict_with_the_current_title`, `test_rename_compares_the_expected_title_exactly`. O MCP ajusta por `update_idea_title`.
- `POST /ideas/{id}/start` é o único gatilho do agente numa ideia `awaiting`: registrar, editar o texto, anexar e excluir arquivo, adicionar e remover link nunca chamam o orquestrador. A rota exige `require_dispatch_access` com a ação `discover.start_refinement` (`403 repo_access_denied`, nomeando os repositórios sem acesso, antes de qualquer escrita), e qualquer usuário autenticado com acesso inicia, mesmo quem não registrou a ideia. O serviço roda sob o lock da ideia e avalia, nesta ordem e sem escrever nada: ideia de produto (`409 technical_conversation`), estágio (`refining` e `closed` respondem `409 idea_already_started`; `discarded`, `409 idea_not_refining`), revisão (`expected_revision` diferente de `context_revision` responde `409 idea_changed` e registra `discover.idea_changed`, com a mesma guarda do `PATCH`) e a prontidão do Discover (`409 discover_agent_missing`, `runner_offline` ou `runner_outdated`, esta quando a ideia tem contexto e nenhum Runner de quem inicia fala o protocolo 18, ou o projeto tem mais de um repositório e o Runner não fala o protocolo 16; com os dois motivos vale a mensagem do contexto, "Atualize o Local Runner para usar o contexto da ideia"). Uma recusa deixa a ideia em `awaiting`, sem mensagem, turno nem alteração de `context_revision` ou `updated_at`. Passadas as guardas, a ideia vai a `refining` com `started_at` e `started_by_id`, o texto vira a primeira mensagem, uma ideia com arquivos ou links ganha logo depois (`seq` 2) uma única mensagem `system`/`context` (`turn_id` nulo) com o corpo `Contexto lido: 2 arquivos e 1 link` (partes zeradas omitidas; singular para 1) e o payload só de metadados, nunca o conteúdo dos arquivos (uma ideia sem contexto não ganha nenhuma, e um início recusado não grava nada), e o turno de chat é criado e despachado como o de `POST /ideas/{id}/messages`, no Runner de quem iniciou (`requested_by_id`); sem clone numa máquina dessa pessoa o turno fica `waiting_clone` e segue quando o clone fica pronto. O estágio, a mensagem e o turno são gravados na mesma transação, sob o lock: um segundo início (clique repetido ou concorrente) encontra a ideia em `refining` e responde `409 idea_already_started`, e quem perdeu relê a ideia em modo consulta. Se o envio ao Runner falhar depois do commit, o turno vai a `failed` pelo caminho de turno com falha e a ideia expõe `retry_turn_id` para **Tentar novamente** (`POST /ideas/{id}/turns/{turn_id}/retry`). Registra `discover.refinement_started` (`idea`, `user`). Depois do início toda escrita do texto e do contexto responde `409 idea_already_started`. Essa mensagem fica fora do transcript do agente (o autor `system` nunca entra nele) e continua no histórico depois de recomeço, reabertura do épico e nova tentativa de turno, que só arquivam a partir de uma resposta do agente ou mensagens de erro e de status do PRD; ideias iniciadas antes não a ganham. O contexto vai ao agente no campo `idea_context` do `DISCOVER_DISPATCH` (protocolo v18; ver `contracts/runner-protocol.md`) em todo turno da ideia, também em mensagens, respostas, nova tentativa, recomeço e fechamento; uma ideia sem contexto não exige Runner v18, e a conversa técnica nunca o recebe. O MCP inicia por `start_idea_refinement`, que exige `confirm=true` e repassa esta rota.
- `POST /ideas/{id}/files` anexa arquivos Markdown como contexto de uma ideia `awaiting`, sob o lock da ideia. Guardas, nesta ordem: ideia de produto (`409 technical_conversation`), estágio (`refining` e `closed` respondem `409 idea_already_started`; `discarded`, `409 idea_not_refining`). Cada arquivo é validado sozinho, na ordem do lote, e recusado pelo primeiro motivo que se aplica: `file_format` (extensão diferente de `.md`/`.markdown`, sem diferenciar maiúsculas, nome com mais de 255 caracteres, ou nome com caractere de controle, inclusive tab e LF, DEL, C1 ou surrogate isolado; um surrogate isolado no nome ecoa como U+FFFD na recusa, e no JSON do corpo ele já para no `422` do payload), `file_empty` (só espaço em branco `[ \t\n\r\f]*`, depois do BOM), `file_unreadable` (caractere de controle fora de tab, LF, FF e CR, DEL, C1 ou surrogate isolado), `file_duplicate` (mesmo nome, sem diferenciar maiúsculas, via `casefold`, entre os anexados e os aceitos antes no lote) e `idea_context_limit` (a ideia já tem 5 arquivos, ou o arquivo não cabe nos 200 mil caracteres do contexto; a mensagem diz quanto ainda cabe). O BOM inicial é removido antes de contar e guardar; os caracteres são contados em code points. Os arquivos aceitos do lote contam para os limites dos seguintes. Há um único `bump_revision` e um único `DISCOVER_UPDATED` por requisição, e só quando algum arquivo entrou; sem nenhum aceito nada muda (a ideia volta como estava). Cada recusa registra o log `discover.context_rejected` (`idea`, `kind=file`, `code`), sem nome nem conteúdo. Qualquer usuário autenticado anexa. O MCP anexa por `add_idea_files`, que repassa o lote e devolve a ideia e os recusados.
- `GET /ideas/{id}/files/{file_id}` devolve o arquivo com o conteúdo: carrega a ideia (`404` se não existe) e lê o arquivo pelo par `(idea_id, file_id)`, de modo que um arquivo de outra ideia é `404`. Não depende do estágio, não consulta o GitHub e não grava nome nem conteúdo em log.
- `DELETE /ideas/{id}/files/{file_id}` roda sob o lock da ideia e tem as mesmas guardas de estágio do `POST`, nesta ordem: ideia (`404`), produto (`409 technical_conversation`), estágio (`refining` e `closed` respondem `409 idea_already_started`; `discarded`, `409 idea_not_refining`) e só então o arquivo (`404` se já foi excluído). Por isso uma ideia iniciada responde `409` mesmo para um id de arquivo que não existe. Exclui com um `DELETE` por `(idea_id, file_id)` e faz um `bump_revision`, `touch` e um `DISCOVER_UPDATED`; registra `discover.context_file_deleted` (`idea`, `file`), sem nome nem conteúdo. Qualquer usuário autenticado exclui.
- `POST /ideas/{id}/links` adiciona um link de referência a uma ideia `awaiting`, sob o lock da ideia, e `DELETE /ideas/{id}/links/{link_id}` o remove; ambos respondem com a ideia, incrementam `context_revision` uma vez, atualizam `updated_at` e emitem `DISCOVER_UPDATED`, e qualquer usuário autenticado pode usá-los (inclusive para remover o link de outra pessoa). Guardas, nesta ordem: ideia de produto (`409 technical_conversation`), estágio (`refining` e `closed` respondem `409 idea_already_started`; `discarded`, `409 idea_not_refining`). No `POST`, o endereço é cortado nas pontas e avaliado em ordem: `422 link_invalid` (vazio; com espaço ou caractere de controle; esquema diferente de `http`/`https` ou sem servidor ou com porta inválida; com usuário ou senha antes do servidor, como `https://usuario:senha@servidor`, para não expor credenciais a todos do projeto; acima de 2048 caracteres ou 2048 bytes UTF-8, tanto o endereço quanto a chave; título acima de 120 ou descrição acima de 300 caracteres, ou com caractere de controle), `422 link_duplicate` (mesma `url_key` entre os links da ideia: esquema e servidor em minúsculas, o restante intacto) e `409 idea_context_limit` (a ideia já tem 10 links). Título ou descrição em branco são guardados como nulos. O produto nunca acessa o endereço (sem DNS nem requisição), então endereços de sistemas internos são aceitos. Cada recusa de validação registra o log `discover.context_rejected` (`idea`, `kind=link`, `code`), sem o endereço, o título nem a descrição. Não há rota para editar um link. O MCP adiciona e remove por `add_idea_link` e `delete_idea_link`.
- `IdeaRead.context` traz só os metadados dos arquivos, os links e o uso dos limites: `GET /ideas/{id}` não lê a coluna `content` (deferida com `raiseload`).
- Nas demais ações de conversa (mensagens, respostas, reenvio, nova tentativa, recomeço, fechar, confirmar), uma ideia `awaiting` responde `409 idea_not_started` ("Inicie o refinamento para conversar com o agente"), sem despachar nada, antes das guardas de turno e de prontidão. Antes dela vêm só: o `404` da ideia; o `403 repo_access_denied` no handler das rotas que despacham (mensagens, respostas, reenvio, nova tentativa, recomeço e fechar; `confirm` não exige acesso ao repositório); o `404` da mensagem no reenvio e do turno na nova tentativa; e o `409 technical_conversation` em fechar e confirmar. A ação que inicia o refinamento é `POST /ideas/{id}/start`; descartar (`POST /ideas/{id}/discard`) é a outra saída da espera e não aciona o agente.
- Reenvio (`messages/{mid}/retry`), nova tentativa de turno (`turns/{tid}/retry`) e recomeço (`restart`) rodam sob o lock da ideia e passam pela mesma prontidão de qualquer turno: agente (`discover_agent_missing`), Runner online (`runner_offline`) e protocolo (`runner_outdated` quando a ideia tem contexto e nenhum Runner de quem aciona fala o protocolo 18, ou o projeto tem mais de um repositório e o Runner não fala o protocolo 16). O turno novo vai ao Runner de quem acionou; na nova tentativa de turno, ao de quem disparou o turno original, ou de quem registrou a ideia nos turnos antigos sem esse dado. O contexto continua indo no `idea_context` em todos eles. Uma recusa não altera a ideia; no recomeço, nenhuma mensagem é arquivada. A linha de contexto lido (`system`/`context`) não é arquivada por nenhum deles: o recomeço só arquiva da resposta escolhida em diante, e a mensagem de contexto vem antes da primeira resposta do agente.
- `GET /ideas/{id}/messages/{mid}/restart-preview` não exige acesso ao repositório (só leitura), e `RestartPreview` traz `messages_count`, `draft_discarded`, `reopens_product`, `rounds_reverted` e `decisions_reverted`. O recomeço de uma ideia de produto já confirmada num épico em planejamento a reabre (`refining`) e põe o produto do épico em revisão.
- Ideias existentes (`refining`, `closed`, `discarded`) não são migradas: mantêm status e histórico, com `started_at` nulo.
- `confirm` usa os valores do corpo, que são os editados na revisão, e não o rascunho. O rascunho só pré-preenche a tela.
- Toda escrita bem-sucedida emite `DISCOVER_UPDATED {idea_id}` no WS de clientes do projeto. `confirm` também emite `EPIC_UPDATED` do épico criado ou reconfirmado e, quando o épico tem card controlador, o `CARD_UPDATED` desse card.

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
