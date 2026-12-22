# Publicação do Filmestoat na Cloudflare

Esta configuração reutiliza o banco D1 já existente **filmestoat-db**. Não crie
outro D1, não apague tabelas e não execute `schema.sql` (ele não é o mecanismo
de inicialização deste Worker).

## 1. Pré-requisitos

No computador com o repositório clonado e Node.js instalado:

```powershell
npm install
npx wrangler login
npx wrangler whoami
npx wrangler d1 list
```

Antes de publicar, confirme que a lista contém `filmestoat-db` com o ID:

```
918ec224-f7a9-4372-a4c1-e97804eef0c1
```

Se o nome/ID não corresponder, pare. Não crie outro banco nem altere o ID
automaticamente.

## 2. Configurar secrets

Cadastre cada valor no terminal, um comando por vez. O Wrangler solicitará o
valor sem precisar colocá-lo no comando:

```powershell
npx wrangler secret put GDRIVE_CLIENT_SECRET
npx wrangler secret put GDRIVE_REFRESH_TOKEN
npx wrangler secret put TMDB_API_KEY
npx wrangler secret put RCLONE_PASS
npx wrangler secret put RCLONE_SALT
npx wrangler secret put STOAT_INGEST_SECRET
npx wrangler secret put INITIAL_ADMIN_PASSWORD
```

`INITIAL_ADMIN_PASSWORD` deve ter pelo menos 16 caracteres. Escolha uma senha exclusiva e informe-a diretamente no prompt do Wrangler; não a envie pelo chat nem a coloque no repositório. Sem esse secret, o Worker não cria a conta `admin` automaticamente. Se já existir uma conta `admin` sem senha, o secret permite definir sua senha inicial.

Use o mesmo `STOAT_INGEST_SECRET` posteriormente na bridge local como
`FILMESTOAT_INGEST_SECRET`. Não publique nem envie esse valor em mensagens.

Os campos não secretos `GDRIVE_CLIENT_ID` e `GDRIVE_TEAM_DRIVE_ID` podem ser
configurados em **Workers & Pages → driveflin → Settings → Variables and Secrets**.
Se o Google Drive não for usado nesta etapa, esses campos podem permanecer vazios.

## 3. Publicar

Na raiz do projeto:

```powershell
npm run typecheck
npm run lint
npm run deploy
```

O comando publica o Worker `driveflin` e mantém as variáveis já cadastradas.
O binding `DB` aponta para o D1 existente. A inicialização do schema é feita
pelo código do Worker no primeiro acesso; não rode scripts destrutivos no D1.

## 4. KV opcional

O binding `DRIVEFLIN_CONFIG` não é obrigatório para iniciar. Sem KV, o Worker
usa as variáveis e secrets configurados diretamente no ambiente. O código
trata a ausência do binding sem falhar. Se futuramente quiser persistência
adicional via KV, crie um namespace e adicione o ID real ao `wrangler.toml`.

## Importante

- Não publique sobre o Worker `spring-base-48f7`; o nome deste projeto é
  `driveflin`.
- Não crie outro D1: a configuração já referencia `filmestoat-db`.
- Não faça deploy até conferir a conta Cloudflare autenticada e o ID do D1.
- Este guia não executa deploy nem altera dados por conta própria.
