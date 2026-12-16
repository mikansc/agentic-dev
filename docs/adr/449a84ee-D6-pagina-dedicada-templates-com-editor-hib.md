# ADR: Arquitetura de frontend para /templates, editor híbrido e configuração do PAT pessoal

## Contexto
O PRD exige página dedicada estilo Backstage com gestão de templates JSON (`RF-03`, `US-01`, `US-04`), atalho no `ProjectForm` preservando `RepoPicker` (`RF-10`, `US-02`), configuração de PAT pessoal nas configurações (`RF-04`, `US-03`), tratamento rico de conflitos e avisos pós-criação (`RF-07`, `RF-08`, `RF-09`) e aderência total ao Design System (`RNF-03`).

## Decisão
Adicionar a rota de nível de aplicação `/templates` dentro de `AppShell` com abas *Criar projeto* e *Gerenciar templates*, adotar um editor híbrido (formulário assistido + aba JSON bruto sincronizada), posicionar a gestão do PAT pessoal como seção dedicada em `/settings/tokens` e adicionar o atalho no `ProjectForm` fechando o modal ao navegar. Todos os componentes compõem exclusivamente `frontend/src/components/ui/` e `styles/theme.ts`.

## Consequências
- **Positivas**: Editar conteúdos multilinha de `files` no modo assistido é ergonômico sem perder colagem/exportação direta de JSON; o PAT fica acessível a todos os usuários autenticados junto aos seus demais tokens; avisos de `install_url` e falha parcial não se perdem num redirect automático.
- **Negativas**: Requer validação cuidadosa ao alternar do modo JSON bruto (potencialmente inválido durante digitação) para o modo assistido — o alternador bloqueia a troca para o modo visual enquanto houver erro de sintaxe JSON, exibindo o erro inline.

## Alternativas
- **Editor apenas texto JSON**: Mais rápido de construir, mas péssima UX para editar Markdown/regras com `\n` escapado.
- **Nova subpágina `/settings/github` na `SettingsSidebar`**: Viável, mas fragmenta as credenciais pessoais do usuário em duas entradas quase vazias.