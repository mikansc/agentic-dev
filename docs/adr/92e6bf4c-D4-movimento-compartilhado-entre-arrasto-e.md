# ADR: Um único caminho de movimento de coluna no frontend sobre o endpoint existente

## Contexto
O PRD pede que arrasto (mouse, teclado e toque) e o novo seletor do modal de detalhes produzam o mesmo resultado e obedeçam às mesmas regras (RF-20). Pede também a mesma confirmação “Interromper execução” para card com agente em execução (RF-16).

Hoje:
- As regras vivem no backend: `POST /api/v1/cards/{card_id}/move` → `orchestrator.move_card`, com `require_dispatch_access`, `trigger_column`, `validate_epic_completion` e `job_running`.
- No frontend, a mutação, o tratamento de 409 e a confirmação existem só em `Board.tsx`.
- O modal (`LogViewer.tsx`) é montado por `CardDrawer`, em `ProjectLayout`, fora da árvore do `Board`.

## Decisão
Extrair a mutação, a atualização de cache e a confirmação de interrupção para `useCardMove` e `InterruptMoveDialog`, usados pelo `Board` e pelo `LogViewer`. O hook:
- sempre chama o endpoint atual sem `board_id`;
- atualiza todos os caches `['board', projectId]`;
- trata `job_running` com confirmação e `force`;
- expõe callbacks no nível do `useMutation`.

Nenhuma mudança no backend, na API, no MCP ou no WebSocket.

## Consequências
- A paridade de regras vale por construção: um só serviço e um só cliente.
- A interrupção tem o mesmo texto e o mesmo fluxo nos dois caminhos.
- O `Board` passa por uma refatoração sem mudança de comportamento, protegida pelos testes existentes.
- O hook ganha testes próprios: otimista com rollback, 409 com confirmação e `force`, card arquivado, erro de acesso.
- O lote e a troca de quadro seguem com os fluxos próprios.

## Alternativas
- **Mutação duplicada no `LogViewer`:** risco de divergência de regras de UI e de texto.
- **Contexto de movimento em `ProjectLayout`:** acoplamento e re-renderizações desnecessários.
- **Novo endpoint de “mover pelo modal”:** duplicaria regra de negócio que já existe e exigiria mudar MCP e contratos sem necessidade.