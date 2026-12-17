# Validação no Penpot

Passo a passo para validar o plugin contra um Penpot real e conferir a fidelidade da biblioteca.

## 1. Subir o Penpot

```bash
cd design
npm run penpot:up        # baixa o docker-compose oficial e sobe em :9001
```

Abra `http://localhost:9001`, crie um perfil (**registro**) e um **arquivo novo** (o arquivo que receberá a biblioteca). Ao terminar: `npm run penpot:down`.

## 2. Gerar os artefatos

```bash
cd design
npm run ds:generate      # tokens + ícones + validação da spec
```

Confira `out/tokens.json` (71 tokens), `out/icons.json` (75 ícones) e a saída `✓ 17 arquivo(s) de spec válidos`.

## 3. Subir o plugin

```bash
cd design/plugin
npm install
npm run dev              # http://localhost:4400
```

## 4. Carregar no Penpot

No arquivo aberto: **Plugins → carregar de URL** → `http://localhost:4400/manifest.json`.

Abra o console do navegador (DevTools) — o plugin registra:

```
[design-system] tokens: <n> ignorados: [...]
[design-system] ícones: <n>
[design-system] componentes: <n>
```

## 5. Checklist de verificação

- [ ] **Tokens** — painel de design tokens mostra os 10 sets (`color`, `radius`, `space`, `fontSize`, `font`, `shadow`, `transition`, `zIndex`, `chart`, `breakpoint`). Tokens com tipo sem equivalente aparecem em `ignorados` no console.
- [ ] **Ícones** — existe o componente `Icon` com variante por nome (75 valores).
- [ ] **Componentes** — os 60 componentes raiz aparecem no Assets, agrupados por categoria.
- [ ] **Variantes** — ex.: `Button` troca `variant`/`size`/`state`; `Badge` troca `tone`/`variant`/`size`/`dot`.
- [ ] **Tokens ligados** — um componente usa tokens por nome (mudar um token reflete no componente).
- [ ] **Idempotência** — rodar o plugin de novo **não** duplica; atualiza no lugar.

### Fidelidade (checklist manual)

Para cada componente, compare o Penpot com o app real (ou com `.impeccable/design.json`):

- [ ] Cores batem com `theme.colors` (atenção às tintas `fillOpacity`: Badge/Notice).
- [ ] Espaçamentos seguem o grid de 4px (`space.*`).
- [ ] Tipografia usa Inter/JetBrains Mono com os `fontSize.*` corretos.
- [ ] Estados (`hover`/`focus`/`disabled`) conferem — lembrando as divergências documentadas em `notes` na spec.

## 6. Publicar o artefato

1. Ajuste a biblioteca no Penpot conforme o checklist.
2. Exporte o arquivo como `design/out/design-system.penpot`.
3. Commite junto da spec.

## Troubleshooting

| Sintoma | Causa provável | Ação |
|---|---|---|
| Plugin não carrega | dev server fora do ar ou CORS | confirme `npm run dev` em `:4400` e recarregue |
| `import.meta.glob` vazio | `out/` ou `spec/` ausentes | rode `npm run ds:generate` antes do `dev` |
| Token ignorado | tipo DTCG sem equivalente (`string`) | esperado; ver `ignorados` no console |
| Componente sem variantes | `createVariantFromComponents` falhou | ver aviso no console e ajustar `plugin/src/components.ts` |
| Erro de API | versão do Penpot difere | ajustar chamadas conforme `@penpot/plugin-types` da versão |
