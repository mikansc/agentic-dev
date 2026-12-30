---
trigger: always_on
description: Contratos documentados em UCs/USs, README/PRODUCT e contratos de specs devem ser derivados do código e dos testes, não de prosa de especificação.
---

# Contratos de documentação (UCs/USs, README/PRODUCT e specs)

Casos de uso em `docs/use-cases/`, user stories em `docs/user-stories/`, `README.md`, `PRODUCT.md` e
contratos em `specs/**/contracts/` documentam contratos observáveis no código. O código e os testes são
a fonte de verdade; a especificação em prosa não prevalece sobre eles.

## Comportamento presente no branch

- A documentação descreve apenas comportamento presente no branch atual. Feature entregue só por
  API/MCP deve dizer explicitamente que não há UI; não cite botão, ícone ou tela de branch ainda não
  integrado.

## Fonte de verdade por tipo de fato

- **Status HTTP e códigos de erro:** handler da rota (`backend/app/api/v1/`), `raise` no serviço
  (`backend/app/services/`) e teste de backend que afirma o comportamento.
- **Dois 422 distintos:** `422 validation_error` vem de `ValidationFailed` (`status_code = 422`,
  `code = "validation_error"` em `backend/app/services/errors.py`), serializado por
  `domain_error_handler` em `backend/app/main.py`. O 422 nativo do FastAPI
  (`RequestValidationError`, tratado por `validation_error_handler` em `backend/app/main.py`) devolve
  `{"detail": [...]}` sem `code`. Documente cada um em linha própria e só atribua o código
  `validation_error` ao primeiro.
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
- Todo caminho citado nas linhas de referência deve existir no repositório; os gates
  `mcp-server/tests/contract/test_docs_contracts*.py` validam essa existência e que códigos de
  erro explícitos em `specs/**/contracts/` existem em `backend/app/services/errors.py`.

## Tools MCP citadas em docs vivos

- `README.md`, `PRODUCT.md`, `mcp-server/README.md`, UC037 e US039 só podem citar, entre crases, tools
  que existem no catálogo do `mcp-server`; o gate `test_living_docs_cite_only_existing_mcp_tools`
  (`mcp-server/tests/contract/test_tools.py`) falha com `arquivo:linha: nome`.
- Ao remover ou renomear uma tool, inclua o nome antigo em `REMOVED_MCP_TOOLS` e remova-o dos docs
  vivos. Identificadores que não são tools entram em `NON_MCP_DOC_IDENTIFIERS`, com motivo.

## Correção de revisão

- Ao corrigir um apontamento sobre contrato, reler a seção inteira (tabela de exceções + RNs) e
  o par UC/US contra o mesmo ramo de código; não alterar apenas a linha apontada.
- Confirmar que o mesmo fato não aparece divergente em outro documento (UC/US, README, `PRODUCT.md`,
  ADR ou `specs/**/contracts/`).
- Ao corrigir um código de erro ou campo, conferir também `specs/**/contracts/` do mesmo épico.

## Evidências exigidas por critérios de aceite

- Evidência exigida por critério de aceite (EXPLAIN, benchmark, medições, contagens ou saídas
  solicitadas) é entregável do PR: publique a saída relevante no corpo ou em comentário do PR, com o
  comando e o ambiente usados, e nunca cite um caminho em `.agentic-tmp/` como local da evidência.
- `.agentic-tmp/` é apenas rascunho temporário e não é entregável; o corpo do PR não pode afirmar
  que a evidência existe ali.
- Na revisão, PR cujo corpo apenas aponte um caminho em `.agentic-tmp/` como evidência é rejeitado
  até que a saída bruta seja publicada no corpo do PR ou em comentário.

## Checklist de saída de PR de docs

- Para cada endpoint/tool documentado, confrontar a tabela de exceções com os `raise` da
  rota/serviço e com os testes que os cobrem, inclusive nos contratos em `specs/**/contracts/`.
- Para todo 422 documentado, identificar a origem: `ValidationFailed` (`validation_error`, com
  `code`) ou `RequestValidationError` nativo do FastAPI (`{"detail": [...]}`, sem `code`); nunca
  atribuir `validation_error` ao 422 nativo nem juntar os dois na mesma linha.
- Para cada código de erro citado em `specs/**/contracts/`, conferir que existe em
  `backend/app/services/errors.py` e que o contrato descreve o comportamento atual.
- Para cada payload, confrontar com o builder real do chamador.
- Para cada tabela, confrontar as colunas físicas com modelos e migrações.
- Conferir que `README.md` e `PRODUCT.md` só descrevem comportamento presente no branch; quando uma
  feature não tiver UI, dizer isso explicitamente em vez de citar botão ou ícone.
- Verificar se os caminhos de referência existem e se índices e contagens (por exemplo, total de
  tools MCP) estão atualizados.
- Se algum critério de aceite exigir evidência (EXPLAIN, benchmark, medições, contagens ou saídas
  solicitadas), conferir que a saída está publicada no corpo ou em comentário do PR, com comando e
  ambiente, e que o corpo não a remete a um caminho em `.agentic-tmp/`.
