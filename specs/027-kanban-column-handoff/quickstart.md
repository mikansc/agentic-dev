# Quickstart: validar o handoff entre colunas

## Pré-requisitos

- Branch criado a partir da `main` com a 026 mergeada (protocolo v4, head `0013`). A 027 entra antes da 025.
- A migração está aplicada: `cd backend && uv run alembic upgrade head`. O head esperado é `0014_card_handoffs`.
- Backend, frontend e runner (`cd runner && uv sync && uv run agentic-runner …`) estão rodando, com o runner registrado no protocolo 5.
- Há um projeto com o quadro padrão (Backlog → Doing → Review → … → Production) e ao menos um agente em Doing e outro em Review.

## Testes automatizados

```bash
cd backend && uv run pytest tests/test_handoff_schema.py tests/test_card_handoffs.py tests/test_handoff_dispatch.py tests/test_board_columns_handoff.py tests/test_ws_protocol_v5.py tests/test_migration_0014.py
```

```bash
cd runner && uv run pytest tests/test_handoff.py tests/test_executor_handoff.py
```

```bash
cd mcp-server && uv run pytest tests -k handoff
```

```bash
cd frontend && npm test -- CardHandoff BoardColumnsEditor
```

## Cenários manuais

1. **Configuração**:
   - Em Propriedades do projeto → Quadros, edite as colunas. Ligue **Produz** em Doing e **Consome** em Review.
   - Os toggles do Backlog estão desabilitados.
   - Crie uma coluna nova: o toggle **Produz** só fica disponível depois de salvar a coluna e adicionar um agente a ela.
   - Contrato: [ui.md](contracts/ui.md).
2. **Oferta do PR writer**: ao ligar **Consome** em Review aparece o aviso. Clique em **Adicionar** e confira que o pipeline de Review começa com "PR writer".
3. **Produção**:
   - Mova um card para Doing e espere o sucesso.
   - Nos logs, a resposta do último agente termina com `<handoff>{…}</handoff>`.
   - A aba Handoff mostra a v1 com origem agente.
4. **Consumo**:
   - Mova o card para Review.
   - Na aba Respostas, o run do PR writer mostra "Recebeu handoff de Doing (v1)".
   - O corpo do PR no GitHub tem o resumo, as decisões, as pendências e os riscos.
5. **Produção inválida**:
   - Troque temporariamente o prompt do último agente de Doing para "Responda apenas OK, sem bloco nenhum".
   - Rode o card de novo em Doing: o run falha com "Invalid handoff: …" e a v1 continua a mais recente.
6. **Consumo sem handoff**:
   - Crie um card novo e arraste do Backlog direto para Review.
   - O card fica com falha "Handoff indisponível…", e nenhum job aparece no runner.
   - Na aba Handoff, use **Criar handoff** (coluna Doing) e depois **Tentar novamente**: a cadeia roda com a v1 humana.
7. **Edição**:
   - Com o card parado, edite uma pendência e salve: aparece a v2 com origem humano.
   - Reinicie o primeiro agente de Review: o run registra v2.
   - Com um job rodando, o botão Editar fica desabilitado.
8. **Ciclo de vida**:
   - Mova o card de volta para Doing e cancele no meio: nenhuma versão nova.
   - Rode até o fim: aparece a v3 (ou a seguinte).
9. **MCP**:
   - `get_card_handoff(card_id="AD-12", project_id=…)` devolve as colunas com a mais recente.
   - `update_card_handoff(...)` com o card rodando retorna `conflito: …`.
10. **Runner antigo**: um runner v4 é recusado com "protocol 5 required".

## Observação sobre "última coluna que produziu"

Vale a versão gravada mais recentemente, de agente ou humano ([research R5](research.md#r5--qual-handoff-a-coluna-consome)). Editar o handoff de Doing depois de QA ter produzido faz o próximo consumidor receber o de Doing.
