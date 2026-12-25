# ADR: Compatibilidade e melhor esforço da instrumentação de tokens

## Contexto
Runners e instância são atualizados de forma independente. O PRD exige que qualquer ordem de atualização funcione sem interromper execuções (RNF-02) e que uma falha de captura nunca faça uma execução falhar (RNF-03). O protocolo já aceita campos aditivos sem subir a versão.

## Decisão
- Os campos novos são opcionais, ignorados por quem não os conhece e validados de forma tolerante (inválido vira `None`). O protocolo continua na versão 18.
- No Runner, cada captura nova é isolada e degrada para o comportamento atual em caso de erro.
- Na instância, a gravação continua em savepoint.

## Consequências
- Não há atualização coordenada.
- Runners antigos produzem “origem não identificada” e nenhum tamanho de prompt.
- Um dado malformado perde só o próprio campo.

## Alternativas
- Protocolo v19: força atualização coordenada.
- Negociação de capacidades: complexidade sem ganho.