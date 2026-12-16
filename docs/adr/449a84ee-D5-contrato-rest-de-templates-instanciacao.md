# ADR: Contratos REST de templates, criação via template e catálogo de .gitignore/licenças

## Contexto
É necessário expor CRUD global de templates (`RF-01`, `RF-03`), instanciação acoplada de repositório + projeto sem alterar `POST /api/v1/projects` (`RF-06` a `RF-09`) e opções de `.gitignore`/licença suportadas pela API do GitHub (`RF-02`, `RF-06`).

## Decisão
Criar `/api/v1/repo-templates` para gestão do catálogo (acessível a usuários autenticados com escrita), `POST /api/v1/projects/from-template` para instanciação (aceitando `template_id` ou `template_name` com default `"em branco"` e retornando `{project, repository, warnings}`) e `GET /api/v1/github/repo-options` com consulta dinâmica ao GitHub + cache em memória de 24h + fallback estático.

## Consequências
- **Positivas**: Contrato ergonômico tanto para UI quanto para MCP; zero regressão em `POST /api/v1/projects`; lista de `.gitignore`/licenças sempre atualizada e resiliente a falhas do GitHub.
- **Negativas**: Cache em memória é por processo (adequado à arquitetura single-worker do projeto, `ADR-0009`).

## Alternativas
- **Lista hardcoded no frontend**: Zero chamadas extras ao GitHub, mas exige deploy para acompanhar novas linguagens/licenças.
- **Sub-rota `/repo-templates/{id}/instantiate`**: Exige resolução prévia de UUID mesmo para o template padrão `"em branco"`.