# ADR: Análise de remedição de consumo somente leitura

## Contexto
Os quatro planos seguintes da #501 precisam ser avaliados contra uma linha de base medida, sempre com os mesmos critérios. O estudo original foi feito fora do repositório, e o método dele não está codificado. O PRD pede um relatório completo, comparável, só com agregados, fora da interface e executado por quem opera a instância. Ele também pede a reprodução dos totais do estudo ou a explicação das diferenças.

## Decisão
- Um módulo `app.analysis.remeasure`, executado com `uv run python -m`, lê o banco da instância numa transação somente leitura e gera Markdown (padrão) ou JSON.
- Os parâmetros são projeto, período com zona e `--recorded-before`, que reproduz o corte de uma leitura anterior. O relatório imprime o corte e a cobertura.
- As medidas do estudo e as novas seguem fórmulas documentadas em `docs/runbooks/remedicao-de-consumo.md`. A releitura é calculada nos dois métodos.
- As medidas novas usam só chamadas com instrumentação nova.
- A saída é determinística, sem conteúdo bruto.

## Consequências
- Cada remedição é reproduzível e comparável.
- Não há superfície nova no produto nem permissão nova.
- Exige acesso de operação ao banco.
- O método do estudo precisa ser trazido para o runbook antes da implementação.

## Alternativas
- Scripts SQL soltos: sem testes.
- Endpoint ou tela: viola o RF-36.
- Notebook: não é reproduzível.
- Ferramenta MCP: fora do escopo.

## Notas de implementação
- O módulo é `backend/app/analysis/remeasure.py`; o método e as fórmulas estão em `docs/runbooks/remedicao-de-consumo.md`.
- O passo não informado pelo provedor (`f8e061c6-D6`) é ignorado nas medidas por passo e nunca altera os totais por execução.
