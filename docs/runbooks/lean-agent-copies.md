# Runbook: cópias enxutas dos três agentes mais caros

Operação manual do épico "Enxugar o prompt dos agentes e aproveitar o cache" (D14, D15; RF-21 a RF-27, RNF-02,
RNF-06, US-07, US-08). Vale para **Desenvolvedor**, **Review - Orquestrador** e **Planejador**, e para nenhum outro
agente. O agente não executa a troca: quem faz cada passo é uma pessoa. O relatório
([first-turn-measurement.md](first-turn-measurement.md)) apoia a decisão; ele não decide sozinho.

Ordem do piloto (D16): este projeto primeiro, um agente por vez: **Planejador → Desenvolvedor → Review**. Só passe
ao próximo agente depois de a cópia anterior ter a validação concluída (seção 4).

## 1. Criar a cópia

1. No catálogo de agentes, abra o original e use **Duplicar**. A cópia herda ações, skills e `is_global` (D13).
2. Renomeie de `<Nome> - duplicado` para `<Nome> (enxuto)`. Mantenha o **mesmo escopo** do original: global
   continua global, de projeto continua de projeto.
3. Não mude modelo, esforço nem fallback: a única diferença entre original e cópia é o prompt. Senão a comparação
   mistura causas.
4. Não mexa no original. Ele fica ativo no catálogo até a seção 6.

## 2. Cortar o prompt da cópia

Corte só o que não muda o resultado. Em cada corte, anote o trecho retirado e o motivo (modelo da seção 7).

| Corte | Vale para |
| --- | --- |
| Duplicações: o mesmo comando dito duas vezes no prompt, ou repetido em outro trecho do próprio prompt | Todos |
| O que a plataforma já entrega: regras de workspace, instrução de handoff, veredito, contexto do card e do épico (parte fixa/variável do texto do agente) | Todos |
| O que o Claude já faz sem pedir: boas práticas gerais, "leia antes de editar", "rode os testes" sem comando específico | Todos |
| O que `CLAUDE.md`/`AGENTS.md` do repositório já dizem | **Só agentes locais (de projeto)** |

**Agentes globais** rodam em vários repositórios e não podem supor `CLAUDE.md`/`AGENTS.md`: eles **mantêm** toda
regra independente de repositório (formato do relatório, política de commit e de decisão, limites do papel). Para
um global, só os três primeiros cortes se aplicam.

Na dúvida, não corte. O custo de manter uma linha é pequeno; o de uma regressão silenciosa não.

## 3. Trocar a coluna (à mão)

1. Registre o que vale antes da troca: data de hoje (a **data da troca**), versão do original e o comando do
   relatório da seção 5 com as saídas da janela anterior.
2. No quadro, troque o agente da coluna do original para a cópia (Desenvolvedor → `Doing`, Planejador → `To Do`,
   Review - Orquestrador → `Review`). Faça só neste projeto no piloto.
3. Não rode execuções "de teste" para acelerar a contagem: só execuções reais valem.

## 4. Regras de validação

- **Mínimo:** 20 execuções da cópia **e** 14 dias (2 semanas) entre a troca e a última execução. O relatório marca
  "validação incompleta" até atingir os dois (D11).
- **Janela de comparação:** as N execuções do original imediatamente antes da troca, N = execuções da cópia, no
  mesmo projeto. Se o agente for **global**, a referência são as execuções do original em **outros projetos**.
- **Regra de piora:** qualquer sinal marcado em "Piora" devolve a coluna ao original, com o motivo registrado no
  PR: menos concluídas sem erro, mais tentativas extras, custo médio maior, primeiro turno maior, mais falhas
  técnicas ou maior taxa de reprovação. Não há tolerância: um sinal pior já basta. Com amostra pequena, volte e
  tente de novo com um corte menor.
- **Primeiro turno:** o relatório mostra o original e a cópia lado a lado e a linha **queda**, em % por mediana
  (`(original − cópia) / original`; negativo = a cópia ficou maior). Uma queda no primeiro turno sem piora nos
  outros sinais é o resultado esperado.
- **Falha técnica** = `run_status` diferente de `success`. **Reprovação** = `success` com `outcome` de erro (D12).
  Se o Review não registra a reprovação como erro, a taxa sai zerada: confira na amostra manual.

### Critério próprio do Review

Além dos sinais acima, a validação do **Review - Orquestrador** exige:

1. **Falhas técnicas** não maiores que as do original (coluna "Falhas técnicas").
2. **Taxa de reprovação** compatível (o relatório a mede por chamada de coluna, não por job; só o aumento gera
   sinal de piora, a queda forte não): queda forte pode ser Review mais frouxo, não mais barato. Compare com a janela
   anterior e investigue qualquer diferença.
3. **Amostra lida por pessoa:** pelo menos 5 PRs revisados pela cópia, lidos de ponta a ponta (achados, falsos
   positivos, o que deixou passar), registrados no PR com a chave do card. O relatório não substitui essa leitura.

## 5. Gerar o relatório

A partir de `backend/`, com o `.env` apontando para o banco a medir:

```bash
uv run python -m app.scripts.first_turn_report --project NOME_OU_UUID \
  --original "Nome do original" --copy "Nome (enxuto)" [--switch-at AAAA-MM-DD] [--reference-runs N]
```

Na seção **Comparação original × cópia**: a tabela do primeiro turno, a linha de queda e **Sinais da validação**
(concluídas sem erro, tentativas extras, custo, falhas técnicas, reprovações, mínimo atingido e piora). Os sinais
usam todas as chamadas da janela; a tabela do primeiro turno usa só as que têm medida de primeiro turno (D17).
Publique a saída conforme a seção 3 do runbook de medição (RNF-06).

## 6. Voltar ou aposentar o original

- **Voltar:** com piora, troque a coluna de volta para o original. Mantenha a cópia para investigar; registre no PR
  o sinal que piorou e os números.
- **Aposentar:** com a validação concluída e sem piora, a cópia segue na coluna. O original **não é excluído pelo
  agente nem automaticamente**: uma pessoa o exclui, só depois da validação e de conferir que nenhuma coluna ou
  projeto ainda o usa. Enquanto não houver exclusão, ele é o caminho de volta.

## 7. Modelo de registro no PR

Um bloco por agente. Copie e preencha:

```markdown
### <Agente> → <Agente> (enxuto)

- Escopo: global | projeto <nome>. Troca em AAAA-MM-DD. Validação: N execuções, D dias.
- Comando do relatório: `...` (banco: <ambiente>; versão da CLI e modelo: ...)
- Primeiro turno (mediana): original X → cópia Y (queda Z%)
- Sinais: concluídas sem erro, tentativas extras, custo, falhas técnicas, reprovações → sem piora | piora em: ...
- Review (só nele): PRs lidos por pessoa: <chaves>; observações: ...

**Retirado do prompt**

| Trecho (resumo) | Tipo de corte (duplicação / plataforma / Claude / CLAUDE.md-AGENTS.md) | Motivo |
| --- | --- | --- |
| ... | ... | ... |

- [ ] Agente global: confirmo que nenhuma regra independente de repositório foi retirada.
- [ ] Original mantido; exclusão (se houver) feita por pessoa depois da validação: <quem, quando>.
- Decisão: seguir com a cópia | voltar ao original (motivo: ...)
```
