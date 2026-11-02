# ADR-0019: Épicos substituem Entregas com fases; decisões técnicas aprovadas uma a uma; execução em feature branch

**Status**: Proposto | **Data**: 2026-11-02 | **Feature**: [029-epics-replace-deliveries](spec.md) | **Substitui**: [ADR-0005](../007-editable-delivery-phases/adr-0005-editable-delivery-phases.md) (fases editáveis), [ADR-0014](../023-phase-cards-autosave/adr-0014-phase-cards-autosave.md) (cards de fase) | **Relacionado**: [ADR-0012](../019-product-discover-flow/adr-0012-discover-sessions.md), [ADR-0018](../028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md)

## Contexto

As Entregas guiam a ideia por fases configuráveis, cada uma com conteúdo, pipeline e aprovação. Na prática a UI concentra tudo num stepper, duplica o acompanhamento do Kanban e exige um gate por fase. O Discover já produz o PRD e o Kanban já executa com agentes, handoff e vários quadros. Falta documentar as decisões de engenharia ligadas aos requisitos e levar o código de uma ideia à main por um caminho único. A constituição exige ADR para mudanças de esquema e de protocolo do runner.

## Decisão

1. **Modelo**: `deliveries` vira `epics` (rename, migração `0016`). Fases configuráveis, conteúdo por fase e pipelines por fase são removidos. Entregas existentes migram (Discovery → PRD; demais fases → texto técnico legado).
2. **Épico técnico**: conversa no modelo do Discover (`discover_ideas.kind = technical`, 1:1 com o épico). O fechamento gera um resumo e decisões versionadas (`tech_decisions`, `tech_decision_versions`, `tech_rounds`), cada uma ligada a requisitos numerados do PRD ou marcada como transversal.
3. **Gate por decisão**: cada decisão é Aprovada (padrão) ou Revisar. Um envio com revisões abre uma rodada de escopo reduzido no mesmo chat; um envio sem revisões aprova o épico. Revisar após aprovar invalida a aprovação sem tocar nos cards.
4. **Feature branch**: aprovar o épico despacha um job de épico no runner que cria `epic/<id8>-<slug>`, grava as ADRs aprovadas (escritas pelo runner, não por agente), faz push e abre um PR draft para a base. Um agente gera os cards no quadro escolhido, com refs a requisitos e decisões.
5. **Execução**: cards de épico executam a partir da feature branch; o PR do card aponta para ela; a coluna final faz merge automático (`merge_pull_request`), e conflito devolve o card à última coluna com agentes com pendência no handoff.
6. **Conclusão**: concluídos os cards, o runner marca o PR de feature como pronto com o relatório; o backend consulta o estado do PR via runner a cada 30 s; merge → épico concluído.
7. **Protocolo v7**: `EPIC_DISPATCH`/`EPIC_FINISHED` substituem `STAGE_*`; `JOB_FINISHED.error_code`; `DISCOVER_DISPATCH.conversation_kind`/`context`. Runners v6 são recusados.
8. **Constituição 2.0.0**: Princípio III reescrito para o ciclo do épico; Princípio II libera cards de épico em qualquer quadro e define execução/merge na feature branch.

## Consequências

- Dois gates humanos (PRD e épico) no lugar de um por fase; a revisão pesada de código fica no PR de feature.
- O GitHub passa a ser parte do fluxo do épico: sem `gh` autenticado com permissão de push/merge, a preparação falha (com retry) e o merge automático não acontece.
- A detecção de merge depende de um runner online; sem runner o épico fica em "Aguardando merge" até a próxima conexão.
- Cards paralelos do mesmo épico podem conflitar na feature branch; o retorno ao agente resolve, ao custo de reexecução.
- Todo runner precisa ser atualizado junto com o backend (v7). A migração descarta a estrutura de fases (o texto é preservado), sem downgrade de conteúdo.
