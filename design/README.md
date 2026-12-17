# Design System → Penpot

Transforma o design system em código (`frontend/src/components/ui/` + `frontend/src/styles/theme.ts`) numa **biblioteca de componentes do Penpot** (open source, self-hosted), via um **plugin custom**.

## Estrutura

```
design/
  spec/            # contrato (17 JSONs, um por módulo) + schema + inventário
  scripts/         # geradores: theme.ts → tokens DTCG; lucide → SVGs; validador da spec
  out/             # tokens.json, icons.json e o design-system.penpot (export)
  plugin/          # plugin Penpot (TS + Vite) que consome a spec
```

Ver o contrato em [`spec/README.md`](./spec/README.md) e a lista de componentes em [`spec/INVENTORY.md`](./spec/INVENTORY.md).

## Comandos

Da pasta `design/`:

```bash
npm run ds:tokens    # theme.ts → out/tokens.json (DTCG)
npm run ds:icons     # lucide-react → out/icons.json (75 SVGs)
npm run ds:spec      # valida os 17 arquivos de spec
npm run ds:generate  # tokens + ícones + validação
```

## Penpot (self-host local)

```bash
npm run penpot:up      # baixa o docker-compose oficial e sobe em http://localhost:9001
npm run penpot:down    # derruba
```

Crie um perfil e abra um arquivo novo para receber a biblioteca. O passo a passo completo de validação está em [`VALIDATION.md`](./VALIDATION.md).

## Plugin

```bash
cd plugin
npm install
npm run typecheck    # valida contra @penpot/plugin-types
npm run build        # empacota dist/main.js (IIFE)
npm run dev          # build + serve dist em http://localhost:4400
```

No Penpot: **Plugins → carregar de URL** e informe `http://localhost:4400/manifest.json`. O plugin roda `createTokens` → `createIcons` → `createComponents` e registra o resultado no console.

O `code` do manifest é `main.js` (relativo) servido por `vite preview` sobre `dist/`. Para iterar no código, use `npm run build` e recarregue o plugin (ou `vite build --watch` + `vite preview` em outro terminal).

## Modelo de regeneração

A re-execução é **idempotente**: tokens, ícones e componentes são procurados pelo nome e atualizados no lugar (sem duplicar). Quando o design system mudar:

1. `npm run ds:generate` (regenera tokens/ícones e revalida a spec).
2. Rode o plugin de novo no Penpot.
3. Exporte `design/out/design-system.penpot` e commite junto da spec.

## API do Penpot

O plugin é tipado contra **`@penpot/plugin-types`** (`npm run typecheck` limpo) e usa a Plugin API:

- **Tokens**: `penpot.library.local.tokens.addSet({ name, active })` + `set.addToken({ type, name, value })`. O tipo é escolhido pelo set (`color`, `borderRadius`, `spacing`, `fontSizes`, `fontFamilies`, `shadow`, `number`, `dimension`); valores compostos de sombra viram string. O arquivo precisa ser **sua própria fonte de tokens** (`isEditableTokens`).
- **Componentes/variantes**: `penpot.library.local.createComponent(shapes)` e `penpot.createVariantFromComponents(boards)`; cada combinação de eixos vira um board e os eixos viram propriedades (`addProperty`/`renameProperty`/`setVariantProperty`).
- **Ícones**: `penpot.createShapeFromSvg(svg)`; os 75 ícones viram um componente com variante `name`.
- **Layout**: `board.addFlexLayout()`; sizing `fill` só existe no flex layout (no board é `auto`/`fix`). Bordas por lado e `max-height` não têm equivalente e ficam em `notes` na spec.

Pontos a confirmar em runtime (não cobertos pelo typecheck): a **ordem** dos variant components retornada por `variantComponents()` (assumida igual à ordem dos boards) e a **cobertura de tipos de token** do Penpot.

## Fidelidade

Cada componente da spec aponta `source: arquivo:linha` e traz `notes` com as divergências intencionais (ex.: estado `focus` inferido onde o código usa o contorno do navegador; animações de pulso; bordas por lado). A validação de fidelidade é por **checklist manual** comparando o Penpot com o app.
