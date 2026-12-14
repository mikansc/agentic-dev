# ADR: Criação atômica do card Épico e seleção de quadro na origem

## Contexto
Hoje `build_epic` cria apenas a linha em `epics` com `target_board_id = None`, e a escolha do quadro ocorre somente em `approve_epic`. O PRD (`RF-01`, `RF-02`, `US-01`) determina que o usuário escolha o board já na criação do épico (ou confirmação de ideia) e que um card `type='epic'` nasça imediatamente no `Backlog` desse board, servindo também como padrão na aprovação técnica.

## Decisão
1. Adicionar `board_id: UUID | None = None` a `EpicCreate`, `IdeaConfirm` e às tools MCP `create_epic` e `confirm_idea` (com resolução de UUID ou prefixo via `resolve_board`).
2. Tornar a criação do épico + card `epic` atômica na mesma transação (`services/epics.py` e `services/discover.py`): resolver o quadro via `boards.resolve_board`, definir `epic.target_board_id = board.id`, alocar `number` via `boards.allocate_card_numbers` e `position` via `orchestrator._next_position`, e inserir o `TaskCard` (`type=CardType.EPIC`, `column=INITIAL_KEY`, `status=CardStatus.IDLE`, `agentic_execution=False`).
3. Emitir `EPIC_UPDATED` e `CARD_UPDATED` após o commit (`RNF-02`), sem disparar `trigger_column` para agentes.
4. Em `discover._reconfirm`, não zerar `epic.target_board_id` nem duplicar o card controlador do épico.
5. Adicionar seletor de quadro em `EpicsView` (`NewEpic`) e `IdeaReviewPage` (`PrdReview`, quando `idea.epic_id === null`). `ApproveDialog` já prioriza `epic.target_board_id ?? defaultBoard` e permanece coerente.

## Consequências
- Todo épico recém-criado já nasce visível no board escolhido em `planning` e com o mesmo quadro pré-selecionado na aprovação.
- `build_epic` deixa de ser puramente síncrono (ou passa a ser acompanhado por um helper async de criação de épico+card), exigindo ajuste em `confirm_idea` e nos testes que fazem monkeypatch de `epics.build_epic` (`test_discover_api.py`).
- A reconfirmação de produto em revisão não gera cards duplicados nem perde o quadro inicial do épico.

## Alternativas
- **Criar o card em um passo separado pós-commit:** rejeitada por risco de inconsistência parcial entre `epics` e `task_cards`.
- **Adicionar uma coluna separada `epic_board_id` em `epics`:** rejeitada por redundância com `target_board_id`, cujo propósito já é indicar o quadro padrão do épico.