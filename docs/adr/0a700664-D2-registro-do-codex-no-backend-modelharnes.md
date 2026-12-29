# ADR: Codex como tipo de execução CLI sem perfil de provedor

## Contexto
O Catálogo de Modelos usa um registro declarativo (`HARNESS_REGISTRY`) para definir, por tipo de execução, a política de perfil, a saída estruturada e os esforços aceitos. O PRD exige que o Codex use só o login local, fique fora das chamadas internas da plataforma e seja listado nos agentes.

## Decisão
Criar `ModelHarness.CODEX` (`codex`) com `kind=cli`, `profile_policy=none`, `allowed_providers` vazio, `supports_structured_output=False`, escala de esforço própria e `min_protocol=23`, rotulado "CLI Codex (codex)".

## Consequências
- O contrato da API ganha o valor `codex` no enum de tipo de execução (aditivo).
- O formulário, as Configurações Globais, o Testar extração e os seletores de agente se ajustam sozinhos pelo registro.
- Não há migração: a coluna `harness` é `String(40)`.

## Alternativas
- **Perfil OpenAI opcional:** permitiria chave centralizada, mas é fora de escopo e traria um fluxo de credenciais novo.
- **Reaproveitar o tipo `agy` com variante:** misturaria comportamentos e quebraria a regra de unicidade `(harness, identifier)`.