# Integração da bridge Stoat com o Filmestoat

## Objetivo

A bridge continua responsável por receber o vídeo, gerar HLS com FFmpeg e enviar cada segmento como anexo ao Stoat. O Worker Filmestoat guarda os metadados dos segmentos na tabela D1 existente `StoatParts` (IDs dos anexos e duração) e entrega a playlist HLS autenticada ao player. Os segmentos são baixados do CDN do Stoat; a bridge não precisa permanecer ligada durante a reprodução.

## Preparação no Cloudflare

Configure um secret no Worker:

```bash
npx wrangler secret put STOAT_INGEST_SECRET
```

Use o mesmo valor na configuração da bridge como `FILMESTOAT_INGEST_SECRET`. Não coloque esse segredo no Git, no navegador ou em mensagens de log.

## Endpoint

`POST /internal/stoat/ingest`

Cabeçalho:

```
Authorization: Bearer <FILMESTOAT_INGEST_SECRET>
Content-Type: application/json
```

Corpo:

```json
{
  "itemId": "movie_GOOGLE_DRIVE_FILE_ID",
  "durationSeconds": 5421.25,
  "sizeBytes": 734003200,
  "mediaInfo": { "format": { "duration": "5421.25" }, "streams": [] },
  "segments": [
    { "attachmentId": "STOAT_ATTACHMENT_ID_1", "duration": 20.0, "filename": "part000.ts", "size": 123456 },
    { "attachmentId": "STOAT_ATTACHMENT_ID_2", "duration": 20.0 },
    { "attachmentId": "STOAT_ATTACHMENT_ID_3", "duration": 18.4 }
  ]
}
```

- `itemId`: ID interno (`Items.Id`) ou UUID Jellyfin do filme/episódio já cadastrado na biblioteca Filmestoat. A associação persistida é `StoatParts.ItemId = Items.Id`.
- `attachmentId`: ID retornado pelo upload do anexo Stoat, não a URL completa.
- `duration`: duração em segundos do segmento correspondente, na mesma ordem da playlist.
- `durationSeconds`: duração total do vídeo. Se omitida, a soma das durações dos segmentos será usada.
- `sizeBytes`: soma dos tamanhos dos segmentos HLS; opcional. Atualiza `Items.Size` com o tamanho armazenado no Stoat.
- `mediaInfo`: JSON do `ffprobe` (format e streams); opcional, recomendado para informar codecs, faixas de áudio/legenda, resolução e duração ao player.

A bridge só deve chamar esse endpoint depois que **todos** os segmentos tiverem sido enviados com sucesso. Para importar os 315 segmentos já enviados, basta ler os registros locais de `parts` em ordem de `part_no` e enviar os IDs existentes; não é necessário reenviar os arquivos ao Stoat. Em caso de erro ou upload parcial, não publique um manifesto incompleto.

Resposta de sucesso:

```json
{
  "success": true,
  "itemId": "UUID_DO_ITEM",
  "segmentCount": 3,
  "durationSeconds": 58.4,
  "playbackSource": "stoat"
}
```

## Importar anexos que já existem na bridge

O repositório inclui `bridge/import_existing_parts.py`. Copie esse arquivo para a pasta da bridge que contém `bridge.db` e execute primeiro em modo de simulação:

```powershell
python import_existing_parts.py --db .\\data\\bridge.db --playlist-dir .\\data\\library --worker-url https://SEU-WORKER --secret SEU_SECRET
```

Filmes com correspondência exata única podem ser associados automaticamente; se não houver filme correspondente, o script cria um item separado na biblioteca virtual Filme. **Séries sempre exigem mapeamento explícito**: nomes de episódios como “Piloto” ou “Finale” podem se repetir em séries diferentes, então o script nunca associa episódios apenas pelo título. Informe o `Items.Id` existente ou os dados completos da série, temporada e episódio:

```json
{
  "e173bc17a27a": "movie_ID_INTERNO_FILMESTOAT",
  "0e0ac5bc30b2": {
    "seriesTitle": "Nome da Série",
    "seasonNumber": 1,
    "episodeNumber": 1,
    "episodeTitle": "Nome do Episódio"
  },
  "39916ae760f6": "stoat_movie_39916ae760f6"
}
```

Execute a simulação com `--mapping bridge_item_map.json`. Confira os três IDs e as quantidades de segmentos antes de gravar. Só então acrescente `--apply`:

```powershell
python import_existing_parts.py --db .\\bridge.db --playlist-dir .\\data\\library --worker-url https://SEU-WORKER --secret SEU_SECRET --mapping bridge_item_map.json --apply
```

O script lê `parts` em ordem de `part_no`, reutiliza os `attachment_id` já existentes e não envia arquivos ao Stoat. O endpoint privado GET /internal/stoat/catalog?q=... é usado apenas para localizar filmes; séries exigem mapeamento explícito e nunca são associadas automaticamente pelo título do episódio. O mapeamento de série cria a hierarquia Série → Temporada → Episódio na biblioteca Série. Bibliotecas Stoat usam pastas virtuais e são ignoradas pelo sincronizador do Google Drive.

## Reprodução

Depois do registro, o PlaybackInfo do item anuncia uma fonte HLS em `/Videos/{itemId}/main.m3u8`. O Worker valida a sessão e gera a playlist com URLs dos anexos no CDN do Stoat. O player busca os segmentos diretamente no CDN.

Se o manifesto não estiver registrado, o Filmestoat mantém o fluxo anterior pelo Google Drive.

## Segurança e preservação

- O endpoint de ingestão exige o secret compartilhado e não depende de uma sessão Jellyfin.
- A rota da playlist continua exigindo sessão Jellyfin.
- Os segmentos ficam em `StoatParts`, ordenados por `PartNo`; cada linha guarda `AttachmentId`, `Filename`, `Duration` e `Size`. Não é criada uma coluna JSON duplicada em `Items`.
- A sincronização do Google Drive não apaga os registros `StoatParts` ao atualizar o mesmo item.
- Não apague registros da bridge nem reenvie os vídeos existentes durante a implementação.
