# Research: Layout em duas colunas na tela de discover

Nenhum item ficou como NEEDS CLARIFICATION no Technical Context. As decisões abaixo fecham os pontos
de implementação que a spec deixou em aberto.

## R1. Container de rolagem e `position: sticky`

- **Decision**: o card lateral é o próprio item do grid, com `position: sticky; top: 0; align-self: start`.
- **Rationale**: a rolagem da aplicação não é a da janela: `Main` em `frontend/src/components/layout/AppShell.tsx`
  tem `overflow: auto` e é o ancestral rolável mais próximo. `sticky` gruda relativo a esse scrollport,
  então funciona sem JavaScript. Com `align-self: start` o card não estica até a altura da linha e
  pode deslizar dentro do grid. O `Main` já tem padding de `theme.space(5)`; `top: 0` gruda o card na
  borda do scrollport. Se, na validação visual, o card encostar demais no topo, usar `top: theme.space(4)`.
- **Alternatives considered**: `position: fixed` (sai do fluxo, exige calcular largura e posição da
  coluna e quebra com sidebar recolhida/expandida); listener de scroll em JS (custo e complexidade sem ganho).

## R2. Ponto de quebra

- **Decision**: `@media (max-width: 900px)` → uma coluna.
- **Rationale**: o tema não tem breakpoints centralizados; o layout análogo mais próximo
  (`DeliveriesView`: lista lateral + painel) usa 900 px. Mantém o app coerente (premissa da spec).
- **Alternatives considered**: 640 px (usado em formulários: estreito demais para chat + card de ~280 px
  com a sidebar aberta); criar tokens de breakpoint no tema (fora do escopo, só um uso novo).

## R3. Proporção das colunas e largura máxima

- **Decision**: `grid-template-columns: minmax(0, 1fr) 280px`; `max-width` da página sobe de 900 px para
  1200 px.
- **Rationale**: `minmax(0, 1fr)` impede que blocos longos de Markdown/código no chat estiquem a coluna
  e causem rolagem horizontal (mesmo truque do `DeliveriesView`). 280 px comporta os botões
  "Fechar ideia" e "Descartar" empilhados/lado a lado e as datas. 1200 px preserva a leitura do chat
  (~900 px de coluna principal) em telas largas.
- **Alternatives considered**: frações (`3fr 1fr`) — o card ficaria largo demais em 1920 px; sem
  `max-width` — linhas de chat longas demais em monitores grandes.

## R4. Ordem no DOM e preservação de estado ao redimensionar

- **Decision**: uma única árvore. O `IdeaSideCard` vem antes do chat no DOM e `grid-template-areas`
  posiciona `"chat side"` no desktop e `"side" "chat"` no estreito.
- **Rationale**: a troca de layout é só CSS: nenhum componente desmonta, então o texto do `ChatInput`
  e o estado da conversa sobrevivem ao cruzar o ponto de quebra (FR-011). A ordem do DOM (card antes do
  chat) coincide com a ordem visual no estreito e mantém uma ordem de tabulação razoável no desktop.
- **Alternatives considered**: renderização condicional por `matchMedia` (remonta o chat e perde o
  rascunho); card depois do chat no DOM com `order` (no estreito exigiria reordenação visual, que
  descasa leitura de tela e ordem visual).

## R5. Card mais alto que a viewport

- **Decision**: `max-height: calc(100dvh - 52px - ${theme.space(10)})` e `overflow-y: auto` no card;
  sem sticky (e sem max-height) abaixo de 900 px.
- **Rationale**: 52 px é o `min-height` do `Navbar`; `space(10)` cobre o padding vertical do `Main`.
  Garante que um erro de descarte longo não deixe ações inalcançáveis (edge case da spec). No estreito o
  card rola com a página, então não precisa de limite.
- **Alternatives considered**: deixar sem limite (card cortado em janelas baixas); tirar o erro de dentro
  do card (o erro precisa ficar junto do botão que o gerou).

## R6. Formato das datas

- **Decision**: reaproveitar `formatDate` de `frontend/src/components/tokens/TokenList.tsx`
  (`toLocaleString('pt-BR', { dateStyle: 'short', timeStyle: 'short' })`), como já fazem `UsersTable` e
  `AuditLog`. Exibir em `<dl>`: "Criada em" (`created_at`) e "Atualizada em" (`updated_at`), cada uma em
  `<time dateTime={iso}>`.
- **Rationale**: atende FR-008 (mesmo formato e fuso do app: horário local do navegador, pt-BR). Data
  absoluta em vez de relativa porque a spec pede "data de criação e data de atualização"; a lista de
  ideias continua com o tempo relativo.
- **Alternatives considered**: `relativeTime` de `ideaState.ts` (não atualiza sozinho com o passar do tempo
  e não é uma data); mover `formatDate` para `utils/` (refatoração fora do escopo).

## R7. Atualização em tempo real de status e datas

- **Decision**: nenhuma mudança. O card lê `idea.data` da mesma query que alimenta o chat.
- **Rationale**: `DISCOVER_UPDATED` já invalida `queryKeys.idea(id)` (`useWebSocket.ts`), e as mutações
  da página aplicam o `Idea` retornado com `setQueryData`. O backend já toca `updated_at` em toda mensagem
  e turno (`backend/app/models/discover.py`). Card e chat mudam no mesmo render (SC-003).
- **Alternatives considered**: nenhuma necessária.

## R8. Semântica e testes

- **Decision**: o card é um `<aside aria-label="Detalhes da ideia">` (landmark `complementary`). Testes
  no `IdeaChatPage.test.tsx` passam a buscar as ações com `within(screen.getByRole('complementary', { name: 'Detalhes da ideia' }))`
  e verificam que o `banner`/cabeçalho não tem mais os botões.
- **Rationale**: dá aos testes (e a leitores de tela) uma região estável; jsdom não calcula layout, então
  sticky/colunas são validados manualmente pelo `quickstart.md`.
- **Alternatives considered**: `data-testid` (menos significativo que um landmark com nome).
