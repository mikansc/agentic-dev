# Research: Texto de contexto na página do Board

Não há itens "NEEDS CLARIFICATION" no Technical Context. As decisões abaixo registram o que foi verificado no código.

## R1. Onde fica a linha do botão hoje

- **Decision**: Alterar só `frontend/src/pages/BoardPage.tsx`. A linha atual é `<Row $justify="flex-end" style={{ marginBottom: 12 }}>` com o botão sozinho.
- **Rationale**: É o único lugar que renderiza o botão "+ Novo card" na página. `Row` (`frontend/src/styles/ui.ts`) já tem `display: flex`, `align-items: center` e `flex-wrap: wrap`, o que cobre FR-003 (centralização vertical) e FR-006 (quebra em telas estreitas).
- **Alternatives considered**: Mover o texto para o header em `ProjectLayout.tsx`. Rejeitado: a spec deixa o header fora do escopo e o header é compartilhado por todas as páginas do projeto.

## R2. Distribuição horizontal

- **Decision**: Trocar `$justify="flex-end"` por `$justify="space-between"`, com o texto como primeiro filho e o botão como segundo.
- **Rationale**: Com `space-between`, o texto ancora à esquerda e o botão à direita. Quando há quebra (`flex-wrap`), o botão desce para a linha de baixo, alinhado à esquerda, sem sobrepor o texto.
- **Alternatives considered**: `margin-left: auto` no botão. Equivalente, mas `space-between` já é suportado pela prop `$justify` e não exige novo estilo.

## R3. Estilo do texto

- **Decision**: Novo styled component local `BoardIntro = styled.p` em `BoardPage.tsx`, com `margin: 0`, `color: theme.colors.textMuted`, `flex: 1 1 320px` e `min-width: 0`.
- **Rationale**: O header usa `ProjectDescription` (`styled.p`, `margin: 0`, `color: textMuted`) sem `font-size` próprio; repetir esse estilo atende FR-005. `flex: 1 1 320px` deixa o texto ocupar o espaço livre e força o botão a descer quando sobram menos de ~320px para o texto. `min-width: 0` evita estouro horizontal. Um `<p>` comum é lido por leitores de tela antes do botão e não vira heading (edge case de acessibilidade).
- **Alternatives considered**: Reusar `Muted` (`span`, `font-size: 12px`). Rejeitado: é menor que a descrição do header e é inline. Exportar `ProjectDescription` do layout: rejeitado, porque acopla a página ao layout para um estilo de três linhas e inclui `white-space: pre-line`, que não se aplica a texto fixo.

## R4. Alinhamento com as colunas (FR-004 / SC-002)

- **Decision**: Nenhum ajuste extra de padding.
- **Rationale**: A `Row` e o `Board` são irmãos dentro do mesmo `<Outlet />` de `ProjectLayout`, e `Columns` em `frontend/src/components/kanban/Board.tsx` só tem `padding-bottom`. Por isso a borda esquerda do texto já coincide com a das colunas e com o `<header>` do projeto.

## R5. Texto

- **Decision**: Usar o texto sugerido na spec, como constante no próprio componente: "Acompanhe a execução dos cards do projeto. Cada coluna é uma etapa: ao mover um card, os agentes daquela coluna entram em ação."
- **Rationale**: Atende FR-002 e FR-008 (fixo, pt-BR, sem dados do projeto). A interface não tem camada de i18n, então o texto fica inline como os demais rótulos.

## R6. Testes

- **Decision**: Estender `frontend/src/pages/BoardPage.test.tsx` (Vitest + Testing Library) com um caso que verifica que o texto aparece e vem antes do botão no DOM. O teste existente do botão continua igual (SC-005).
- **Rationale**: Layout em px (SC-001, SC-002, SC-004) não é verificável em jsdom; fica para a validação manual em `quickstart.md`.
