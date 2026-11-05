# ADR: Catálogo de modelos da instância

## Contexto

O modelo do agente é um texto livre em `Agent.model`. Não há padronização nem nome semântico, e o sistema não tem entidade de conta.

## Decisão

Criar a tabela `model_catalog`, sem vínculo com projeto, com `title` e `identifier` únicos e `harness` obrigatório. A API aceita somente `claude` em `harness`, e esse valor não vai ao runner.

## Consequências

Todos os projetos compartilham os mesmos modelos. Os dados ficam prontos para outros harnesses, mas o campo não tem efeito por enquanto.

## Alternativas

- JSON em `app_settings`: sem FK nem unicidade no banco.
- Catálogo por projeto ou por usuário: criaria referências invisíveis para outras pessoas.