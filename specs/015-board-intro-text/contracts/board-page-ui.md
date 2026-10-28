# UI Contract: linha de introdução da página do Board

Componente: `BoardPage` (`frontend/src/pages/BoardPage.tsx`). Nenhum contrato de API, WebSocket ou Runner muda.

## Estrutura

```text
<Row $justify="space-between">       // flex, align-items: center, flex-wrap: wrap
  <BoardIntro>{texto fixo}</BoardIntro>   // <p>, textMuted, flex: 1 1 320px
  <Button $variant="primary">+ Novo card</Button>
</Row>
<Board />
```

## Garantias

| # | Garantia | Requisito |
|---|----------|-----------|
| C1 | O texto é um `<p>` visível com o conteúdo fixo, sem role de heading | FR-001, FR-002, FR-008, Edge Cases |
| C2 | O texto vem antes do botão na ordem do DOM | FR-003, Edge Cases (leitor de tela) |
| C3 | Texto à esquerda, botão à direita, centralizados verticalmente em ≥ 1024px | FR-003, SC-001 |
| C4 | A borda esquerda do texto coincide com a das colunas (sem padding horizontal extra) | FR-004, SC-002 |
| C5 | A cor do texto é `theme.colors.textMuted`, a mesma da descrição do projeto no header | FR-005 |
| C6 | Em larguras estreitas, o botão desce para baixo do texto, sem sobreposição ou corte | FR-006, SC-004 |
| C7 | O botão mantém o nome acessível "Novo card" e abre `CardFormDialog` | FR-007, SC-005 |
