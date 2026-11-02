# Quickstart — validação da 028

## Pré-requisitos

- Backend e frontend rodando (README do repositório) e migração aplicada:

  ```bash
  cd backend && uv run alembic upgrade head
  ```

- Um projeto com dois quadros (o padrão e um segundo, feature 026) e agentes nas colunas **Doing** e **Review** de cada um, além de uma fase de entrega com agentes. Para ver a concorrência, um agente de comando simples ajuda: `command: "sleep 20 && date >> out.txt"`, `can_write: true`.
- Num dos quadros, **Doing** produz handoff e **Review** consome (feature 027).
- Runner v6:

  ```bash
  cd runner && uv sync && uv run agentic-runner start -t <token> -r <clone>
  ```

## Testes automatizados

```bash
cd backend && uv run pytest tests -k "slot or worktree or max_parallel or protocol or handoff or board"
```

```bash
cd runner && uv run pytest tests
```

```bash
cd frontend && npm test -- StatusBadge Card StageEditor ProjectSettingsForm LogViewer useSlotQueue
```

```bash
cd mcp-server && uv run pytest -k project
```

Os testes de handoff (`test_handoff_dispatch.py`, `test_card_handoffs.py`, `runner/tests/test_executor_handoff.py`) e de quadros (`test_board_dispatch.py`) precisam passar sem mudança de expectativa (SC-010).

## Cenários manuais

| # | Passos | Esperado | Ref. |
|---|---|---|---|
| 1 | Limite 2; mover 3 cards para Doing (dois no quadro padrão, um no segundo quadro) | 2 executando, 1 "Aguardando vaga (1º)" no quadro dele. `ls ~/.agentic-runner/worktrees/<p>/cards` mostra 2 diretórios. Quando um termina, o 3º começa sozinho | US3, SC-002, SC-003 |
| 2 | Antes e depois do cenário 1: `git -C <clone> status` e `git -C <clone> branch --show-current` | Saídas iguais | US1, SC-001 |
| 3 | Card de Doing → Review | Mesmo caminho de worktree nas duas colunas (log). PR criado. `commit_hash` = `git -C <wt> rev-parse --short=12 HEAD` | US1 |
| 4 | Agente somente leitura que escreve um arquivo, rodando junto com um card de escrita | Só a cópia do agente somente leitura é revertida | US1 |
| 5 | Doing (produz) com auto-avanço → Review (consome), com limite 1 e outro card esperando | O card que terminou Doing herda a vaga e começa Review antes do card que esperava; o primeiro agente de Review recebe a seção de handoff de Doing | R22, R23, SC-010 |
| 6 | Fases de duas entregas ao mesmo tempo; na entrega A, a fase seguinte | Rodam em paralelo; os arquivos gerados antes existem em `deliveries/<A>` | US1 |
| 7 | Setup `exit 1`; mover card; trocar para `echo ok`; *Tentar novamente* | 1º: falha com o log do setup e sem agentes. 2º: o setup roda e os agentes executam | US4, SC-009 |
| 8 | Alterar o setup de um projeto com uma cópia já preparada; mover o card de novo | O novo setup roda uma vez antes dos agentes; num terceiro job não roda | US4 |
| 9 | Arquivar um card em produção; arquivar uma entrega | Diretórios removidos; `git -C <clone> branch` ainda lista os branches | US5 |
| 10 | Cancelar um job em andamento | A cópia do card continua no disco; *Tentar novamente* reaproveita | US5, R4 |
| 11 | Mudar o limite para 3 com o runner online; tentar 0 e 9 | O runner registra o novo limite sem reiniciar; 0 e 9 → erro de validação | US2, SC-004 |
| 12 | Dois runners (dois `--name`, dois clones), limite 2, 5 cards | 4 executando (2 por runner) e 1 aguardando | US2 |
| 13 | Todas as vagas ocupadas; mensagem no Discover | O turno começa na hora | US2, SC-005 |
| 14 | `git -C <clone> switch <branch-do-card>` com o clone limpo → mover o card; repetir com um arquivo modificado | Limpo: log mostra o desanexo e o job roda. Sujo: falha com a mensagem explicando | US1 |
| 15 | Parar todos os runners; mover um card | "Aguardando runner", sem posição | US3 |
| 16 | Runner parado; arquivar um card; subir o runner | A cópia do card some logo após a conexão | US5, SC-008 |
| 17 | Fase com limite cheio → clicar em executar de novo | Fase "Aguardando vaga — posição N na fila"; segundo clique → aviso de que já está na fila | US3 |
| 18 | Runner com protocolo antigo (v5) tenta conectar | Recusado com "Runner outdated" | FR-017 |
