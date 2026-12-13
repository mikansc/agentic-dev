# US002 - Autenticar com Simulador Local do GitHub em Desenvolvimento

## 1. Identificação e Enquadramento
- **ID:** US002
- **Épico / Domínio:** Autenticação, Usuários, Tokens e Configurações da Instância
- **Prioridade:** P1
- **Superfícies:** Interface Web (`/login`), API REST (`GET /api/v1/auth/github/login`, `GET /_mock/github/*`), Bootstrap da Aplicação (`Settings`)
- **Casos de Uso Relacionados:** [UC001](../use-cases/UC001%20-%20Autenticar%20Usuario%20via%20GitHub%20OAuth.md)

## 2. História de Usuário
> **Como** pessoa desenvolvedora operando a instância localmente com ferramentas automatizadas ou agentes de navegador,
> **Quero** autenticar em um clique através de um simulador local do GitHub sem depender de internet ou credenciais externas,
> **Para que** ferramentas de IA e testes ponta a ponta exercitem exatamente o mesmo fluxo real de sessão e permissões sem exposição fora de `localhost`.

## 3. Contexto e Motivação
- Fluxos de automação por IA e testes locais ficam bloqueados por CAPTCHA, 2FA ou ausência de acesso externo ao `github.com` (`specs/036-local-github-mock`).
- O simulador `/_mock/github` é embutido no backend (desligado por padrão), preservando 100% da interface visual e protegendo o boot contra ativação acidental em hosts não locais.

## 4. Critérios de Aceitação (Dado / Quando / Então)
### CA01 - Entrada em um clique pelo botão padrão de login
- **Dado** a instância iniciada localmente com `AGENTIC_MOCK_GITHUB=true` e `AGENTIC_PUBLIC_URL` em loopback (`localhost`, `127.0.0.1` ou `::1`),
- **Quando** usuário ou ferramenta de IA acessa `/login` e clica em **Entrar com GitHub**,
- **Então** o fluxo redireciona para `/_mock/github/login/oauth/authorize`, aprova automaticamente preservando `state` e desafio PKCE, cria sessão real no banco para o administrador raiz (ou usuário de `AGENTIC_MOCK_GITHUB_EMAIL`) e abre a rota inicial autenticada.

### CA02 - Bloqueio estrito fora de ambiente local
- **Dado** `AGENTIC_MOCK_GITHUB=true` configurado com `AGENTIC_PUBLIC_URL` apontando para um domínio externo ou IP não loopback,
- **Quando** a aplicação inicia,
- **Então** a validação de configuração aborta o boot imediatamente com erro explícito antes de aceitar conexões.

### CA03 - Preservação de identidade ao alternar entre modo simulado e GitHub real
- **Dado** um usuário `pending` que entrou primeiro pelo simulador local (recebendo vínculo temporário) ou um usuário já vinculado ao GitHub real que entrou pelo simulador,
- **Quando** o usuário reinicia com `AGENTIC_MOCK_GITHUB=false` e faz login pelo GitHub oficial,
- **Então** o vínculo temporário de simulação é limpo no boot sem simulador (quando aplicável) e o cadastro aceita normalmente o vínculo com a conta real sem conflito de conta divergente, mantendo Runners e tokens intactos.

## 5. Regras e Restrições de Negócio
- **RN01:** Quando `AGENTIC_MOCK_GITHUB=false` (padrão), as rotas `/_mock/github` não são montadas e 100% do tráfego OAuth/GitHub vai ao provedor oficial.
- **RN02:** A interface web não exibe selos, botões alternativos ou campos exclusivos do modo simulado.
- **RN03:** O simulador respeita o cadastro prévio de usuários (`users.status`), recusando emails inexistentes ou contas `disabled` exatamente como em produção.

## 6. Cenários de Borda e Segurança
- **CB01 - Parâmetros OAuth inválidos no modo simulado:** Callbacks sem cookie de fluxo válido ou com verificador PKCE/state divergente continuam recusados com `state_invalid`.
- **CB02 - Arquivo de dados simulados ausente ou malformado (`AGENTIC_MOCK_GITHUB_FIXTURE`):** O boot reporta erro claro de configuração em vez de falhar silenciosamente em tempo de execução.
- **CB03 - Autorização simulada expirada ou consultada após desligar o simulador:** Em modo real, autorizações simuladas recusadas pelo GitHub são descartadas pelo tratamento padrão de reautorização.

## 7. Definição de Pronto e Evidências de Referência
- **Critérios de Verificação:** Boot recusado fora de loopback, rotas `/_mock/github` ausentes quando desligado, login 1-clique sem UI extra, e alternância segura para GitHub real.
- **Referências no Código:** `backend/app/core/config.py`, `backend/app/services/mock_github.py`, `backend/app/main.py`, `backend/app/services/auth_login.py`.
- **Specs e ADRs Associados:** `specs/036-local-github-mock/spec.md`, `specs/036-local-github-mock/adr-0023-local-github-mock.md`.
