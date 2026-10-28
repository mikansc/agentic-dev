# Quickstart: validar a navbar centralizada

**Feature**: `017-navbar-center-alignment`

## Pré-requisitos

- Backend e frontend rodando localmente (`cd frontend && npm run dev`), com login feito.
- Pelo menos dois projetos: um de nome curto (ex.: `API`) e outro com mais de 100 caracteres.
- Um nome de instância longo, configurado em Configurações globais, para o cenário 5.

## Verificação automatizada

```bash
cd frontend
npm run typecheck
npm test -- src/components/layout/Navbar.test.tsx src/components/projects/ProjectSwitcher.test.tsx src/components/projects/RunnerStatusButton.test.tsx
```

Resultado esperado: tudo verde. Os testes estruturais estão descritos em
[research.md R7](./research.md#r7--testes) e no [contrato de UI](./contracts/ui-navbar.md).

## Verificação manual (DevTools, modo responsivo)

Para medir o centro, rode no console:

```js
const bar = document.querySelector('header').getBoundingClientRect();
const g = document.querySelector('[data-testid="navbar-center"]').getBoundingClientRect();
const sel = document.querySelector('[aria-haspopup="menu"]').getBoundingClientRect();
({ offset: (g.left + g.width / 2) - (bar.left + bar.width / 2), selector: sel.width });
```

| # | Cenário | Larguras | Esperado |
|---|---|---|---|
| 1 | Projeto selecionado | 1920, 1280, 768, 600 | `offset` entre −2 e 2; `selector` = 180 |
| 2 | Projeto com nome longo | 1280, 768 | nome cortado com "…", `selector` = 180, `title` mostra o nome completo ao passar o mouse |
| 3 | Trocar entre `API` e o nome longo | 1280 | `offset` não muda |
| 4 | Derrubar o backend até aparecer "Reconectando…" | 1280 | `offset` não muda |
| 5 | Nome de instância longo | 1280, 768 | nome cortado com "…", sem invadir o grupo central; `offset` entre −2 e 2 |
| 6 | Sem projeto (ex.: `/settings/globals`) | 1280, 768 | seletor + botão centralizados; `offset` entre −2 e 2 |
| 7 | Rótulos | 901 e 900 | em 901 os rótulos aparecem; em 900 só os ícones |
| 8 | Tela estreita | 520, 375, 320 | nenhuma sobreposição nem barra de rolagem horizontal; seletor ≤ 180 e com "…" |
| 9 | Abrir o menu do seletor | 1280, 768, 320 | o menu abre alinhado ao seletor e fica todo dentro da tela |
