# Contrato — UI

Styled Components em tudo, sem Tailwind (Princípio IV).

## Configurações do projeto (`components/projects/ProjectSettingsForm.tsx`)

Nova seção **"Execução no runner"**, salva pelo mesmo `PATCH /projects/{id}` do formulário:

| Controle | Detalhe |
|---|---|
| **Jobs em paralelo por runner** | `<input type="number" min=1 max=8>`, padrão 2. Ajuda: "Cards e fases que cada runner executa ao mesmo tempo, cada um na sua cópia de trabalho. 1 = um por vez." Erro 422 inline. |
| **Comando de setup da cópia de trabalho** | `<textarea>` monoespaçado, opcional, até 2000 caracteres. Placeholder: `npm ci && cp "$AGENTIC_ORIGIN_REPO/.env" .`. Ajuda: "Executado dentro de cada cópia nova, antes dos agentes. Se falhar, o job falha e o setup roda de novo na próxima tentativa. Limite de 30 minutos." |

## Kanban (`components/kanban/StatusBadge.tsx`, `Card.tsx`, `Board.tsx`)

- `LABELS.waiting_slot = 'Aguardando vaga'`. Com posição conhecida, **"Aguardando vaga (Nº)"**, ex.: "Aguardando vaga (1º)".
- Cor `theme.colors.warning` (a mesma de `queued`), sem pulso.
- Tooltip: "Todas as vagas de execução do runner estão ocupadas. Começa sozinho quando uma vaga liberar."
- A posição vem do `useSlotQueue` e é global ao projeto: num quadro qualquer, o card mostra a posição na fila do projeto (research R24).
- O chip da chave do card (026) e o resto do card não mudam.

## Log do card (`components/terminal/LogViewer.tsx`)

- `waiting_slot` fica fora de `RETRYABLE`: o botão *Tentar novamente* não aparece.
- Mover o card de coluna continua permitido e tira o card da fila.

## Fases da entrega (`components/delivery/StageEditor.tsx`, `PhaseStepper.tsx`)

- `stage.status === 'waiting_slot'`:
  - o editor fica bloqueado como em `running`;
  - "Executar agentes" fica desabilitado;
  - aviso **"Aguardando vaga — posição N na fila"**.
- O stepper mostra o mesmo estado de espera.

## Estado no cliente

- Novo `hooks/useSlotQueue.ts`: carrega `GET /projects/{id}/slot-queue`, assina `SLOT_QUEUE` pelo `useWebSocket`, expõe `positionOfCard(cardId)` e `positionOfStage(deliveryId, phase)`.
- `types/api.ts`: `CardStatus` e `StageStatus` ganham `'waiting_slot'`; `Project` ganha `max_parallel: number` e `worktree_setup_command: string | null`; tipos `SlotQueueItem` e `SlotQueueEvent`.
