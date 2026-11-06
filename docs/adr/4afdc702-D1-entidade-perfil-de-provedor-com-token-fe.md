# ADR: Perfis de provedor com token criptografado e write-only

## Contexto
Os agentes usam o endpoint e a credencial do ambiente do runner. É preciso configurar isso pelo app, de forma auditável, sem expor a credencial. O PRD previa um checkbox "editar token" para evitar sobrescrita acidental, e na revisão decidiu-se dispensá-lo.

## Decisão
Criar a tabela `provider_profiles` com `name`, `base_url` e `token_encrypted` (Fernet via `app/core/crypto.py`). A API só devolve `token_configured`. Na criação o token é obrigatório. Na atualização, token ausente, `null` ou vazio mantém o atual, e o token só é substituído quando vem preenchido. Na UI, o campo do token fica sempre habilitado e vazio na edição, com texto de apoio e `autocomplete="new-password"`.

## Consequências
- O token nunca sai do backend, nem cifrado.
- Trocar a `token_encryption_key` invalida os tokens salvos, e os perfis precisam ser regravados.
- Não é possível conferir o token salvo.
- Um preenchimento acidental do campo, por exemplo por gerenciador de senhas, substitui o token sem confirmação. A mitigação é só o `autocomplete="new-password"`.
- `RF-03`, `US-03` e `CA-02` do PRD precisam ser ajustados, pois descrevem o checkbox.

## Alternativas
- Checkbox "editar token" (PRD original): protege contra sobrescrita acidental, mas foi dispensado.
- Botão "Trocar token": equivalente ao checkbox.
- Exigir o token em toda edição: evita ambiguidade, mas obriga ter o token à mão para mudar nome ou URL.
- Configuração global em `app_settings`: descartada no PRD, pois não permite pipelines mistos.
- Máscara parcial do token: fora de escopo e aumenta a superfície de exposição.