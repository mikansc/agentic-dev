# WebSocket Contract: eventos de entrega para `/ws/clients`

Só muda o canal Cloud → Frontend. O protocolo do runner (`/ws/runners`) **não muda**: nenhuma mensagem nova e nenhuma versão nova.

## `DELIVERY_UPDATED` (alterado, retrocompatível)

```json
{ "type": "DELIVERY_UPDATED", "delivery_id": "…", "phase": "execution", "archived": true }
```

- O campo novo é `archived: bool`. Ele é sempre enviado, também nas atualizações que já existiam (edição e aprovação de etapa, avanço de fase).
- É enviado ao arquivar e ao desarquivar.
- O cliente invalida as consultas `deliveries(projectId)`, `archivedDeliveries(projectId)`, `delivery(projectId, id)` e `board(projectId)`.

## `DELIVERY_DELETED` (novo)

```json
{ "type": "DELIVERY_DELETED", "delivery_id": "…" }
```

- É enviado depois do commit da exclusão, para todos os clientes do projeto.
- O cliente:
  - invalida as mesmas consultas acima;
  - remove do cache `delivery(projectId, id)` e `deliveryCards(id)`;
  - se a entrega estava selecionada, volta para a lista (aba Ativas ou Arquivo, a que estava aberta).

## Testes

`backend/tests/test_websocket_protocol.py` precisa cobrir os dois casos:
- o arquivamento emite `DELIVERY_UPDATED` com `archived: true`;
- a exclusão emite `DELIVERY_DELETED`.
