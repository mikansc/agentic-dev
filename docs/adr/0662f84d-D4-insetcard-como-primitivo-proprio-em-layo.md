# ADR: InsetCard como primitivo próprio

## Contexto
BoardsSettings e IdeaReview reimplementam uma superfície elevada com borda, raio e padding. Uma delas é um link interativo; a outra é uma área de preview com altura mínima.

## Decisão
Criar `InsetCard` em `layout.tsx`, com base `surfaceRaised`, borda, raio `md`, padding `space(3)` e coluna flex. Expor `$interactive`, `$align`, `$width` e `$minHeight`. O componente é polimórfico para funcionar como `Link`.

## Consequências
As duas páginas usam a mesma superfície. O preview muda de fundo e raio, aceito como ajuste visual. A API fica disponível para o #217 sem duplicar primitivos.

## Alternativas
- Variante de `Panel`: `Panel` é a superfície padrão de conteúdo, enquanto `InsetCard` é um bloco embutido; rejeitado.
- Manter os styled locais: viola RF-01; rejeitado.
- Adicionar `$padding`/`$background`: sem uso real; rejeitado.