# ADR: Resumo do contexto técnico no relatório consolidado e schema v4 de report_snapshot

## Contexto
O relatório consolidado do épico serve tanto à consulta em tempo real de épicos ativos quanto ao registro congelado e imutável (`epics.report_snapshot`) de épicos arquivados, inclusive para impressão. O PRD determina auditar as notas livres e o inventário de arquivos (nome, tamanho e autor) e links (título, endereço, descrição e autor) sem carregar nem persistir o texto integral dos arquivos anexados, preservando intactos os relatórios de épicos arquivados antes desta entrega.

## Decisão
1. Estender `EpicReport` com `technical_context: TechnicalContextReport | None = None` contendo `notes`, `files` (metadados e `created_by` resolvido como string de exibição do autor) e `links` (metadados e `created_by`), sem campo `content`.
2. Preencher `technical_context` como `None` quando o épico não tiver notas, arquivos nem links, e consultá-lo em `build_report` com duas queries fixas sobre metadados (mantendo `EpicTechnicalContextFile.content` sob `deferred_raiseload`).
3. Incrementar `SNAPSHOT_SCHEMA_VERSION` de `3` para `4` em `epic_archive.py` e registrar a versão `4` em `SNAPSHOT_SCHEMAS`, sem alterar `epics.report_snapshot` existentes (`v1`–`v3`).
4. Renderizar a seção **Contexto pré-refinamento técnico** em `EpicReport.tsx` (com `<Markdown variant="untrusted">` para notas e `SmartLink external` para links) apenas quando `report.technical_context` estiver presente.

## Consequências
- Leitura leve (`O(1)` queries, sem `content`) tanto no relatório ativo quanto na geração do snapshot.
- Imutabilidade total dos épicos arquivados anteriormente (`v1`–`v3`), que continuam abrindo sem a nova seção.
- Autoria de arquivos e links fica congelada como texto legível no snapshot v4, sobrevivendo a alterações futuras de conta.

## Alternativas
- **Persistir `content` dos arquivos no `report_snapshot`:** descartada por custo de armazenamento, lentidão de leitura e vedação expressa do `RF-14`.
- **Manter `SNAPSHOT_SCHEMA_VERSION = 3` sem versionar a adição:** descartada para manter rastreabilidade explícita da evolução do contrato de auditoria.