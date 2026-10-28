# Research: Ajustes nos elementos da Navbar

**Feature**: `017-navbar-center-alignment` | **Date**: 2026-10-27

Estado atual (`frontend/src/components/layout/Navbar.tsx`): `Bar` é um `flex` com `gap: 12px`,
`padding: 0 16px`; a ordem é `Brand`, `ProjectSwitcher`, botão "Novo projeto",
`RunnerStatusButton`, `Spacer` (`flex: 1`), `Pill` de conexão e `UserMenu`. O `Trigger` do
`ProjectSwitcher` tem `max-width: 280px` (160px em ≤760px) e o `Name` já trunca com reticências.

## Larguras medidas a partir dos estilos (aproximadas)

| Elemento | Compacto (rótulos ocultos) | Completo |
|---|---|---|
| Marca (`Brand`) | 18px (só ícone) | 18px + nome da instância (ilimitado) |
| Seletor de projeto | 180px | 180px |
| Botão "Novo projeto" | ~40px | ~130px |
| Status do runner | ~56px | ~140px |
| Grupo central (com 2 × 12px de gap) | ~300px | ~475px |
| Lado direito: `Pill` + `UserMenu` (32px) + gap | ~78px | ~165px ("Reconectando…") |

Para centralizar de verdade, as duas laterais precisam ter a mesma largura, igual à maior das duas
(a direita). Largura mínima da navbar = grupo central + 2 × lateral direita + 2 × gap + padding:

- compacto: 300 + 2 × 78 + 24 + 32 ≈ **512px**
- completo: 475 + 2 × 165 + 24 + 32 ≈ **860px**

## R1 — Técnica de centralização

- **Decision**: `Bar` passa a ser `display: grid` com
  `grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr)`. Três áreas: esquerda (marca,
  `justify-self: start`), centro (novo wrapper `Center`, `display: flex`, mesmo gap de hoje) e
  direita (novo wrapper `End`, `justify-self: end`, com `Pill` + `UserMenu`). O `Spacer` deixa de
  existir.
- **Rationale**: as duas colunas `1fr` têm sempre a mesma largura, então o centro da coluna `auto`
  coincide com o centro da barra, independentemente do conteúdo das laterais (FR-001, FR-004). Mudar
  o texto do `Pill` ou o nome da instância não move o grupo (SC-004).
- **Alternatives considered**:
  - `position: absolute; left: 50%; transform: translateX(-50%)` no grupo: centraliza, mas o grupo
    sai do fluxo e passa a sobrepor as laterais sem nenhum aviso do layout. Rejeitado (FR-003).
  - Dois `Spacer` com `flex: 1` dos dois lados: só centraliza quando as laterais têm a mesma largura,
    o que nunca acontece (marca ≠ pill + avatar). Rejeitado.

## R2 — Nome da instância longo

- **Decision**: o `span` do nome da instância na `Brand` ganha `min-width: 0; overflow: hidden;
  text-overflow: ellipsis`, e a `Brand` ganha `min-width: 0; max-width: 100%`. Com a coluna esquerda
  em `minmax(0, 1fr)`, um nome longo é cortado com reticências em vez de empurrar o grupo central.
- **Rationale**: cobre o caso de borda "Nome da instância longo" sem limitar o nome a um valor fixo.
- **Alternatives considered**: `minmax(max-content, 1fr)` nas laterais. Evita cortes, mas um nome
  longo deixa as colunas desiguais e o grupo sai do centro (viola FR-004). Rejeitado.

## R3 — Ponto de quebra dos rótulos da navbar

- **Decision**: os rótulos da navbar ("Novo projeto", texto do status do runner, texto do `Pill`,
  nome da instância) passam a ser ocultados em **≤ 900px**, e não mais em ≤ 760px. O valor fica em
  uma constante compartilhada (`NAVBAR_COMPACT_MAX = 900`) usada pelos componentes da navbar
  (`Navbar`, `RunnerStatusButton`).
- **Rationale**: com os rótulos visíveis, a centralização exata precisa de ~860px. Em 768px
  (largura medida pelo SC-001), o layout de hoje com rótulos sobreporia as laterais. Com 900px de
  quebra, o layout compacto (~512px) atende 768px com folga.
