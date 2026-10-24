# Deploy na Oracle Cloud (Always Free)

Uma única VM roda tudo com Docker Compose:

```
Internet ──443──▶ Caddy (web) ──┬─ /            → frontend estático
                  HTTPS + login ├─ /api, /ws/clients → backend:8000
                                └─ /ws/runners (sem login, usa token do projeto) → backend:8000
                                   backend ──▶ postgres (rede interna, sem porta exposta)
```

- **Caddy** emite e renova o certificado Let's Encrypt automaticamente.
- **Login (basic auth)** protege a UI, a API e o WebSocket do navegador — a API ainda não tem contas de
  usuário, e sem isso qualquer pessoa poderia disparar jobs no seu runner. O Local Runner continua
  autenticando só com o token do projeto.
- O backend roda com **um único processo** de propósito: conexões dos runners e heartbeats ficam em memória.

## 1. Criar a VM

1. Console OCI → **Compute → Instances → Create instance**.
2. **Image:** Canonical Ubuntu 24.04. **Shape:** `VM.Standard.A1.Flex` (Ampere, Always Free) com
   1–2 OCPU e 6–12 GB de RAM.
   Se aparecer *Out of capacity*, tente outro *Availability Domain* ou mais tarde.
3. Adicione sua chave SSH pública e crie. Anote o **IP público**.

## 2. Abrir as portas 80 e 443

São **dois** firewalls na Oracle:

1. **Security List da VCN:** Networking → Virtual Cloud Networks → sua VCN → Security Lists → Default →
   *Add Ingress Rules*: origem `0.0.0.0/0`, TCP, portas de destino `80` e `443`.
2. **iptables da própria VM** (as imagens Ubuntu da Oracle bloqueiam tudo além do SSH):

   ```bash
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 80 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p tcp --dport 443 -j ACCEPT
   sudo iptables -I INPUT 6 -m state --state NEW -p udp --dport 443 -j ACCEPT
   sudo netfilter-persistent save
   ```

## 3. Domínio

O HTTPS precisa de um nome de domínio apontando para o IP público (registro `A`). Sem domínio próprio,
use um subdomínio gratuito do [DuckDNS](https://www.duckdns.org) (ex.: `meuagentic.duckdns.org`).
Confirme antes de seguir: `dig +short meuagentic.duckdns.org` deve devolver o IP da VM.

## 4. Instalar Docker e subir

```bash
ssh ubuntu@<IP>
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker ubuntu && exit    # reconecte para o grupo valer
```

```bash
ssh ubuntu@<IP>
git clone https://github.com/<você>/<repo>.git agentic-dev && cd agentic-dev/deploy
./setup.sh                 # pergunta domínio e login; gera .env com senha forte do Postgres
docker compose up -d --build
docker compose logs -f web # aguarde "certificate obtained successfully"
```

Abra `https://<seu-domínio>`, entre com o login criado e cadastre o projeto.

## 5. Conectar o Local Runner (na sua máquina)

A aba **Runner** da UI mostra o comando já com o endereço certo:

```bash
uv run agentic-runner start --token <TOKEN> --server-url wss://<seu-domínio> --repo /caminho/do/clone
```

## Operação

| Tarefa | Comando (em `deploy/`) |
| --- | --- |
| Atualizar para a versão mais recente | `git pull && docker compose up -d --build` (migrações rodam sozinhas) |
| Logs | `docker compose logs -f backend` |
| Trocar o login | `./setup.sh` de novo e depois `docker compose up -d` |
| Backup do banco | `./backup.sh` (guarda os 14 últimos em `deploy/backups/`) |
| Backup diário às 3h | `crontab -e` → `0 3 * * * /home/ubuntu/agentic-dev/deploy/backup.sh` |
| Restaurar um backup | `docker compose exec -T postgres pg_restore -U agentic -d agentic_dev --clean < backups/<arquivo>.dump` |

Rodar `./setup.sh` de novo mantém o `POSTGRES_PASSWORD` do `.env` atual (o volume do banco foi criado com
ela); apenas domínio e login são trocados.

Durante um `up --build`, os runners conectados caem por alguns segundos e reconectam sozinhos; jobs que
estavam rodando ficam como `runner_disconnected` e podem ser reexecutados pelo card.

## Testar localmente antes

```bash
cd deploy && cp .env.example .env
# em .env: SITE_ADDRESS=:80, HTTP_PORT=8088, HTTPS_PORT=8443 e um BASIC_AUTH_HASH gerado com
#   docker run --rm caddy:2.10-alpine caddy hash-password --plaintext <senha>   (troque cada $ por $$)
docker compose up -d --build   # http://localhost:8088
```
