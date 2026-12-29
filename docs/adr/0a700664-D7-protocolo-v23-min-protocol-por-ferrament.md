# ADR: Versão mínima de protocolo por ferramenta e detecção de Runner desatualizado

## Contexto
O roteamento usa as ferramentas reportadas pelo Runner. Um Runner anterior ao Codex nunca o reporta, mesmo com o binário instalado, e o despacho hoje diria "instale a ferramenta". O PRD exige mensagens distintas para ausente e Runner desatualizado, um destaque na tela de Runners e compatibilidade total com os Runners antigos.

## Decisão
Cada `HarnessSpec` declara `min_protocol`. O protocolo sobe para v23 (aditivo, `MIN=19`). Ferramenta ausente em todas as máquinas elegíveis vira *Runner desatualizado* se alguma delas estiver abaixo do `min_protocol`, e *ausente* caso contrário. `RunnerRead.unsupported_harnesses` alimenta o destaque, filtrado pelas ferramentas que têm modelos no catálogo.

## Consequências
- Mensagens distintas e acionáveis, com falha na hora e sem fila.
- O mecanismo serve para ferramentas futuras sem campo novo.
- Runners antigos seguem conectados e executando o que conhecem.
- Um Runner v22 sem Codex recebe a orientação de atualizar, que também menciona a instalação.

## Alternativas
- **Reportar binários desconhecidos:** não cobre os Runners já instalados.
- **`supports_codex` booleano:** não escala para outras ferramentas.
- **Tratar como ausente:** orientação errada. Rejeitada.