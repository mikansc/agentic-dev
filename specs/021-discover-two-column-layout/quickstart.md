# Quickstart: validar o layout em duas colunas

Contrato de referência: [contracts/ui-idea-page.md](./contracts/ui-idea-page.md).
Regras de ações por status: [data-model.md](./data-model.md).

## Pré-requisitos

- Backend e frontend rodando localmente (fluxo habitual do repositório) e um projeto com runner conectado
  e agente de discover configurado.
- Pelo menos três ideias: uma em refinamento com conversa longa (mais alta que a janela), uma fechada
  com entrega e uma descartada.

## Testes automatizados

```bash
cd frontend
npm test -- src/pages/IdeaChatPage.test.tsx
npm run typecheck
```

Esperado: todos verdes. Os testes devem cobrir, no mínimo:

- As ações (Fechar ideia, Descartar, Revisar PRD, Ver Entrega) ficam dentro da região
  `complementary` "Detalhes da ideia" e não aparecem no `<header>`.
- O card mostra o status e as datas "Criada em" / "Atualizada em" formatadas.
- Ao trocar a ideia retornada (ex.: nova mensagem com `updated_at` maior, ou status `closed`), o card
  reflete o novo valor sem remontar a página.
- Regressão: os testes existentes (fechar, PRD gerado, descartar com confirmação, cancelar descarte,
  somente leitura) passam com os seletores ajustados.

## Validação manual

| # | Cenário | Passos | Esperado |
|---|---------|--------|----------|
| 1 | Sticky (US1, SC-001) | Janela ≥ 1280 px, abrir a ideia de conversa longa, rolar até a última mensagem | Card visível à direita; "Fechar ideia" e "Descartar" clicáveis sem rolar para cima |
| 2 | Proporção (US1) | Mesma tela | Chat claramente mais largo que o card; card com ~280 px |
| 3 | Regras de habilitação (FR-005) | Enviar mensagem e observar durante o turno; desconectar o runner | Fechar/Descartar desabilitados durante o turno; Fechar desabilitado com runner offline (tooltip) |
| 4 | Descarte | Clicar "Descartar" com a página rolada | Diálogo cobre a tela inteira; confirmar muda o status no card para "descartada" e o chat para somente leitura |
| 5 | Datas ao vivo (US2, SC-003) | Enviar uma mensagem e aguardar a resposta | "Atualizada em" muda junto com a mensagem nova no chat |
| 6 | Ideia fechada (US2) | Abrir a ideia fechada | Card: status "fechada", datas, só "Ver Entrega" |
| 7 | Ideia descartada (US2) | Abrir a ideia descartada | Card: status "descartada", datas, sem ações |
| 8 | Conversa curta | Criar ideia nova | Duas colunas, card alinhado ao topo, sem saltos |
| 9 | Título longo | Ideia com título enorme sem espaços | Título quebra; card e chat não deslocam; sem rolagem horizontal |
| 10 | Estreito (US3, SC-004) | DevTools em 360 px, 768 px, 900 px e 901 px | ≤ 900 px: card acima do chat, uma coluna; nenhuma largura com rolagem horizontal |
| 11 | Resize preserva estado (FR-011) | Digitar no campo do chat em 1280 px e reduzir para 600 px (e voltar) | Texto digitado e conversa intactos |
| 12 | Janela baixa | Altura ~500 px, forçar erro de descarte | Conteúdo do card rola dentro dele; nada fica inalcançável |
| 13 | Sidebar recolhida/expandida | Alternar a sidebar do projeto | Colunas se ajustam; card continua sticky |
