# ADR: Estado do épico por repositório

## Contexto
O épico guarda uma feature branch, um PR e um estado de preparação (`epics.feature_branch`, `feature_pr_url`, `feature_pr_state`, `job_action`, `prepare_error`). O PRD pede preparação, PR e progresso por repositório afetado, com revisão antes de aprovar (RF-11, RF-13, RF-15).

## Decisão
- Tabela `epic_repositories`, única por (épico, vínculo): `prepare_status` (`pending`, `running`, `done`, `failed`), `prepare_action` (`prepare`, `update_adrs`), `prepare_error`, `prepared_revision`, `feature_pr_url`, `feature_pr_state`, `attempts`, `failures`.
- `epics.feature_branch` continua sendo o nome único da branch do épico. `feature_pr_url` e `feature_pr_state` migram para a linha do vínculo legado e saem de `epics`.
- A aprovação calcula os afetados (união dos repositórios das decisões ativas) e cria ou atualiza as linhas; o épico em planejamento expõe essa prévia.
- `EpicRead.repositories`, `EpicSummary.feature_prs` e `EpicProgress.by_repository`.

## Consequências
- O contrato de épico muda para clientes REST e MCP (`feature_pr_url` sai).
- Retentativa, progresso e métricas por repositório passam a ser consultas simples.

## Alternativas
- Mapa JSON em `epics`: sem atualização por linha nem consultas.
- Desmarcar repositórios na aprovação: o PRD pede revisão; mudar o escopo é revisar as decisões.