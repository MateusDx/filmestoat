# Importar anexos Stoat já enviados

Este importador **não faz upload**. Ele apenas lê os IDs já salvos em `data/bridge.db` e registra os manifestos HLS no Worker Filmestoat.

## Pré-requisitos

- A bridge já concluiu o upload; status aceitos: `concluido` e `stoat_enviado_sem_registro`.
- O Worker configurado em `FILMESTOAT_URL` precisa estar implantado com esta versão do Filmestoat; commits na branch, sozinhos, não atualizam o Worker.
- O arquivo `.env` pode ficar na pasta do script (`bridge/.env`) ou na pasta de trabalho. Deve conter:
  - `FILMESTOAT_URL`: URL base do Worker.
  - `FILMESTOAT_INGEST_SECRET`: mesmo valor do secret `STOAT_INGEST_SECRET` cadastrado no Worker.
- O importador procura `data/bridge.db` e `data/library` na pasta atual; também reconhece `bridge/data` quando executado na raiz do repositório. Caminhos alternativos podem ser passados por `--db` e `--playlist-dir`.

## Simulação (não grava no Worker)

Execute na pasta raiz da bridge:

```powershell
python .\bridge\import_existing_parts.py
```

Se estiver com o PowerShell aberto dentro da pasta `bridge`:

```powershell
python .\import_existing_parts.py --db .\data\bridge.db --playlist-dir .\data\library
```

Para testar primeiro somente o filme já enviado (`e173bc17a27a`), use:

```powershell
python .\bridge\import_existing_parts.py --media-id e173bc17a27a
```

Confira se cada mídia aparece como `[SIMULAÇÃO]`, se a contagem de segmentos está correta e se nada concluído foi ignorado.

## Gravar os manifestos

Somente depois de conferir a simulação:

```powershell
python .\bridge\import_existing_parts.py --apply
```

Para gravar somente o filme de teste:

```powershell
python .\bridge\import_existing_parts.py --media-id e173bc17a27a --apply
```

O importador exige sequência contínua de partes começando em 1, ignora uploads incompletos e exige mapeamento explícito para episódios de séries, evitando associar episódios homônimos incorretamente.

## Mapeamento de séries

Crie um JSON com o ID local da mídia como chave. Para criar automaticamente a série, temporada e episódio na biblioteca Stoat:

```json
{
  "ID_LOCAL_DA_MIDIA": {
    "seriesTitle": "Nome da série",
    "seasonNumber": 1,
    "episodeNumber": 1,
    "episodeTitle": "Nome do episódio"
  }
}
```

Para associar a um episódio que já existe no catálogo, informe `itemId` em vez dos metadados de criação.

**Não execute `--apply` antes de revisar a simulação.** O Worker atualiza os manifestos no D1; os anexos e vídeos existentes no Stoat não são reenviados nem apagados.
