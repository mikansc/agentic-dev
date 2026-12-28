# ADR: Execução de «Publicar de novo» (`comment_adrs`) na fila de vagas com isolamento de status

## Contexto
Quando a publicação do comentário de ADRs falha na preparação ou reaprovação, o épico segue normalmente para `executing` (`RF-21`), mas a aba Tarefas deve exibir aviso por repositório com a ação «Publicar de novo» (`RF-22`, `RF-23`), a qual deve aguardar máquina do Runner, vaga e cópia local do repositório como as demais etapas de preparação (`RF-24`) sem travar o épico caso falhe novamente (`RNF-05`).

## Decisão
- Introduzir a ação de épico `comment_adrs` em `SLOT_ACTIONS`, reutilizando `epics.job_action`, `epics.job_repository_id`, `epics.job_queued_at` e `epics.waiting_clone_at`.
- Manter `epic.status` e `epic_repositories.prepare_status` inalterados durante todo o ciclo de `comment_adrs` (enfileiramento, execução, sucesso, falha remota, queda de Runner ou recusa de clone), atualizando exclusivamente `adr_comment_status`, `adr_comment_error`, `adr_comment_id` e `adr_comment_url`.
- Falhar cedo com mensagem orientativa se apenas Runners com protocolo `< 21` estiverem online no momento do despacho de `comment_adrs`; aguardar na fila quando nenhum Runner estiver online.
- Bloquear com `409 epic_state` disparos concorrentes no mesmo épico enquanto `epic.job_action` não for nulo.

## Consequências
- «Publicar de novo» herda integralmente fila FIFO de vagas, roteamento para máquinas do solicitante, confirmação de clone e streaming de logs (`EPIC_LOG`).
- Cards em andamento e conclusão do épico nunca são bloqueados por falha na republicação do comentário.
- Em projetos multi-repositório com mais de um aviso, a republicação manual ocorre um repositório por vez (ou todos em sequência via nova reaprovação).

## Alternativas
- Transicionar `epic.status` para `preparing`/`prepare_failed`: violaria `RF-21` e `RNF-05` ao bloquear o épico quando a republicação falhasse.
- Tabela de jobs separada para comentários: complexidade desproporcional em `slot_queue` e `waiting_clone`.