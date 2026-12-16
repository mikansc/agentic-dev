# ADR: Contrato MCP para catálogo e instanciação de repositórios por template

## Contexto
Usuários de clientes MCP precisam descobrir templates disponíveis e criar repositório privado + projeto numa única chamada sem quebrar `create_project` (`RF-11`, `US-05`) e sem qualquer exposição do PAT pessoal (`RNF-01`).

## Decisão
Adicionar `list_repo_templates` (`READ`) e `create_project_from_template` (`WRITE`) num novo módulo `agentic_mcp/tools/templates.py`, mantendo `create_project` inalterada e restringindo o escopo MCP à descoberta e instanciação (sem CRUD de templates nem gerenciamento de PAT).

## Consequências
- **Positivas**: Contrato enxuto, seguro e retrocompatível; `list_repo_templates` informa exatamente os `parameters` esperados sem inflar o contexto do LLM com o conteúdo bruto de todos os `files`; erros `403`/`409`/`422`/`503` herdam automaticamente a tradução em `agentic_mcp/client.py`.
- **Negativas**: Cadastro/edição de templates continua exigindo a interface web ou chamadas diretas à API REST.

## Alternativas
- **Expor CRUD completo de templates no MCP**: Útil para automação de plataforma, mas adiciona 3 tools de escrita/destrutivas fora da necessidade central de `US-05`.