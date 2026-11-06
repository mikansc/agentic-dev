# ADR: Triagem de grupos de chamadas (decisão atual)

## Contexto
O usuário precisa registrar o que decidiu para cada grupo etapa + agente (`script`, `modelo menor`, `cache`, `manter`) e saber quando o agente mudou depois. O grupo não tem tabela própria: é uma agregação das chamadas.

## Decisão
Criar `usage_triages`, com uma linha por grupo e chave composta pela etapa em texto e pela identidade do agente (`agent_id`, ou `agent_name` se o agente foi excluído, por índices únicos parciais). Salvar faz upsert da decisão atual, com autor, data e `agent_version`. O aviso de mudança compara essa versão com a da chamada mais recente do grupo. Qualquer usuário logado pode escrever.

## Consequências
- A triagem sobrevive à nova versão do agente e à exclusão do agente.
- Não há histórico das decisões.
- Mudar a chave da coluna separa o grupo, e a triagem fica no grupo antigo.
- A exclusão do projeto apaga as triagens.

## Alternativas
- Decisão gravada em cada chamada: perde o vínculo ao grupo.
- Tabela de histórico de decisões: fora de escopo.
- Restringir a edição a administradores: contraria a decisão do PRD de seguir o acesso de edição dos projetos.

## Adendo: contrato do PUT e do aviso de mudança (card 1095a715)

- `PUT /projects/{id}/agent-call-groups/triage` recebe `stage_kind`, `stage_key`, `agent_id` (ausente se o agente foi excluído), `agent_name`, `decision` e `note`. Qualquer usuário logado salva; o autor vem da sessão.
- `decision` aceita `script`, `smaller_model`, `cache`, `keep` e `none`. `none` ("sem decisão") não é persistido: remove a linha da triagem, e o grupo volta a aparecer sem decisão.
- A nota é opcional e limitada a 280 caracteres (coluna `usage_triages.note`, migração 0022, pois a 0020 não a trazia).
- O grupo precisa ter chamadas no projeto, senão a resposta é 404. A `agent_version` gravada é a da chamada mais recente do grupo no momento de salvar.
- `GET /projects/{id}/agent-call-groups` devolve `triage` (decisão atual, autor, data, `agent_version`) e `agent_changed`, que compara a `agent_version` da decisão com a da chamada mais recente do grupo, sem filtro de período. Se uma das versões é desconhecida (chamadas antigas, `NULL`), `agent_changed` é falso.
- Salvar de novo, mesmo com a mesma decisão, regrava a versão e apaga o aviso.
