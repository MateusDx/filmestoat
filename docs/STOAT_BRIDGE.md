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
- `sizeBytes`: tamanho original do vídeo; opcional.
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

## Reprodução

Depois do registro, o PlaybackInfo do item anuncia uma fonte HLS em `/Videos/{itemId}/master.m3u8`. O Worker valida a sessão e gera a playlist com URLs dos anexos no CDN do Stoat. O player busca os segmentos diretamente no CDN.

Se o manifesto não estiver registrado, o Filmestoat mantém o fluxo anterior pelo Google Drive.

## Segurança e preservação

- O endpoint de ingestão exige o secret compartilhado e não depende de uma sessão Jellyfin.
- A rota da playlist continua exigindo sessão Jellyfin.
- Os segmentos ficam em `StoatParts`, ordenados por `PartNo`; cada linha guarda `AttachmentId`, `Filename`, `Duration` e `Size`. Não é criada uma coluna JSON duplicada em `Items`.
- A sincronização do Google Drive não apaga os registros `StoatParts` ao atualizar o mesmo item.
- Não apague registros da bridge nem reenvie os vídeos existentes durante a implementação.
