# ADR: Regras e recusas do título da ideia

## Contexto
O título aceita até 120 caracteres, não pode ficar em branco, descarta espaços nas pontas e pode repetir o de outras ideias (RF-05). Tela e assistentes precisam receber as mesmas recusas (RNF-05). O PRD deixou em aberto o que fazer com texto colado em várias linhas.

## Decisão
O serviço normaliza o título: quebras de linha e tabulações viram um espaço e as pontas são removidas. Depois recusa, com `422 idea_title_invalid` e mensagem em pt-BR, outros caracteres de controle, título vazio e título acima de 120 code points. Nada é cortado. Títulos repetidos são permitidos. O Pydantic só limita o tamanho do payload. A tela aplica a mesma normalização na colagem e conta code points.

## Consequências
- Tela e MCP recebem o mesmo código e o mesmo texto.
- Os contratos ganham um código de erro novo.
- Títulos não podem ter quebras de linha.

## Alternativas
- **Recusar quebras de linha.** Mais atrito na colagem.
- **Manter só a primeira linha.** Corta sem avisar.
- **Validar no Pydantic.** Sem código estável e com mensagens em inglês.

## Notas de implementação
- `normalize_idea_title` (`backend/app/services/discover.py`) troca sequências de `\r`, `\n` e tabulação por um espaço, recusa outros caracteres de controle (categoria `Cc`) antes de aparar, e recusa vazio ou acima de `IDEA_TITLE_MAX` (120) com `IdeaTitleInvalidError` (`idea_title_invalid`, `422`). O motivo (`empty`, `too_long`, `control`) vai só para o log.
- Teste: `backend/tests/test_discover_api.py`, `test_rename_accepts_and_normalizes_the_title` e `test_rename_refuses_an_invalid_title_whole`. A tela aplica a mesma normalização na colagem (`frontend/src/components/discover/ideaState.ts`).
