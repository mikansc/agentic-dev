# Quickstart: validar o texto de contexto do Board

Contrato de referência: [contracts/board-page-ui.md](contracts/board-page-ui.md).

## Pré-requisitos

- Dependências do frontend instaladas (`cd frontend && npm install`).
- Backend rodando e um projeto cadastrado, para a validação manual.

## Testes automatizados

```bash
cd frontend
npx vitest run src/pages/BoardPage.test.tsx
npm run build   # tsc strict + vite build
```

Esperado: os testes passam, incluindo o caso existente do botão "Novo card" (C7) e o novo caso do texto (C1, C2).

## Validação manual

1. `cd frontend && npm run dev` e abra `/projects/<id>/board`.
2. **Desktop (≥ 1024px)**: o texto aparece à esquerda e o botão "+ Novo card" à direita, na mesma linha e centralizados verticalmente (C3).
3. **Alinhamento**: no DevTools, compare o `left` do `<p>` do texto com o da primeira coluna e com o `<h1>` do header. A diferença deve ser 0px (C4).
4. **Cor**: a cor do texto é a mesma da descrição do projeto no header (C5).
5. **Larguras estreitas**: reduza a janela até 360px. O texto quebra linha e o botão desce para baixo dele, sem sobreposição nem corte (C6).
6. **Board vazio / projeto sem descrição**: o texto continua aparecendo.
7. Clique em "+ Novo card": o diálogo de criação abre como antes (C7).
