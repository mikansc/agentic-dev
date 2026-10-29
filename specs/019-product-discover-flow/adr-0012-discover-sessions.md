# ADR-0012: Sessões de Discover conversacionais no runner

**Status**: Aceito | **Data**: 2026-10-29 | **Feature**: 019-product-discover-flow

## Contexto

Hoje o runner só executa agentes **one-shot**. São dois tipos de job:

- `JOB_DISPATCH`, para cards;
- `STAGE_DISPATCH`, para fases.

Os dois serializam pelo mesmo `_repo_lock`, no checkout principal. Não há sessão nem retomada, e ninguém pode responder a perguntas do agente.

A feature 019 pede um chat de refinamento de ideias: conversa em vários turnos, perguntas estruturadas, interrupção, retomada em outro dia ou máquina, e fechamento em PRD e Entrega. Tudo isso executado no runner local.

A constituição exige ADR para mudanças de esquema e de protocolo do runner.

## Decisão

1. **Esquema** (migração `0010_discover`):
   - tabelas `discover_ideas`, `discover_messages` e `discover_turns`;
   - `PipelineScope.discover`;
   - semente do agente "Discover" e do passo `discover` em todos os projetos.

   Turnos de discover não usam `AgentRun`.
2. **Protocolo v4**:
   - `DISCOVER_DISPATCH` (cloud→runner) e `DISCOVER_FINISHED` (runner→cloud);
   - `LOG_STREAM.idea_id`;
   - `JOB_CANCEL.task_id` opcional.

   Runners v3 são recusados com close 4426.
3. **Sessão**: cada turno roda `claude -p --resume <session_id>`. O `session_id` vem do evento `system/init` e é guardado na ideia. Se a sessão local não existir, o runner refaz o turno uma vez com o transcript enviado pelo cloud.
4. **Isolamento**: o discover roda numa git worktree dedicada por projeto, em checkout destacado do branch padrão.
   - É atualizada antes do turno, salvo quando outro turno de discover está ativo.
   - Fica fora do `_repo_lock`.
   - O agente é somente leitura, sob o `WorkspaceGuard`.
5. **Perguntas estruturadas**: contrato de envelope JSON no prompt do agente, interpretado e validado no backend. Respostas fora do contrato viram texto.

## Consequências

- **Atualização do runner.** Os runners instalados precisam ser atualizados para conectar.
- **Disco local.** O runner passa a manter uma worktree por projeto no diretório de dados e depende de `git worktree`.
- **Sessões do CLI.** As sessões ficam no disco do usuário, indexadas pelo caminho da worktree. Trocar de máquina dispara o fallback por transcript, e a conversa continua coerente, sem o contexto de leitura de código acumulado.
- **Paralelismo.** Turnos de discover rodam em paralelo com cards e fases do mesmo projeto. O ponto de contenção é só `git fetch`, cuja falha é tolerada.
- **Princípio I intacto.** O cloud só envia pela conexão aberta pelo runner e nunca lê o disco do usuário.
- **Princípio III intacto.** A Entrega nasce na primeira fase em rascunho e segue o fluxo normal de aprovação.

## Alternativas rejeitadas

- **Reenviar o transcript a cada turno, sem resume:** custo e latência crescentes, e perda do contexto de leitura de código.
- **Processo `claude` interativo vivo:** frágil a reconexão e reinício do runner.
- **Usar o checkout principal com `_repo_lock`:** turnos esperariam cards longos.
- **Reaproveitar `STAGE_DISPATCH` ou `AgentRun`:** campos e restrições fictícios, além de ramos condicionais no fluxo de fases.
- **Tool MCP para perguntas:** depende de o agente encerrar o turno depois da chamada.
