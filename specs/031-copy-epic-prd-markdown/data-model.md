# Data Model: Botão para copiar o markdown do PRD do épico

A feature não muda o schema, a API nem os tipos de `frontend/src/types/api.ts`. Ela só lê dados que já existem no frontend.

## Fontes do conteúdo copiado

| Tela | Componente | Campo copiado | Origem |
|------|------------|---------------|--------|
| Épico em andamento | `ProductTab` | `Epic.prd: string` | `GET /projects/{id}/epics/{epicId}` (query `queryKeys.epic`) |
| Épico arquivado | `ReportView` | `EpicReport.prd: string` | `GET /projects/{id}/epics/{epicId}/report` (query `queryKeys.epicReport`) |

"Tem PRD" quer dizer que a string não é vazia (`Boolean(prd)`). É o mesmo critério que as telas já usam para escolher entre `<Markdown>` e a mensagem "sem PRD".

## Estado local do botão (`CopyMarkdownButton`)

| Campo | Tipo | Descrição |
|-------|------|-----------|
| `state` | `'idle' \| 'copied' \| 'error'` | Feedback que está sendo mostrado |
| `timer` | `useRef<ReturnType<typeof setTimeout> \| null>` | Timer que leva de volta a `idle` |

### Transições

```text
idle    --click, writeText resolve--> copied  --2 s--> idle
idle    --click, writeText rejeita / sem clipboard--> error --2 s--> idle
copied  --click--> (limpa timer) --> copied | error   (reinicia os 2 s)
error   --click--> (limpa timer) --> copied | error
qualquer --unmount--> limpa timer
```

## Visibilidade do botão

| Tela | Condição |
|------|----------|
| `ProductTab` | `draft === null && Boolean(epic.prd)`, em qualquer `epic.status` (FR-001, FR-006, FR-007) |
| `ReportView` | `Boolean(report.prd)`, com `data-no-print` (FR-002, FR-006) |
