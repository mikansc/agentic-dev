# ADR-0001: Catálogo de agentes, execuções sem escrita e protocolo do runner v2

**Status**: Accepted | **Date**: 2026-10-23 (accepted 2026-10-24) | **Feature**: [002-agent-catalog](spec.md)

## Context

Os agentes são definidos inline nos pipelines e rodam no repositório local sem restrição de escrita. A resposta de cada agente só existe como stdout misturado com os logs. Com isso:

- o prompt de um agente fica duplicado entre fases e colunas;
- o repositório do desenvolvedor muda sem decisão explícita dele;
- não há registro da resposta de cada passo.

## Decision

1. **Schema**:
   - novas tabelas `agents` (escopo de projeto, `can_write` com padrão `false`, `version`), `pipeline_steps` (FK `RESTRICT` para `agents`, `chain_previous`) e `agent_runs`;
   - remove `column_configs.agents` e a tabela `stage_configs`;
   - os dados existentes passam para o modelo novo na migração `0002`, e os agentes de coluna recebem `can_write = true`.
2. **Protocolo runner ↔ cloud v2**:
   - `RUNNER_REGISTER.protocol_version` é obrigatório `>= 2`;
   - os dispatches trocam `agents` por `steps`, com o snapshot completo do agente;
   - novas mensagens `AGENT_RUN_STARTED`/`AGENT_RUN_FINISHED`;
   - runners com protocolo menor são recusados (close 4426).
3. **Execução sem escrita**: passos com `can_write = false` rodam com as ferramentas de edição bloqueadas no comando padrão e sob o `WorkspaceGuard`, que tira um snapshot do git (HEAD, índice e blobs dos caminhos alterados) e restaura o estado ao final. Toda execução de agente, de card ou de fase, fica serializada pelo lock do repositório.
4. **Coleta de resposta**: o comando padrão usa `--output-format stream-json`. A resposta final vem do evento `result`, e as skills chamadas vêm dos `tool_use` de `Skill`.

Os detalhes e as alternativas avaliadas estão em [research.md](research.md), seções R1–R9. Os contratos estão em [contracts/](contracts/).

## Consequences

- **Positivas**:
  - prompt editado em um lugar só;
  - o repositório só muda via agentes marcados como "pode gravar";
  - resposta, skills e avisos registrados por passo;
  - integridade garantida pelo banco.
- **Negativas**:
  - quem usa o runner precisa atualizá-lo junto com o backend;
  - jobs de fase e de card não rodam mais em paralelo no mesmo runner;
  - arquivos em caminhos ignorados pelo `.gitignore` não são protegidos pelo guard;
  - agentes com `command` personalizado ficam protegidos só pela restauração, sem prevenção.
- **Reversão**: o `downgrade` da `0002` reconstrói o JSON inline. O runner v1 volta a funcionar depois do downgrade do backend.

## Notas de implementação (2026-10-24)

- O comando padrão só adiciona `--disallowedTools "Edit,Write,NotebookEdit"`, pelo novo placeholder `{tool_flags}`. O `--permission-mode` não foi necessário (corrigido pelo [ADR-0002](../003-write-agent-permissions/adr-0002-write-agent-permissions.md), feature 003: agentes com escrita precisam dele).
- Um passo que referencia agente de fora do projeto é recusado com HTTP 422 no formato de `DomainError` do projeto: `{"detail", "code": "validation_error", "errors": [{"loc", "msg"}]}`. O `detail` em lista do FastAPI não é usado aqui.
- O runner passou a ler a saída dos agentes com limite de 16 MiB por linha. O stream-json põe a resposta inteira numa linha só, o que estourava o limite padrão de 64 KiB do asyncio.
