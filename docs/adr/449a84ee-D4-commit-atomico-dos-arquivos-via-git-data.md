# ADR: Provisionamento via Git Data API (commit atômico) e semântica de falhas parciais

## Contexto
O provisionamento inicial precisa criar o repositório privado com `auto_init: true`, aplicar `.gitignore`/licença, gravar múltiplos arquivos do template (`README.md`, `AGENTS.md`, regras de `graphify`/`rtk` e arquivos customizados) sem runner (`RNF-04`), bloquear duplicatas (`RF-07`) e concluir o projeto com avisos em caso de falha parcial nos arquivos (`RF-09`) ou restrição de acesso do App (`RF-08`).

## Decisão
Utilizar a Git Data API do GitHub (`ref -> commit -> tree(base_tree) -> commit -> update ref`) com retry breve para propagação do `auto_init`, gravando todos os arquivos do template num único commit atômico sobre o tree inicial. Em erro de nome duplicado (`422`), abortar com `409 repo_already_exists` trazendo `existing_repo` se acessível. Em falha após a criação do repositório (commit de arquivos) ou ausência de acesso do App em repo pessoal, persistir o `Project` com seus `project_defaults` e devolver `warnings` estruturados.

## Consequências
- **Positivas**: Histórico Git limpo (commit inicial do GitHub + 1 commit do template); sobrescrita natural de `README.md` mantendo `.gitignore` e `LICENSE`; menor consumo de rate limit em templates com vários arquivos.
- **Negativas**: Suporta apenas arquivos texto UTF-8 na criação inline de `tree` (binários exigiriam blobs em base64 numa extensão futura); requer retry curto após `auto_init: true` pela consistência eventual da API do GitHub.

## Alternativas
- **Contents API arquivo a arquivo**: Mais simples por endpoint, mas produz 1 commit por arquivo, exige `GET` prévio de SHA para sobrescrever `README.md` e deixa o repositório em estado intermediário em caso de erro no meio do loop.