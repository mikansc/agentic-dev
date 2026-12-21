# ADR: Período de conclusão em dias locais, com fuso IANA

## Contexto
O RF-09 pede “De” e “Até” inclusivos, pelo dia local do usuário, sobre `archived_at`, que é gravado em UTC. A tela de consumo (`GET /usage/summary`) já resolve o mesmo problema com datas e fuso.

## Decisão
- `from` e `to`, no formato `YYYY-MM-DD`, ambos opcionais.
- `tz`, fuso IANA, obrigatório com qualquer data.
- O backend converte o intervalo para UTC com `ZoneInfo`: de `from` às 00:00 até o dia seguinte a `to` às 00:00, fim exclusivo. A conversão de `services/usage.py` vira uma função comum.
- `from` depois de `to`, fuso desconhecido ou data fora do intervalo convertível para UTC: 422.

## Consequências
- Limites inclusivos e horário de verão corretos, com o mesmo contrato do consumo.
- O frontend precisa impedir “De” depois de “Até” antes de enviar, com `min`/`max` nos campos e uma mensagem junto a eles.
- Um link aberto em outro fuso usa o fuso de quem abre.

## Alternativas
- Instantes ISO calculados no navegador: backend mais simples, mas contrato menos explícito e diferente do padrão.
- Inverter as datas automaticamente: esconde erro de digitação.