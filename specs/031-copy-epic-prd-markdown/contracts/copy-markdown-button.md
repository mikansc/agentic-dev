# UI Contract: `CopyMarkdownButton`

**Arquivo**: `frontend/src/components/common/CopyMarkdownButton.tsx`

## Props

```ts
interface CopyMarkdownButtonProps {
  /** Markdown bruto a copiar, exatamente como salvo. */
  text: string;
  /** Rótulo acessível; padrão "Copiar markdown do PRD". */
  label?: string;
}
```

Exporta também `COPY_FEEDBACK_MS = 2000`, para os testes.

## Comportamento

| Situação | Resultado |
|----------|-----------|
| Clique ou Enter/Espaço no botão | Chama `navigator.clipboard.writeText(text)` uma vez, com a string recebida e sem nenhuma transformação |
| `writeText` resolve | O botão mostra o ícone `Check` e o texto "Copiado!" por `COPY_FEEDBACK_MS` e depois volta a `Copy` + "Copiar markdown" |
| `writeText` rejeita, ou `navigator.clipboard` não existe | Aparece um `ErrorText` com "Não foi possível copiar. Copie o texto manualmente.", que some depois de `COPY_FEEDBACK_MS` ou no próximo clique |
| Novo clique durante o feedback | O timer anterior é cancelado: há um único aviso por vez e o prazo recomeça |
| Unmount com timer pendente | O timer é limpo e não há `setState` depois do unmount |

## Acessibilidade

- O elemento é um `<button type="button">` (o `Button` de `styles/ui`) com `aria-label={label}`, então funciona pelo teclado sem código extra (FR-008).
- O feedback ("Copiado!" ou o erro) é anunciado por um elemento `role="status"`.

## Uso nas telas

- **`ProductTab`**: `<CopyMarkdownButton text={epic.prd} />` na `Row` do cabeçalho, ao lado de "Editar PRD". Só aparece quando `draft === null && epic.prd`.
- **`ReportView`**: `<CopyMarkdownButton text={report.prd} />` numa `Row $justify="space-between"` junto ao `<h3 id="report-prd">`. Fica dentro de um wrapper `data-no-print` e só aparece quando `report.prd` está preenchido.
