# ADR: Branch de feature, ADRs e PR por repositório

## Contexto
Hoje a branch de feature, as ADRs e o PR em rascunho existem num único repositório, e todo card de épico parte da branch de feature. O PRD pede isso só nos repositórios afetados (RF-12), e que cards em repositórios sem branch partam da branch base (RF-20).

## Decisão
- O mesmo nome de branch (`epics.feature_branch`) em cada repositório afetado, criada a partir da branch base do vínculo.
- ADRs das decisões do repositório e das de nível do projeto no `adr_dir` do vínculo, com o nome de arquivo inalterado.
- Um PR em rascunho por repositório, com `Closes #N` só das issues dos cards daquele repositório.
- O card parte da branch de feature do seu repositório quando ela existe e faz merge nela; senão, parte da branch base e abre PR contra ela.
- A reaprovação prepara repositórios novos e atualiza as ADRs nos existentes; repositórios que saem do conjunto ficam intocados.

## Consequências
- Cada repositório tem histórico de decisões próprio e PR independente; o merge dos PRs de feature na branch base continua manual, por repositório.
- Um repositório que saiu do conjunto mantém o PR aberto até o usuário fechá-lo.

## Alternativas
- Nomes de branch diferentes por repositório: correlação pior.
- Apagar branches de repositórios que saíram: destrutivo.