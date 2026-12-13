# ADR: Promoção de Subcomponentes de Overlay e Menu ao Barrel Público de `ui/`

## Contexto
`ui/select-menu.tsx` e `ui/modal.tsx` já implementam os estilos canônicos de âncora (`Wrapper`), gatilho (`Trigger`), opção de listbox (`Option`), fundo escurecido (`Backdrop`) e contêiner de diálogo (`Dialog`), mas mantêm esses símbolos privados. Como consequência, `CommandPalette`, `LabelsDropdown`, `ProjectSwitcher` e `UserMenu` duplicam essas superfícies localmente.

## Decisão
Renomear/exportar publicamente:
- De `ui/select-menu.tsx`: `MenuAnchor`, `MenuTrigger` (com `$width?: string | number` e `$fullWidth?: boolean`) e `ListboxOption` (com `$active?: boolean`, polimórfico).
- De `ui/modal.tsx`: `Backdrop` (com `$placement?: 'center' | 'top'`, padrão `'center'`) e `Dialog` (com `$size?: ModalSize` opcional).

Todos passam a integrar o contrato público de `ui/index.ts` e são verificados por `ui/index.test.ts`.

## Consequências
- Positivas: elimina duplicação de overlays, z-index e triggers entre `CommandPalette`, `LabelsDropdown`, `ProjectSwitcher` e `UserMenu`; mantém uma única fonte de verdade visual.
- Negativas: esses subcomponentes de baixo nível passam a fazer parte da API pública de `ui/`, exigindo compatibilidade retroativa em mudanças internas futuras de `Modal` e `SelectMenu`.

## Alternativas
1. Forçar `CommandPalette` a usar o componente `Modal` completo: rejeitada porque `CommandPalette` não possui cabeçalho/título visível nem o mesmo focus-trap baseado em pilha de modais (`Tab` mantém o foco no `combobox` com `aria-activedescendant`).
2. Duplicar os estilos em `CommandPalette` como exceção local: rejeitada por contradizer `RF-04` e `US-01`.