# ADR: Modelo de dados para escolha de ADRs no projeto e congelamento no épico

## Contexto
Hoje todo projeto grava arquivos de ADR em `project_repositories.adr_dir` ao preparar um épico aprovado. O PRD exige uma escolha booleana por projeto («Gravar ADRs nos repositórios»), ligada por padrão e retrocompatível (`RF-01`, `RF-02`, `RNF-01`), cujo valor vigente deve ser fixado na primeira aprovação de cada épico e mantido em todas as reaprovações (`RF-11`, `RF-12`). No código atual (`backend/app/services/epic_technical.py`), enviar decisões de um épico aprovado para revisão limpa `approved_at`, `approved_by_id` e `approved_revision` e volta `status` para `planning`, impedindo usar `approved_at IS NULL` como indicador confiável de primeira aprovação. Além disso, o modo desligado requer rastrear por repositório preparado o estado, o erro e o identificador do comentário único no PR (`RF-19`, `RF-22`).

## Decisão
- Adicionar `projects.write_adrs` (`BOOLEAN NOT NULL DEFAULT true`).
- Adicionar `epics.write_adrs` (`BOOLEAN NULL`): `NULL` enquanto o épico nunca foi aprovado; preenchido na primeira execução de `approve_epic` com `project.write_adrs` quando `epic.write_adrs IS NULL` e jamais limpo em revisões ou recomeços de conversa.
- Na migração `0064_optional_project_adrs`, preencher `epics.write_adrs = true` para todos os épicos que já tiveram aprovação ou preparação iniciada (`approved_at IS NOT NULL OR status != 'planning' OR feature_branch IS NOT NULL OR cards_generated_revision IS NOT NULL OR EXISTS (SELECT 1 FROM epic_repositories WHERE epic_id = epics.id)`), mantendo `NULL` nos épicos apenas em planejamento inicial.
- Adicionar em `epic_repositories` as colunas anuláveis `adr_comment_status` (`pending` | `running` | `published` | `failed`), `adr_comment_error` (`TEXT`), `adr_comment_id` (`BIGINT`) e `adr_comment_url` (`TEXT`).
- Manter `project_repositories.adr_dir` obrigatório e intocado quando `projects.write_adrs` é desligado.

## Consequências
- Projetos e épicos existentes mantêm exatamente o comportamento anterior sem ação manual.
- Épicos ainda não aprovados refletem alterações de `projects.write_adrs` até sua primeira aprovação; após ela, ficam imunes a mudanças posteriores nos dois sentidos, inclusive após rodadas de revisão técnica.
- O estado do comentário no PR fica isolado do `prepare_status` da branch/PR por repositório.

## Alternativas
- Inferir primeira aprovação por `approved_at IS NULL`: falha quando `submit_review` reabre revisão em épico já aprovado.
- Copiar `project.write_adrs` na criação do épico (`NOT NULL`): violaria `RF-12`, pois mudar a configuração do projeto não afetaria épicos em planejamento ainda não aprovados.
- Guardar estado dos comentários em JSON em `epics`: dificulta atualização atômica e consulta por repositório.