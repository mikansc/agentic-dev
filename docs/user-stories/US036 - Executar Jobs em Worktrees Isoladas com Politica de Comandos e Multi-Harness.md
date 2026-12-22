# US036 - Executar Jobs em Worktrees Isoladas com Política de Comandos e Multi-Harness

## 1. Identificação e Enquadramento
- **ID:** US036
- **Épico / Domínio:** Local Runner, Clones Locais e Execução Isolada
- **Prioridade:** P1
- **Superfícies:** Local Runner (`Executor`, `job_worktrees.py`, `discover_worktree.py`, `harnesses/`, `command_policy.py`, `workspace_guard.py`), WebSocket (`/ws/runners`: `JOB_DISPATCH`, `EPIC_DISPATCH`, `DISCOVER_DISPATCH`, `WORKTREE_SYNC`, `WORKTREE_RELEASE`)
- **Casos de Uso Relacionados:** [UC034](../use-cases/UC034%20-%20Executar%20Jobs%20em%20Worktrees%20Isoladas%20com%20Politica%20de%20Comandos%20e%20Multi-Harness.md)

## 2. História de Usuário
> **Como** operador de Local Runner executando múltiplos agentes de diferentes CLIs em paralelo,
> **Quero** que cada card, épico e conversa de Discover rode em sua própria git worktree isolada sem sujar meu clone principal, selecionando o adaptador de harness adequado (`claude`, `agy` ou comando fixo), aplicando política estrita de comandos e revertendo alterações de agentes somente leitura (`WorkspaceGuard`),
> **Para que** execuções paralelas sejam seguras, auditáveis, compatíveis entre CLIs e incapazes de violar o repositório ou meu checkout de trabalho.

