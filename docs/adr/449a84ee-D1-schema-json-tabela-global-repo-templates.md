# ADR: Modelo de dados, validação JSON e interpolação de templates de repositório

## Contexto
O sistema precisa manter um catálogo global de templates de repositório em JSON (`RF-01`), com seed inicial protegido `"em branco"` (`RF-02`), CRUD completo (`RF-03`) e validação estrita contra estruturas inválidas e path traversal (`RNF-05`), mantendo compatibilidade com SQLite (testes/dev) e PostgreSQL (produção).

## Decisão
Armazenar cada template na tabela `repo_templates` com colunas escalares para identidade/proteção (`id`, `name` único, `description`, `is_builtin`, timestamps) e coluna `definition` em `JSONType` contendo `parameters`, `files` e `project_defaults`. Validar integralmente via Pydantic (`extra='forbid'`), restringindo caminhos de `files` a caminhos POSIX relativos sem `..`, `.`, `\` ou `.git/`, e aplicando interpolação `{{variavel}}` por substituição lexical simples (regex). O seed de `"em branco"` roda de forma idempotente em `_control_plane()` no startup.

## Consequências
- **Positivas**: Edição e validação atômica do JSON; zero risco de injeção de template (SSTI); compatibilidade imediata com SQLite e PostgreSQL; `"em branco"` sempre presente e imutável em nome/exclusão.
- **Negativas**: Não suporta condicionais nem loops dentro de arquivos de template; alterações estruturais futuras no schema JSON exigirão versionamento leve ou migração de dados.

## Alternativas
- **Jinja2 sandboxed**: Maior expressividade, mas aumenta superfície de ataque e complexidade de mensagens de erro.
- **Tabelas relacionais para parâmetros e arquivos**: Mais joins e atrito ao editar/exportar o template como documento JSON único.