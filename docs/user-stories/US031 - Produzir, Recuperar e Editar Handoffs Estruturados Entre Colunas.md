# US031 - Produzir, Recuperar e Editar Handoffs Estruturados Entre Colunas

## 1. Identificação e Enquadramento
- **ID:** US031
- **Épico / Domínio:** Quadros Kanban, Cards, Cadeias e Handoffs
- **Prioridade:** P1
- **Superfícies:** Interface Web (`LogViewer` → aba **Handoff** / `CardHandoff`), API REST (`GET .../handoffs`, `GET .../handoffs/{column_key}/{version}`, `POST .../handoffs`), MCP (`get_card_handoff`, `update_card_handoff`), Local Runner (`handoff.py`), WebSocket (`JOB_DISPATCH`, `AGENT_RUN_FINISHED`, `CARD_HANDOFF`)
- **Casos de Uso Relacionados:** [UC029](../use-cases/UC029%20-%20Gerenciar%20Handoffs%20Estruturados%20Entre%20Colunas%20do%20Card.md)

## 2. História de Usuário
> **Como** membro coordenando cadeias multi-colunas no Kanban,
> **Quero** que colunas produtoras gerem resumos estruturados versionados (`summary`, `decisions`, `pending`, `risks`) — com recuperação automática contra falhas de formatação e possibilidade de revisão humana — e que colunas consumidoras recebam esse contexto automaticamente,
> **Para que** todos os agentes da próxima etapa (como o `PR writer`, o Mapeador, o Corretor e o Juiz na Review) herdem, com as referências a arquivos, commits, PR, testes e lint, decisões e pendências reais sem perda do trabalho ou commits já feitos.

## 3. Contexto e Motivação
- Prompts longos ou mudanças de coluna fazem agentes perder contexto ou esquecer a tag `<handoff>`; recuperar em duas camadas (retomada `--resume` no Runner + normalização `Instructor`/`LiteLLM` no backend) evita retrabalho sem nunca inventar conteúdo (`specs/027-kanban-column-handoff`, `specs/034-structured-output-recovery`).

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Produção e consumo automáticos entre colunas
- **Dado** uma coluna com `handoff_produces = true` e uma coluna posterior no quadro com `handoff_consumes = true`,
- **Quando** o último agente da coluna produtora conclui emitindo um bloco `<handoff>` válido (e o card avança/entra na consumidora),
- **Então** o backend salva uma nova versão imutável em `card_handoffs` (`origin = "agent"`), emite `CARD_HANDOFF`, e no despacho da coluna consumidora entrega a versão mais recente da última outra coluna produtora a **todos** os passos da cadeia, com a seção **Referências** quando houver, gravando `consumed_handoff_id` em cada corrida.

### CA02 - Recuperação em duas camadas sem perder commits ou inventar dados
- **Dado** uma saída final do último passo sem `<handoff>` válido em coluna produtora,
- **Quando** o job termina no Runner,
- **Então** o Runner executa **Camada 1** (até 1 retomada `--resume` somente leitura sob `WorkspaceGuard`, marcando `handoff_retried`), e se persistir nulo preservando `commit_hash` e `pr_url`, o backend aciona **Camada 2** (`normalize_handoff_output` via `Instructor` + `LiteLLM`, `temperature=0`, até 2 retentativas, 30s), gravando `handoff_normalized` ou falhando o card explicitamente caso `unrecoverable`.

### CA03 - Inspeção histórica e nova versão humana manual (`origin = "human"`)
- **Dado** um card parado (não `running`) em coluna produtora ou consultado na aba **Handoff** / MCP (`get_card_handoff` / `update_card_handoff`),
- **Quando** o usuário cria uma versão editada via `POST /api/v1/cards/{id}/handoffs`,
- **Então** o backend cria a próxima versão incremental (`version + 1`) mantendo intactas todas as versões anteriores.

### CA04 - Precedência do veredito de erro sobre o handoff
- **Dado** o último agente de uma coluna produtora terminando com `<agent_status>{"status":"error","reason":"…"}</agent_status>`,
- **Quando** o job termina no Runner,
- **Então** o veredito de erro tem precedência sobre o `<handoff>`: a produção do handoff é descartada, não há retomada de handoff nem `handoff_unparsed`/"Invalid handoff", e o card falha com `last_error = reason` bloqueando o `auto_advance`.

## 5. Regras e Restrições de Negócio
- **RN01:** Versões em `card_handoffs` são estritamente imutáveis (append-only por `(card_id, column_key)`).
- **RN02:** Uma coluna consumidora nunca lê handoff produzido por ela própria; lê apenas a última versão da última outra coluna produtora do mesmo quadro, e a entrega a todos os agentes da cadeia, inclusive em Play e reinício de passo (exceto injeção automática de `merge_conflict`).
- **RN03:** Se a coluna `handoff_consumes = true` iniciar sem nenhum handoff prévio, o card falha imediatamente antes de entrar na fila de vagas ("Handoff indisponível"), inclusive em Play ou reinício de passo `N > 0`.
- **RN04:** Edições à mão e pelo MCP mantêm as referências da versão anterior e recusam `refs` enviado (`422 handoff_refs_read_only`).

## 6. Cenários de Borda e Segurança
- **CB01 - Edição manual durante execução (`409 card_running`) ou em coluna não produtora (`422 handoff_column_not_producer`):** Bloqueadas mantendo consistência.
- **CB02 - Saída bruta vazia:** Nenhuma camada inventa texto de handoff quando não há substância real na saída do agente.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Schema `<handoff>`, Camada 1 (`--resume` read-only), Camada 2 (`Instructor`+`LiteLLM`), preservação de PR/commit em falhas, histórico de versões e edição humana/MCP.
- **Referências no Código:** `backend/app/api/v1/cards.py`, `backend/app/services/handoffs.py`, `backend/app/services/structured_output.py`, `runner/agentic_runner/handoff.py`, `frontend/src/components/runs/CardHandoff.tsx`.
- **Specs e ADRs Associados:** `specs/027-kanban-column-handoff/spec.md`, `specs/027-kanban-column-handoff/adr-0017-kanban-column-handoff.md`, `specs/034-structured-output-recovery/spec.md`, `specs/034-structured-output-recovery/adr-0021-structured-output-recovery.md`, `specs/040-handoff-references/spec.md`, `specs/040-handoff-references/adr-0025-handoff-references.md`.
