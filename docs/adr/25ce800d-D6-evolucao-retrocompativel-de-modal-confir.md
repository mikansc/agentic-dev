# ADR: Evolução de `Modal`, `ConfirmDialog` e Contrato de `TypedConfirmDialog`

## Contexto
`frontend/src/components/layout/Modal.tsx` possui gerenciamento maduro e amplamente testado (`Modal.test.tsx`) de pilha de modais aninhados (`openModals`), `Tab`/`Shift+Tab`, `Escape` com `defaultPrevented`, `StrictMode` e restauração de foco após troca de modal. Porém, possui largura fixa em `960px`, backdrop `rgba(0, 0, 0, 0.55)` e `z-index: 50` hardcoded. Além disso, confirmações destrutivas com digitação (como `epic/DeleteDialog.tsx` e `projects/DeleteCloneModal.tsx`) hoje reimplementam toda a estrutura manualmente.

## Decisão
1. **Migração sem regressão de `Modal`**: mover a implementação para `frontend/src/components/ui/modal.tsx` preservando integralmente a máquina de estados `openModals`, substituindo valores hardcoded por `theme.colors.backdrop` e `theme.zIndex.modal`, e adicionando `$size?: 'sm' | 'md' | 'lg'` (`440px`, `600px`, `960px`, default `'lg'`).
2. **Evolução de `ConfirmDialog`**: mover para `modal.tsx`, adotar `$size="sm"` (440px) no `Modal` interno e adicionar `children?: ReactNode` e `confirmIcon?: ReactNode` mantendo todas as props existentes retrocompatíveis.
3. **`TypedConfirmDialog`**: compor `Modal` (`$size="sm"`) recebendo `title`, `description`/`children`, `expectedText: string | null`, `inputLabel`, `confirmLabel`, `confirmIcon`, `onConfirm(typed: string)`, `onCancel`, `pending`, `error`, `blockedMessage?: ReactNode`. Quando `expectedText === null` ou `blockedMessage` está definido, o campo de digitação não habilita confirmação e exibe o bloqueio (`role="status"` / `Notice`); quando `expectedText` é string, o botão `$variant="danger"` só habilita quando `typed.trim() === expectedText.trim()`.
4. **Barrels**: `components/layout/Modal.tsx` e `components/common/ConfirmDialog.tsx` reexportam de `components/ui/modal.tsx`, garantindo instância única da pilha `openModals`.

## Consequências
- Modais aninhados abertos a partir de imports legados e novos compartilham a mesma pilha `openModals`.
- `ConfirmDialog` já ganha proporção ergonômica (`440px`) sem quebrar testes existentes.
- `TypedConfirmDialog` cobre tanto exclusão simples por digitação (`DeleteDialog`) quanto exclusão bloqueada por pré-condição desconhecida (`DeleteCloneModal`).

## Alternativas
- **Reescrever `Modal` usando `<dialog>` nativo**: rejeitada por incompatibilidade em `jsdom` e risco de regressão em `Modal.test.tsx`.