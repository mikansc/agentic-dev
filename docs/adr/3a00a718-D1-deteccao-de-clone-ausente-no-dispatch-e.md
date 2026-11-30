# ADR: Detecção de clone ausente no dispatch

## Contexto
O roteamento por solicitante (ADR D1, D17) escolhe runners que reportaram o `owner/repo`. Hoje `ConnectionManager.candidates()` cai em todas as máquinas do dono quando nenhuma tem o clone, e o job falha no runner. O PRD exige distinguir "sem runner online" (`queued`) de "runner online sem o projeto" (`waiting_clone`).

## Decisão
O backend detecta a falta do clone no dispatch. `candidates()` devolve só as máquinas que servem o projeto. Um predicado novo `needs_clone(owner_id, project_id)` indica runner online sem clone. Card, preparação de épico e turno de discover consultam o predicado antes de escolher o runner e, quando verdadeiro, entram em `waiting_clone`.

## Consequências
O runner nunca recebe job que não consegue executar. O comportamento de falhar no runner com orientação de clonar desaparece. Testes do fallback são reescritos. O `drain_queue` deixa de promover cards sem clone.

## Alternativas
- Manter o fallback: não separa as duas situações e não permite confirmação.
- Detecção no runner: exige enviar jobs inexecutáveis e contraria a decisão de detectar no backend.