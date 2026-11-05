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