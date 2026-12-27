# ADR: Catálogo único das ações do Agentic Dev

## Contexto
As operações do servidor MCP (`mcp-server/agentic_mcp/tools/`, 79 antes do épico e 80 com `list_agent_actions`) não têm outra classificação além das anotações MCP (`READ_ONLY`, `WRITE`, `DESTRUCTIVE`). O PRD pede três coisas: grupos selecionáveis por agente, bloqueios fixos e ações novas desligadas por padrão. Backend, runner e servidor MCP precisam concordar sobre os nomes das operações.

## Decisão
`contracts/agent-actions.json` lista cada operação com `group` (consulta, cards, movimentacao, execucao, epicos, discover, notas) ou `blocked` com `reason` (irreversivel, configuracao, aprovacao). O backend usa o arquivo para validar a seleção, servir o catálogo e calcular a lista de ações negadas.

O catálogo cobre as 80 operações: 7 grupos selecionáveis e as bloqueadas com motivo. O backend o serve em `GET /api/v1/agent-actions` (`backend/app/api/v1/agent_actions.py`).

Gates:
- o mcp-server falha se uma ferramenta registrada não estiver no arquivo;
- o runner falha se a sua lista de bloqueadas divergir do arquivo;
- o backend falha com nome repetido ou grupo desconhecido.

## Consequências
- Toda ação nova exige classificação no mesmo PR.
- O runner mantém uma cópia codificada das bloqueadas, porque é instalado à parte.
- A migração da virada congela uma cópia do catálogo, conferida contra o arquivo nos testes.
- O arquivo precisa entrar na imagem do backend.

## Alternativas
- Anotações no servidor MCP: backend e runner não importam o servidor.
- Grupos pelos módulos Python: os módulos misturam leitura, escrita e configuração.
- Lista só no runner: o cadastro não conheceria os grupos.