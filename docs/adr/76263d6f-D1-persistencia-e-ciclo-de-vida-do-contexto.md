# ADR: Persistência do contexto pré-refinamento técnico no agregado Epic

## Contexto
O produto já possui anexos Markdown e links de referência para ideias de produto em estado `awaiting` (`discover_idea_files` e `discover_idea_links`, vinculados a `discover_ideas`). No refinamento técnico de épicos, contudo, a conversa técnica (`DiscoverIdea` com `kind = 'technical'`) só existe a partir do início do refinamento (`start_technical`) e é arquivada (`archived_at`) quando o produto é reaberto no Discover e um novo PRD é confirmado (`_reconfirm` → `archive_technical`). O PRD exige preparar contexto técnico antes do início sem acionar agentes, mantê-lo independente da ideia de origem, congelá-lo após o início, reabri-lo intacto após reconfirmação de PRD e nunca carregar o texto integral dos arquivos na abertura da aba Técnico ou do relatório.

## Decisão
Modelar o contexto pré-refinamento técnico no agregado `Epic`:
1. Adicionar em `epics` as colunas `technical_context_notes` (`Text`, opcional, até 20.000 code points) e `technical_context_revision` (`Integer`, `server_default='0'`).
2. Criar `epic_technical_context_files` e `epic_technical_context_links` com `epic_id` (`ForeignKey('epics.id', ondelete='CASCADE')`), `created_by_id` (`ON DELETE SET NULL`), `UniqueConstraint('epic_id', 'name_key')`, `UniqueConstraint('epic_id', 'url_key')` e `content` em `epic_technical_context_files` marcado com `deferred=True, deferred_raiseload=True`.
3. Derivar o congelamento sem flag redundante: o contexto é editável exclusivamente quando `epic.archived_at IS NULL`, `epic.status == 'planning'`, `epic.product_review_at IS NULL` e não existe `DiscoverIdea(epic_id=epic.id, kind='technical', archived_at=None)`.
4. Em `epic_archive.delete_epic`, executar `DELETE` explícito nas duas tabelas filhas antes de remover o `Epic`, garantindo comportamento idêntico em PostgreSQL e SQLite.

## Consequências
- O preparo em lote funciona imediatamente após `create_epic` ou `confirm_idea`, sem criar conversas técnicas vazias nem alterar a semântica de `technical_conversation_id == null`.
- Quando `_reconfirm` arquiva a tentativa técnica anterior e limpa `product_review_at`, o contexto técnico existente volta automaticamente a ficar editável sem cópia de blobs.
- `deferred_raiseload=True` impede acidentalmente carregar até 200.000 caracteres em `GET /epics/{id}` ou `GET /epics/{id}/report`.

## Alternativas
- **Pré-criar `DiscoverIdea(kind='technical', status='awaiting')` na criação do épico:** descartada por exigir duplicação de arquivos/links a cada reabertura de produto e impactar todas as leituras que tratam a ausência de `DiscoverIdea` ativa como refinamento não iniciado.
- **Tabelas únicas polimórficas para ideias e épicos:** descartada por exigir `CHECK` condicional de duas FKs anuláveis e índices parciais desnecessários.