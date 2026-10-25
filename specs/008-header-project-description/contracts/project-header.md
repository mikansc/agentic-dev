# UI Contract: Header de Projeto (`ProjectLayout`)

Nenhum contrato REST ou WebSocket muda. Este é o contrato de UI que os testes devem verificar.

## Estrutura

```text
<header>
  <h1>{project.name}</h1>
  <p data-testid="project-description">{project.description}</p>   ← só se description?.trim()
</header>
```

## Garantias

| ID | Garantia | Requisito |
|----|----------|-----------|
| H1 | O `<header>` não contém `<a>` nem o texto de `project.repo_url`. | FR-001 |
| H2 | Com descrição não vazia, o texto aparece dentro do `<header>`, depois do `<h1>`. | FR-002 |
| H3 | Com descrição `null`, `""` ou só espaços, o `<header>` contém só o `<h1>`. | FR-003 |
| H4 | Conteúdo como `<b>x</b>` aparece literalmente e não cria elementos. | FR-004 |
| H5 | Depois de `setQueryData(queryKeys.project(id), {...project, description: 'nova'})`, o header mostra "nova" sem remontar. | FR-005 |
| H6 | Vale para qualquer rota filha de `/projects/:projectId/*`. | FR-006 |
| H7 | Configurações continua exibindo o link do repositório. | FR-007 |

## Estilo

- Styled Component. Cor `theme.colors.textMuted`, `margin: 0`, `white-space: pre-line`, `overflow-wrap: anywhere`.
- Sem truncamento nem `line-clamp`.