- **Alternatives considered**: manter 760px e deixar a coluna direita sobrepor o centro entre 760 e
  860px. Rejeitado (SC-002). Também foi considerado medir o conteúdo com `ResizeObserver` e alternar
  o modo compacto em JS. Seria mais exato, mas é complexidade desnecessária para uma alteração só
  visual. Rejeitado.

## R4 — Telas menores que ~520px (conflito com FR-005 e SC-001 em 320px)

- **Finding**: em 320px (e 375px), o conteúdo mínimo **não cabe** com o seletor fixo em 180px,
  centralizado ou não: 18 (marca) + 300 (centro) + 78 (direita) + gaps + padding ≈ 450px. Isso já
  acontece hoje: a navbar atual, com o seletor em 160px, precisa de ~415px e transborda em 320px.
- **Decision**: em **≤ 520px**, a barra muda para `grid-template-columns: auto minmax(0, 1fr) auto`,
  com o grupo central `justify-self: center` dentro do espaço livre, e o padding/gap caem para 8px.
  O seletor usa `flex: 0 1 180px; min-width: 0`: ele mede 180px sempre que houver espaço e, só
  quando não houver, encolhe (o nome continua truncado com reticências). Acima de 520px, o seletor
  mede exatamente 180px e a centralização é exata.
- **Rationale**: é a única forma de cumprir "sem sobreposição" (FR-003 e SC-002), que é um
  requisito mais forte do que a largura fixa e a centralização exata em telas onde elas são
  fisicamente impossíveis.
- **Impacto na spec**: em 320px, o SC-001 (≤ 2px do centro) e o SC-003 (180px) não são atingíveis.
  A spec deve ser ajustada (`/speckit-clarify`) para medir o SC-001 e o SC-003 a partir de 520px,
  ou aceitar esta degradação como premissa.
- **Alternatives considered**: esconder o `Pill` de conexão ou o status do runner no celular.
  Libera ~30 a 60px, mas ainda não cabe em 320px e remove informação (viola FR-008). Rejeitado.

## R5 — Largura fixa do seletor e dica com o nome completo

- **Decision**: o `Trigger` troca `max-width: 280px` / `160px` por `width: 180px` (com a regra de
  encolhimento do R4 só em ≤ 520px). O `Name` ganha `flex: 1; min-width: 0` para ocupar o espaço
  entre os ícones e truncar. A dica continua sendo o `title={label}` nativo que já existe (FR-007).
  Enquanto os projetos carregam, o rótulo "Nenhum projeto" já ocupa os mesmos 180px.
- **Rationale**: a largura fixa elimina o deslocamento ao trocar de projeto (SC-004). O truncamento e
  o `title` já funcionam hoje, então só falta fixar a largura.
- **Alternatives considered**: `min-width` + `max-width` iguais. É equivalente, mas menos legível.

## R6 — Menu suspenso do seletor

- **Decision**: o `Menu` não muda (`left: 0; width: 280px; max-width: calc(100vw - 32px)`). O
  seletor é o primeiro item do grupo central, então começa no máximo em `50% − 150px` (compacto) ou
  `50% − 237px` (completo). Assim, a borda direita do menu fica em `50% + 130px` ou `50% + 43px` e
  não sai da tela. Em ≤ 520px, o seletor começa a ~30–40px da borda e o menu termina antes de 320px.
- **Rationale**: atende o caso de borda "O menu suspenso continua abrindo alinhado ao seletor, sem
  sair da tela", sem alterar código. Fica como item de verificação no `quickstart.md`.

## R7 — Testes

- **Decision**: o jsdom não calcula layout, então a centralização e as larguras em pixels são
  validadas manualmente no navegador (`quickstart.md`). Os testes automatizados (Vitest + Testing
  Library) cobrem a estrutura: os três controles ficam dentro do grupo central (`data-testid`
  `navbar-center`) na ordem atual, e `Pill` + `UserMenu` ficam no grupo da direita. Também cobrem que
  o seletor expõe o nome completo no `title`, mesmo para nomes com mais de 100 caracteres.
- **Rationale**: o Princípio V exige testes automatizados para protocolos e endpoints; esta feature
  não toca em nenhum dos dois. Os testes estruturais evitam regressões na composição da navbar.
