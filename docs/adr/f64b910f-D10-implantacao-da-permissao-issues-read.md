# ADR: Permissão Issues: Read no GitHub App

## Contexto

O App hoje pede apenas **Email addresses: Read** e **Metadata: Read**. Ler issues com o token do usuário exige ampliar essa lista, e cada instalação precisa aprovar [a validar].

## Decisão

Adicionar **Issues: Read** e liberar o código sem esperar todas as aprovações. Instalações pendentes veem na modal o que falta.

## Consequências

O App passa a ter acesso de leitura a issues. Durante a transição, há instalações com comportamentos diferentes. A documentação de deploy muda.

## Alternativas

- Bloquear o deploy até todas as aprovações: experiência uniforme, com atraso fora do nosso controle.
- Buscar pelo runner com `gh`: dispensa a permissão, já foi rejeitado no PRD e contraria RNF-05.