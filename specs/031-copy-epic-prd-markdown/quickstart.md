# Quickstart: validar o botão de copiar markdown do PRD

## Pré-requisitos

- Dependências do frontend instaladas (`cd frontend && npm install`).
- Para a validação manual: backend e frontend rodando localmente, e um projeto com pelo menos:
  - um épico em `planning` com PRD;
  - um épico em `technical` ou `approved` com PRD;
  - um épico arquivado com PRD;
  - um épico sem PRD.

## Testes automatizados

```bash
cd frontend
npm run typecheck
npx vitest run src/components/common/CopyMarkdownButton.test.tsx \
  src/components/epic/ProductTab.test.tsx \
  src/components/epic/EpicReport.test.tsx
npm test
```

Resultado esperado: tudo verde. Os casos cobertos estão em [contracts/copy-markdown-button.md](contracts/copy-markdown-button.md) e em [research.md](research.md#r6-testes).

## Validação manual

| # | Passo | Resultado esperado |
|---|-------|--------------------|
| 1 | Abrir um épico em `planning` e ir à aba Produto | "Copiar markdown" aparece ao lado de "Editar PRD" |
| 2 | Clicar em "Copiar markdown" e colar num editor de texto | O conteúdo colado é o markdown bruto (`#`, `-`, `**`), idêntico ao salvo. O botão mostra "Copiado!" e volta ao normal em cerca de 2 s |
| 3 | Clicar em "Editar PRD" | O botão de copiar some. Ao cancelar, ele volta |
| 4 | Abrir um épico em `technical` ou `approved` | O botão aparece, mesmo sem "Editar PRD" |
| 5 | Abrir um épico arquivado | A seção PRD do relatório mostra o botão. A cópia funciona como no passo 2 |
| 6 | No relatório, abrir a pré-visualização de impressão | O botão não aparece na impressão |
| 7 | Abrir um épico sem PRD (ativo e arquivado) | O botão não aparece e a mensagem "sem PRD" continua |
| 8 | Chegar ao botão com Tab e pressionar Enter | Copia como no clique |
| 9 | Bloquear o acesso à área de transferência nas permissões do site e clicar | Aparece "Não foi possível copiar. Copie o texto manualmente." |
| 10 | Clicar várias vezes seguidas | Só um aviso por vez, e o prazo de 2 s recomeça a cada clique |
