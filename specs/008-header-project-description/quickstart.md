# Quickstart: Descrição do Projeto no Header

## Pré-requisitos

- Dependências do frontend instaladas (`cd frontend && npm install`).
- Para a validação manual: backend e frontend rodando localmente, com pelo menos um projeto.

## Validação automatizada

```bash
cd frontend
npm run typecheck
npm test -- ProjectLayout ProjectSettingsForm
```

Esperado: os testes de `ProjectLayout.test.tsx` cobrem as garantias H1–H5 de
[contracts/project-header.md](./contracts/project-header.md), e `ProjectSettingsForm.test.tsx`
continua passando (H7).

## Validação manual

1. **US1**: abra um projeto com descrição. Em Kanban, Entregas, Pipelines e Configurações, o header mostra o nome e a descrição abaixo, sem link do repositório.
2. **FR-005**: em Configurações, altere a descrição e salve. O header muda na hora, sem recarregar.
3. **US2**: apague a descrição e salve. O header volta a mostrar só o nome, sem linha vazia.
4. **Edge cases**: salve uma descrição longa, com quebras de linha e com `<b>teste</b>`. O texto quebra dentro da largura, as linhas são respeitadas e a tag aparece literalmente.
5. **FR-007**: o link do repositório continua visível em Configurações.