## 3. Contexto e Motivação
- Rodar agentes diretamente no clone principal impede paralelismo e mistura trabalho do desenvolvedor com edições agênticas (`specs/028`, `specs/003`, `specs/032`, `specs/035`).
- O modelo de `CommandPolicy` + `WorkspaceGuard` + `HarnessAdapter` traduz regras declarativas únicas entre múltiplos CLIs sem confiar apenas no prompt (`adr-0001`, `adr-0002`, `adr-0020`, `adr-0022`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Execução isolada em worktrees com desanexação segura do clone
- **Dado** um job despachado para um Runner compatível com o clone válido e vaga disponível,
- **Quando** o `Executor` prepara o ambiente,
- **Então** cria ou reutiliza `<data-dir>/worktrees/<repository_id>/cards/<card_id>`, `.../epics/<epic_id>` (para `EPIC_DISPATCH` de `prepare`, `update_adrs` e `generate_cards`) ou, para turnos de Discover e Refinamento Técnico, o workspace multi-repositório `<data-dir>/workspaces/<project_id>/discover/` (pasta comum sem git com uma worktree destacada em `<folder>/` por repositório ativo, via `PlanningWorkspace`; a worktree legada `<data-dir>/worktrees/<id>/discover` é removida na primeira montagem), sem alterar o checkout do usuário em `<raiz>/<repo>`, compartilhando trava git pelo caminho do clone entre `repository_id`s distintos; se estiver limpo no mesmo branch, desanexa com aviso no log; se sujo no mesmo branch, falha sem corromper; executa `worktree_setup_command` (se nova/alterado, timeout 30 min) e libera com `WORKTREE_RELEASE`/`WORKTREE_SYNC` ao fim do ciclo (inclusive ao concluir o épico via card controlador em `production`). O layout `<data-dir>/workspaces/<project_id>/epics/<epic_id>/` já está preparado no construtor, ainda sem ligar a geração de cards.

### CA02 - Proteção estrita para agentes somente leitura (`can_write = false`)
- **Dado** um passo com `can_write = false` em execução via `ClaudeAdapter` ou `AgyAdapter`,
- **Quando** o agente tenta usar ferramentas de edição ou comandos mutáveis (`git push`, `gh api`, `rtk proxy`, etc.),
- **Então** `CommandPolicy` traduz regras padrão + `permissions.toml` para flags nativas do harness (bloqueando ferramentas/comandos restritos e emitindo warning `permission_denied`) e, ao final, `WorkspaceGuard` reverte qualquer modificação residual na worktree gerando warning `write_attempt` (no modo workspace, restaura cada worktree filha e remove arquivos criados pelo agente na pasta comum).

### CA03 - Roteamento e compatibilidade multi-harness e falha antecipada
- **Dado** passos com diferentes harnesses no catálogo (`claude`, `agy`) ou `agent.command` fixo (e possível `AGENTIC_AGENT_COMMAND` em `claude`),
- **Quando** o backend despacha ou o Runner executa,
- **Então** o backend verifica `required_harnesses` nos Runners online do usuário (falhando cedo se ausente), injeta `agent_env` em memória sem persistir/logar segredos (`redact_secrets`), valida e envia `--effort <nível>` logo após `--model` em `ClaudeAdapter`/`AgyAdapter` além de exportar `AGENTIC_AGENT_EFFORT` a todo processo de agente, usa `--setting-sources project,local` em escrita `claude` para ignorar hooks locais (`~/.claude`), falha passos `can_write = true` que violarem `write.deny` e trunca `previous_output` em 100k chars com aviso `chain_input_truncated`.

## 5. Regras e Restrições de Negócio
- **RN01:** Nenhum trabalho de agente ocorre diretamente dentro de `<raiz>/<repo>`.
- **RN02:** Passos com `agent.command` fixo rodam diretamente sem exigir binário de harness CLI; erros de sintaxe ou conflito em `permissions.toml` abortam a inicialização do Runner (código 2).
- **RN03:** `WorkspaceGuard` ignora arquivos listados em `.gitignore` ao verificar/restaurar sujeira da worktree.
- **RN04:** O campo `StepSpec.effort` (protocolo v12) é aditivo e validado contra `CLI_EFFORT_LEVELS` (`low`, `medium`, `high`, `xhigh`, `max`), recusando valores iniciados por `-` ou não suportados (`validate_effort`); runners `v9`–`v11` ignoram a chave e executam no padrão da CLI.
- **RN05:** Em cards do Kanban, só o `JOB_DISPATCH` leva `StepSpec.fallback` (protocolo v17); se a tentativa principal falhar por motivo elegível, o runner executa **uma única** tentativa com o modelo de fallback na mesma vaga, worktree e `job_id`. Runners v14/v15 não executam o fallback e o backend grava `fallback_info.status = "outdated_runner"` (ver UC034 FA04; `runner/tests/test_fallback.py`, `backend/tests/test_runner_harness_routing.py`).

## 6. Cenários de Borda e Segurança
- **CB01 - Clone ausente ou corrompido na hora do job:** Runner reporta `CLONE_MISSING` (`clone_missing`) devolvendo o item a `waiting_clone`. Em turnos multi-repositório, falha nomeando cada repositório cujo clone faltou ou falhou e reporta `CLONE_MISSING` por repositório.
- **CB02 - Vazamento de segredos em logs:** Variáveis temporárias de provedor (`ANTHROPIC_AUTH_TOKEN`, etc.) nunca são gravadas em banco nem aparecem em logs (`redact_secrets`).
- **CB03 - Prevenção de injeção de flags via `effort`:** `validate_effort` rejeita níveis desconhecidos ou iniciados com `-` antes de montar argumentos de linha de comando para `claude` ou `agy`.
- **CB04 - Exclusão de clone com workspace ativo:** Turno de Discover/Técnico ativo no workspace bloqueia `CLONE_DELETE` de cada clone de origem; ao excluir o clone, `CloneDeleter` remove também suas worktrees em `<data-dir>/workspaces/` sem checar pendências git nessas cópias somente leitura.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Isolamento de worktrees, política `read_only`/`write.deny` em `claude`/`agy`, `--effort` em `claude`/`agy` e variável `AGENTIC_AGENT_EFFORT`, `WorkspaceGuard` com `write_attempt`, `worktree_setup_command`, validação prévia de harness e limpeza `WORKTREE_RELEASE`.
- **Referências no Código:** `runner/agentic_runner/executor.py`, `runner/agentic_runner/job_worktrees.py`, `runner/agentic_runner/discover_worktree.py`, `runner/agentic_runner/deleter.py`, `runner/agentic_runner/tools/command_policy.py`, `runner/agentic_runner/tools/workspace_guard.py`, `runner/agentic_runner/harnesses/`, `backend/app/core/harnesses.py`, `runner/tests/test_fallback.py`.
- **Specs e ADRs Associados:** `specs/003-write-agent-permissions/adr-0002-write-agent-permissions.md`, `specs/028-runner-worktree-jobs/adr-0018-runner-job-worktrees.md`, `specs/032-runner-command-policy/adr-0020-runner-command-policy.md`, `specs/035-multi-cli-harnesses/adr-0022-multi-cli-harnesses.md`, `docs/adr/f075e931-D1-niveis-de-esforco-declarados-no-registry.md`, `docs/adr/f075e931-D7-esforco-no-contrato-de-despacho-e-protoc.md`, `docs/adr/f075e931-D10-aviso-de-esforco-ignorado-gerado-pela-pl.md`, `docs/adr/fefb9785-D6-remocao-de-ready-for-merge-e-polling-de.md`.
