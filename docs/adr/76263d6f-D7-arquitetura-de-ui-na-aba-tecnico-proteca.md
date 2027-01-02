# ADR: Experiência da seção de contexto técnico, máquina de concorrência de rascunhos e diálogo de confirmação

## Contexto
A aba **Técnico** do épico atende três estados principais: antes do início (`StartRefinement`, podendo coexistir com `"Texto técnico anterior"` de épicos legados), com rodada aberta (`OpenRound`) e entre rodadas/após aprovação (`Refined`), além do bloqueio temporário quando o produto está em revisão (`product_in_review`). Múltiplas pessoas podem preparar notas, anexos e links ao mesmo tempo em que alguém abre o diálogo para iniciar o refinamento técnico.

## Decisão
1. Renderizar `EpicTechnicalContextSection` nos três estados da `TechnicalTab` (editável apenas quando `!technical_conversation_id && status === 'planning' && !archived_at && !product_in_review`; somente leitura nos demais), sempre separado de `"Texto técnico anterior"` e acima/fora do `TechnicalChat`, dobrando em `<Disclosure>` abaixo de `lg` (aberto enquanto editável, recolhido após iniciado).
2. Desacoplar os subcomponentes visuais de arquivos, links e modal `<Markdown variant="untrusted">` do Discover para compartilhamento direto entre `IdeaContextSection` e `EpicTechnicalContextSection`.
3. Implementar `useEpicTechnicalNotesEdit` com salvamento explícito sobre `expected_revision`: um único reenvio silencioso quando `409 technical_context_changed` ocorrer sem mudança em `notes`; exibição de conflito lado a lado quando `notes` tiver mudado; e preservação em `lostDraft` somente leitura se o épico iniciar ou entrar em revisão de produto durante a digitação.
4. Tornar `StartTechnicalRefinementDialog` o único gatilho de `api.startTechnical` na interface: exibe resumo expansível do PRD, notas, arquivos e links, avisos de congelamento e segredos, detecta atualização de `technical_context_revision` em tempo real pedindo nova confirmação e mantém erros de pré-condição visíveis dentro do diálogo sem descartar nem congelar nada.

## Consequências
- Consistência visual, responsiva e textual (`pt-BR`) com o fluxo já validado no Discover (`RNF-04`).
- Zero perda silenciosa de texto digitado ou disparo com resumo obsoleto sob concorrência (`RF-17`, `RNF-05`).
- Conformidade integral com as regras ESLint do design system (`components/ui/`).

## Alternativas
- **Duplicar componentes de upload/links/modal do Discover para Épicos:** descartada por duplicar regras de acessibilidade, foco pós-exclusão e formatação.
- **Bloquear o botão de início no frontend consultando acesso GitHub previamente:** descartada como bloqueio rígido único porque a verificação autoritativa de `require_dispatch_access` no backend já devolve erro claro em `pt-BR` exibido no próprio diálogo de confirmação sem efeitos colaterais.