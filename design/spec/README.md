# Spec da biblioteca Penpot

Contrato entre o **design system em código** (`frontend/src/components/ui/` + `frontend/src/styles/theme.ts`) e o **plugin Penpot** que materializa a biblioteca.

Um arquivo JSON por módulo de `components/ui/` (17 no total): `button.json`, `form.json`, `table.json`, … Cada arquivo descreve os componentes daquele módulo, seus eixos de variante e a árvore visual de cada combinação. O plugin lê esses arquivos, cria **tokens** (DTCG), **componentes/variantes** e **ícones** de forma **idempotente** (atualiza pelo nome).

## Convenções

- **Nomes em inglês**, espelhando o código: o componente `Button` e as propriedades `variant`/`size`/`tone`/`state` são exatamente os nomes dos exports e das props `$` do React. Descrições em **português**.
- **Componentes "raiz"** (`"root": true`) viram componentes no Penpot. Sub-partes (`Th`, `Td`, `MenuAnchor`, `Backdrop`…) entram como nós internos da árvore do pai (`"root": false`) ou via `reuse`.
- **Referências de token** usam a sintaxe `{grupo.token}` (igual ao `DESIGN.md` e ao formato DTCG). O plugin resolve pelo nome; nada de valor cru.
- **Estados** são o eixo `state` (`default`/`hover`/`focus`/`disabled`), aplicados só aos componentes interativos.

## Nomes de token (espelham `theme.ts`)

| Grupo | Nomes | Origem |
|---|---|---|
| `color` | `color.bg`, `color.surface`, `color.surfaceRaised`, `color.border`, `color.text`, `color.textMuted`, `color.primary`, `color.primaryMuted`, `color.onPrimary`, `color.backdrop`, `color.success`, `color.warning`, `color.danger`, `color.info`, `color.terminalBg` | `theme.colors.*` |
| `color.cardType` | `color.cardType.{task,epic,bug,study}.{text,background}` | `theme.colors.cardType` |
| `radius` | `radius.sm` (6), `radius.md` (10), `radius.lg` (14), `radius.pill` (999), `radius.full` (50%) | `theme.radii` |
| `space` | `space.0` (0), `space.0_25` (1), `space.0_5` (2), `space.0_75` (3), `space.1` (4), `space.1_25` (5), `space.1_5` (6), `space.2` (8), `space.2_5` (10), `space.3` (12), `space.4` (16), `space.5` (20), `space.6` (24), `space.8` (32) — px | `theme.space(n)` |
| `fontSize` | `fontSize.2xs` (10), `fontSize.xs` (11), `fontSize.sm` (12), `fontSize.md` (13), `fontSize.base` (14), `fontSize.lg` (15), `fontSize.xl` (16), `fontSize.2xl` (20) | `theme.fontSize` |
| `font` | `font.body`, `font.mono` | `theme.font` |
| `shadow` | `shadow.overlay` | `theme.shadow` |
| `transition` | `transition.fast` | `theme.transition` |
| `zIndex` | `zIndex.navbar`, `zIndex.dropdown`, `zIndex.modal`, `zIndex.toast`, `zIndex.tooltip` | `theme.zIndex` |
| `chart` | `chart.series.0`…`chart.series.5`, `chart.other` | `theme.chart` |
| `breakpoint` | `breakpoint.xs` (520)…`breakpoint.xl` (1100) | `theme.breakpoints` |

## Estrutura do arquivo de módulo

```jsonc
{
  "$schema": "./schema.json",
  "module": "button",                          // nome do módulo (= arquivo)
  "source": "frontend/src/components/ui/button.tsx",
  "components": [ /* Component[] */ ]
}
```

### `Component`

| Campo | Tipo | Descrição |
|---|---|---|
| `name` | string | Nome no Penpot; espelha o export do React (`Button`). |
| `description` | string | Descrição em PT (aparece no Assets do Penpot). |
| `source` | string | `arquivo:linha` de origem, para rastreio. |
| `root` | boolean | `true` vira componente Penpot; `false` é sub-parte interna. |
| `category` | string | Agrupamento no Assets (`action`, `feedback`, `layout`…). Vira prefixo `categoria/nome`. |
| `reuse` | `{ "$ref": string }` | Herda a estrutura/árvore de outro componente (ex.: `ButtonLink` reusa `Button`). |
| `axes` | `Axis[]` | Eixos de variante. |
| `base` | `Node` | Árvore do estado/variante base. |
| `overrides` | `Override[]` | Patches por combinação de eixo. |
| `notes` | `string[]` | Divergências e decisões (ex.: estado `focus` inferido). |

### `Axis`

```jsonc
{ "name": "variant", "values": ["default", "primary", "ghost", "danger"], "default": "default" }
```

O eixo `state` (`default`/`hover`/`focus`/`disabled`) só existe em componentes interativos. O conjunto de variantes geradas é o produto cartesiano dos eixos; `default` é o valor de descanso de cada eixo.

### `Node`

Nó da árvore visual. `type` ∈ `frame` | `text` | `rect` | `icon` | `slot`.

```jsonc
{
  "type": "frame",
  "name": "root",
  "layout": { "mode": "horizontal", "gap": "space.1_5", "padding": ["space.1_5", "space.3"], "align": "center", "justify": "center" },
  "style": { "fill": "color.surfaceRaised", "stroke": { "color": "color.border", "width": 1 }, "radius": "radius.sm" },
  "children": [ /* Node[] */ ]
}
```

- `layout.mode`: `horizontal` | `vertical` | `none` (auto-layout no Penpot). `gap`, `padding` usam refs de `space`.
- `style.fill`: ref de `color` ou `"transparent"`. `style.stroke`: `{ color, width }` (`width` em px). `style.radius`: ref de `radius`. `style.opacity`: número.
- `text`: `{ "characters": string, "style": { "fontFamily": "font.body", "fontSize": "fontSize.base", "fontWeight": 400, "color": "color.text", "lineHeight": 1.5 } }`.
- `icon`: `{ "ref": "Plus" }` (nome lucide) ou `{ "slot": true }` (o designer troca).
- `slot`: marcador de conteúdo editável (`"slot": "label"`, `"accepts": ["text"]`).

### `Override`

```jsonc
{ "when": { "variant": "primary" }, "target": "root", "set": { "style": { "fill": "color.primary" } } }
```

- `when`: combinação de valores de eixo (subconjunto; o que não é citado fica no default).
- `target`: nome do nó alvo dentro da árvore (padrão `"root"`).
- `set`: patch profundo aplicado ao nó (mescla `style`, `layout`, `text`…).

## Resolução (o que o plugin faz)

1. Para cada combinação de eixos, parte de `base` e aplica, em ordem, os `overrides` cujo `when` casa.
2. Cria os componentes/variantes no Penpot e liga os tokens por nome.
3. Re-execução: localiza pelo `name` e atualiza in-place (sem duplicar).

## Validação

`design/spec/schema.json` é o JSON Schema. Um validador (`design/scripts/`) deve rodar sobre os 17 arquivos antes do plugin.
