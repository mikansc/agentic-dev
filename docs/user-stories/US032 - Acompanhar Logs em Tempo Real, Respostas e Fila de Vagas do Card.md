# US032 - Acompanhar Logs em Tempo Real, Respostas e Fila de Vagas do Card

## 1. Identificação e Enquadramento
- **ID:** US032
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`LogViewer` → abas **Respostas** e **Logs**, `Terminal`, `StatusBadge`), API REST (`GET /api/v1/cards/{card_id}/logs`, `GET /api/v1/cards/{card_id}/runs`, `GET /api/v1/cards/{card_id}/chain`, `GET /api/v1/projects/{project_id}/slot-queue`), MCP (`get_card_logs`, `list_card_runs`, `get_card_chain`), WebSocket (`/ws/clients?project_id=...`)
- **Casos de Uso Relacionados:** [UC030](../use-cases/UC030%20-%20Acompanhar%20Logs,%20Respostas%20e%20Fila%20de%20Vagas%20do%20Card.md)

## 2. História de Usuário
> **Como** membro monitorando execuções no Kanban,
> **Quero** acompanhar streaming ao vivo e histórico de logs de saída (`stdout`, `stderr`, `system`), inspecionar respostas finais com avisos de segurança e métricas de consumo por passo e visualizar a posição exata do card na fila de vagas (`max_parallel`),
> **Para que** eu entenda o que cada agente está fazendo ou por que um card aguarda vaga sem precisar acessar diretamente o terminal da máquina Runner.

## 3. Contexto e Motivação
- Como os agentes rodam em máquinas locais dos desenvolvedores via conexão reversa, o plano de controle precisa prover terminal em tempo real sem duplicidade de linhas, diagnóstico de `write_attempt`/`permission_denied` e transparência da fila compartilhada (`specs/001`, `specs/003`, `specs/028`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Logs ao vivo concatenados ao histórico sem duplicação
- **Dado** um usuário abrindo `LogViewer` (inclusive via deep link `?card=<chave>` ou `?board=PREFIX&card=<chave>` resolvido por `CardDrawer` em `frontend/src/components/layout/CardDrawer.tsx:30-80` e `ProjectLayout` em `frontend/src/components/layout/ProjectLayout.tsx:43-64`) na aba **Logs**,
- **Quando** o componente busca até 2000 últimas linhas persistidas (`GET /cards/{id}/logs`, ordenadas por `(created_at, seq)`) e recebe chunks `LOG_STREAM` via `/ws/clients`,
- **Então** o estado em memória é sincronizado evitando linhas duplicadas entre histórico e stream ao vivo.

### CA02 - Inspeção estruturada de `CardRuns` e `CardChain`
- **Dado** a aba **Respostas** e a faixa superior `CardChain`,
- **Quando** carrega `GET /cards/{id}/runs` e `GET /cards/{id}/chain` (ou via MCP `list_card_runs` / `get_card_chain` por UUID ou chave `PREFIX-N`),
- **Então** exibe cada passo com `agent_snapshot` (nome, badge de `effort` quando configurado, versão, quadro), resposta em Markdown, skills usadas, avisos (`write_attempt`, `permission_denied`, `handoff_retried`, `handoff_normalized`, `chain_input_truncated`, `effort_ignored`) e tokens/custo linkáveis à chamada individual.

### CA03 - Posição FIFO visível quando aguardando vaga (`waiting_slot`)
- **Dado** múltiplos jobs ativos atingindo `max_parallel` do Runner para aquele projeto,
- **Quando** um card entra em `status = "waiting_slot"`,
- **Então** `GET .../slot-queue` e eventos `SLOT_QUEUE` atualizam em tempo real no card sua posição exata na fila única do projeto (`Aguardando vaga (Nº)`).

### CA04 - Visibilidade do veredito (`outcome` / `outcome_reason`) nas execuções
- **Dado** a aba **Respostas** (`GET /cards/{id}/runs`) ou a faixa `CardChain` (`GET /cards/{id}/chain`, cada passo em `latest_run`),
- **Quando** o agente termina com um veredito (`<agent_status>`),
- **Então** cada execução exibe `outcome` (`success`, `error` ou `null`) e `outcome_reason` (o motivo do veredito de erro), com execuções puladas e as anteriores à migração `0039` marcadas como `outcome = null`.

## 5. Regras e Restrições de Negócio
- **RN01:** Mudanças de estado no orquestrador são sempre comitadas antes do broadcast WebSocket correspondente.
- **RN02:** A fila `slot-queue` segue ordem FIFO (`queued_at`) unificada por usuário/projeto entre todos os quadros e jobs de preparação de épicos (`prepare`, `update_adrs`, `generate_cards`).
- **RN03:** Um passo que acionou o modelo de fallback mostra na aba **Respostas** o aviso de fallback e a seção **Tentativa principal (falhou)**, cujos logs só são buscados ao abrir (`GET /cards/{card_id}/runs/{run_id}/fallback-logs`, `404 not_found` sem logs); via MCP, `list_card_runs` e `get_card_chain` trazem o resumo compacto `fallback` (`null` sem fallback), sem uso nem logs do principal.

## 6. Cenários de Borda e Segurança
- **CB01 - Exclusão concorrente do card (`CARD_DELETED`) ou chave inexistente (`404`):** Se outro usuário excluir o card com `LogViewer` aberto, o modal fecha automaticamente e limpa `card` da URL (`frontend/src/components/layout/ProjectLayout.tsx:50-55`). Se `?card=<chave>` apontar para chave inexistente ou de outro projeto, `CardDrawer` (`frontend/src/components/layout/CardDrawer.tsx:63-71`, `retry: false`) exibe o toast `"Card não encontrado"` e remove apenas `card` com `replace`; outros erros exibem o toast e mantêm `card` (`frontend/src/components/layout/CardDrawer.test.tsx`).
- **CB02 - Queda temporária de `/ws/clients`:** `OperationsStrip` indica `Reconectando…` e ressincroniza ao reconectar.
- **CB03 - Passo com `effort` despachado a runner `< v12`:** A plataforma grava `RunWarning` `effort_ignored` já no `AgentRun` pendente (preservado após `AGENT_RUN_FINISHED`) e persiste uma linha `LogStream.SYSTEM` em `AgentRunLog` (`"O runner desta máquina não suporta esforço; a etapa executou com o padrão da CLI."`), além do evento `CARD_LOG`.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Merge sem duplicatas de logs persistidos + `LOG_STREAM`, cards de runs com warnings/snapshot (incluindo `effort` e `effort_ignored`)/uso, fila FIFO com `SLOT_QUEUE` e tools MCP equivalentes.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/api/v1/projects.py`, `backend/app/api/websocket.py`, `frontend/src/components/layout/ProjectLayout.tsx`, `frontend/src/components/layout/CardDrawer.tsx`, `frontend/src/components/terminal/LogViewer.tsx`, `frontend/src/components/runs/AgentRunList.tsx`, `frontend/src/hooks/logStore.ts`, `frontend/src/hooks/useSlotQueue.ts`, `frontend/src/services/api.ts`, `frontend/src/components/layout/CardDrawer.test.tsx`, `frontend/src/components/terminal/LogViewer.test.tsx`, `mcp-server/agentic_mcp/tools/read.py`, `backend/tests/test_card_fallback.py`.
- **Specs e ADRs Associados:** `specs/001-core-platform/spec.md`, `specs/028-runner-worktree-jobs/spec.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`.
