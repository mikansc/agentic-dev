# Contract: UI dos épicos

Styled Components, sem Tailwind. Textos em pt-BR.

## Navegação

- Item "Entregas" da navegação vira **"Épicos"**: `/projects/:id/epics` (Ativos) e `/projects/:id/epics/archive` (Arquivo).
- Página do épico: `/projects/:id/epics/:epicId/:tab`, `tab ∈ {produto, tecnico, tarefas}`, padrão `produto`.
- Confirmar ideia no Discover navega para `/epics/:epicId/produto`.
- Configurações do projeto: sai a aba de fases; "Pipelines" mostra Discover, Técnico e Geração de cards; "Geral" ganha "Diretório de ADRs".

## Cabeçalho do épico

Título, objetivo, badge de estado (Planejamento, Preparando, Falha na preparação, Em execução, Aguardando merge, Concluído, Arquivado), links para a feature branch e o PR de feature (com estado), ações Arquivar/Excluir como hoje.

## Aba Produto

PRD em Markdown; "PRD aprovado por X em D"; editar PRD só em Planejamento.

## Aba Técnico

1. **Sem conversa técnica**: estado vazio com "Iniciar refinamento técnico" (desabilitado sem runner, com aviso como no Discover). Épico migrado mostra o texto técnico legado acima.
2. **Rodada aberta**: chat do Discover (`ChatThread`, `ChatInput`, `QuestionCard`, `ThinkingIndicator`, "Interromper") + botão "Fechar refinamento". A mensagem `REVIEW_SCOPE` aparece como card de sistema "Rodada de revisão: D2, D5" com os comentários. Lista de decisões visível em modo leitura ao lado/abaixo.
3. **Sem rodada aberta**: resumo arquitetural + **lista de decisões** + barra de aprovação. Link "Ver conversa" abre o histórico do chat.

### Linha de decisão

- Chave e título; requisitos (chips `RF-03`, ou "Transversal"); descrição, trade-offs e impactos recolhíveis; "Ver ADR" se houver.
- Seletor segmentado **Aprovado | Revisar** (padrão Aprovado). Revisar abre textarea "O que te incomoda? (opcional)".
- Selo **"alterada nesta rodada"** quando `changed_in_round_seq` = última rodada, com "Ver diferenças" (diff por linha entre `previous` e `current`).
- "Histórico (N versões)" abre as versões anteriores.

### Barra de aprovação

- Botão único: **"Aprovar épico"** (nenhuma em Revisar) ou **"Enviar N para revisão"**.
- "Aprovar épico" abre diálogo com seletor de quadro (padrão pré-selecionado) → confirma.
- Épico já aprovado: texto "Aprovado por X em D"; marcar Revisar mostra aviso "Enviar invalida a aprovação; os cards existentes não mudam".
- Rascunho das escolhas no `localStorage` (`epic:<id>:rev:<n>`), descartado ao enviar ou quando a revisão muda.
- `conflito/technical_changed` → aviso "O épico técnico mudou; recarregue" com botão.

## Aba Tarefas

- Progresso: barra `done/total`, contagem por coluna (agrupada por quadro).
- "Abrir no Kanban" → quadro alvo com `?epic=<id>`.
- Estado Preparando: passos "Criando branch e ADRs" → "Gerando cards", com logs do job.
- Falha na preparação: motivo + "Tentar de novo".
- "Gerar cards para as mudanças" quando a aprovação mais recente tem decisões alteradas desde a última geração.

## Kanban

- Filtro por épico (chip removível "Épico: <título>") a partir de `?epic=`.
- Card de épico mostra o título do épico, link do PR e, no detalhe, requisitos e decisões com links para a aba Técnico (`#D2`).
- Card devolvido por conflito mostra o aviso do handoff.
