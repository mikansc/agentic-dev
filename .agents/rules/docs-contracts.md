---
trigger: always_on
description: Contratos documentados em UCs e USs devem ser derivados do código e dos testes, não de prosa de especificação.
---

# Contratos de documentação (UCs/USs)

Casos de uso em `docs/use-cases/` e user stories em `docs/user-stories/` documentam contratos
observáveis no código. O código e os testes são a fonte de verdade; a especificação em prosa não
prevalece sobre eles.

## Fonte de verdade por tipo de fato

- **Status HTTP e códigos de erro:** handler da rota (`backend/app/api/v1/`), `raise` no serviço
  (`backend/app/services/`) e teste de backend que afirma o comportamento.
- **Campos de request/response:** builder real do chamador (`frontend/src/**`,
  `mcp-server/agentic_mcp/tools/*.py`) e schema Pydantic correspondente.
- **Coluna física:** `mapped_column("...", ...)` no modelo SQLAlchemy e migração Alembic; não use
  o nome do atributo ORM como nome da coluna.
- **Regra de validação:** função validadora e seus testes.
- **Semântica de falha/rollback:** ramos de exceção do serviço e testes que cobrem cada ramo.

## Rastreabilidade

- Toda linha da tabela `Fluxos de Exceção e Erros` e toda RN que afirme status, código, campo,
  coluna ou regra de validação deve citar o `path:line` ou o teste que a comprova, inline ou na
  linha `Arquivos de Referência no Código` / `Referências no Código`.
- Todo caminho citado nas linhas de referência deve existir no repositório; o gate
  `mcp-server/tests/contract/test_docs_contracts.py` valida essa existência.

## Correção de revisão

- Ao corrigir um apontamento sobre contrato, reler a seção inteira (tabela de exceções + RNs) e
  o par UC/US contra o mesmo ramo de código; não alterar apenas a linha apontada.
- Confirmar que o mesmo fato não aparece divergente em outro documento (UC/US, README ou ADR).

## Checklist de saída de PR de docs

- Para cada endpoint/tool documentado, confrontar a tabela de exceções com os `raise` da
  rota/serviço e com os testes que os cobrem.
- Para cada payload, confrontar com o builder real do chamador.
- Para cada tabela, confrontar as colunas físicas com modelos e migrações.
- Verificar se os caminhos de referência existem e se índices e contagens (por exemplo, total de
  tools MCP) estão atualizados.
