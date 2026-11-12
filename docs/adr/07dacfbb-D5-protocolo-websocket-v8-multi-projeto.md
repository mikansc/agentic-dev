# ADR: Protocolo de runner v8 (máquina e vários projetos)

## Contexto
O protocolo v7 amarra a sessão a um projeto: `RUNNER_REGISTERED.project_id`, o runner ignora mensagens de outros projetos e `RUNNER_CONFIG` traz o limite do projeto. O runner da Entrega 1 atende vários projetos numa só conexão.

## Decisão
No protocolo v8:
- a sessão não tem projeto;
- toda mensagem de job ou worktree traz `project_id`, e os dispatches trazem `repo_url`;
- o limite é da máquina;
- o runner informa os repositórios encontrados na raiz (`RUNNER_REPOS`) e o modo de drenagem (`RUNNER_DRAINING`);
- clientes com protocolo menor que 8 recebem a orientação de atualizar e executar o `setup`, e são fechados com `4426`.

## Consequências
- Uma conexão por máquina.
- O runner monta as worktrees por projeto a partir de cada mensagem.
- Corte sem convivência com o v7.

## Alternativas
- **Uma conexão por projeto no mesmo daemon:** rejeitada pelo custo e por não resolver o limite por máquina.
- **Compatibilidade com o v7:** fora do escopo do PRD.