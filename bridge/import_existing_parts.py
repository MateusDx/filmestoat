#!/usr/bin/env python3
"""Import existing Stoat attachment IDs from bridge.db into Filmestoat.

This utility never uploads media to Stoat. It only sends existing attachment
IDs and HLS durations to the Filmestoat Worker.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path
from typing import Any

import requests
from dotenv import load_dotenv

# Permite executar o importador diretamente na pasta da bridge usando o mesmo .env.
load_dotenv(Path(__file__).resolve().parent / ".env")
load_dotenv()  # fallback para .env na pasta de trabalho da bridge


def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", (value or "").casefold().strip())
    value = "".join(ch for ch in value if not unicodedata.combining(ch))
    value = re.sub(r"\.[a-z0-9]{2,5}$", "", value)
    value = re.sub(r"[^a-z0-9]+", "", value)
    return value


def read_durations(media_id: str, playlist_dir: Path, part_count: int, total_duration: float) -> list[float]:
    candidates = [
        playlist_dir / f"{media_id}_stoat.m3u8",
        playlist_dir / f"{media_id}.m3u8",
    ]
    for path in candidates:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        values = [
            float(m.group(1))
            for m in re.finditer(r"^#EXTINF:([0-9]+(?:\.[0-9]+)?)", text, flags=re.MULTILINE)
        ]
        if len(values) == part_count and all(0 < v <= 3600 for v in values):
            return values

    # The bridge's normal FFmpeg HLS target is ~20.02 seconds. Use the known
    # total duration to calculate the final part instead of guessing its length.
    if part_count > 0 and total_duration > 0:
        values = [20.02] * (part_count - 1)
        last = total_duration - sum(values)
        if 0 < last <= 3600:
            return values + [last]
    raise ValueError(
        f"{media_id}: não achei {part_count} durações EXTINF na playlist "
        "e não há duração total suficiente para reconstruí-las."
    )


def load_mapping(path: Path | None) -> dict[str, Any]:
    if not path:
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("O arquivo de mapeamento deve ser um objeto JSON {media_id: Items.Id}.")
    return {str(k): v for k, v in data.items()}


def find_item(worker_url: str, secret: str, title: str, expected_type: str) -> dict[str, Any] | None:
    response = requests.get(
        worker_url.rstrip("/") + "/internal/stoat/catalog",
        params={"q": title, "limit": 100},
        headers={"Authorization": f"Bearer {secret}"},
        timeout=30,
    )
    response.raise_for_status()
    items = response.json().get("Items", [])
    exact = [
        item for item in items
        if norm(str(item.get("Name", ""))) == norm(title)
        and item.get("Type") == expected_type
    ]
    if len(exact) == 1:
        return exact[0]
    if len(exact) > 1:
        raise ValueError(f"'{title}' corresponde a {len(exact)} itens; informe o Items.Id no JSON de mapeamento.")
    return None


def main() -> int:
    parser = argparse.ArgumentParser(description="Importa IDs de anexos Stoat já existentes para o Filmestoat.")
    parser.add_argument("--db", default="", help="Caminho do SQLite da bridge (detecta data/bridge.db ou bridge/data/bridge.db).")
    parser.add_argument("--playlist-dir", default="", help="Pasta com as playlists HLS locais (detecta a pasta library correspondente).")
    parser.add_argument("--worker-url", default=os.getenv("FILMESTOAT_URL", ""), help="URL base do Worker Filmestoat.")
    parser.add_argument("--secret", default=os.getenv("FILMESTOAT_INGEST_SECRET", ""), help="Secret STOAT_INGEST_SECRET.")
    parser.add_argument("--mapping", default="", help="JSON opcional com mapeamento media_id -> Items.Id.")
    parser.add_argument("--media-id", default="", help="Processa somente este ID local da mídia.")
    parser.add_argument("--apply", action="store_true", help="Envia os manifestos ao Worker. Sem isso, apenas simula.")
    args = parser.parse_args()

    if not args.worker_url or not args.secret:
        parser.error("Informe --worker-url e --secret ou defina FILMESTOAT_URL e FILMESTOAT_INGEST_SECRET.")
    configured_data_dir = os.getenv("DATA_DIR")
    data_dir = Path(configured_data_dir) if configured_data_dir else Path("data")
    if not configured_data_dir and not (data_dir / "bridge.db").is_file() and (Path("bridge/data") / "bridge.db").is_file():
        data_dir = Path("bridge/data")
    db_path = Path(args.db) if args.db else data_dir / "bridge.db"
    if not db_path.is_file():
        parser.error(f"Banco local não encontrado: {db_path}. Use --db para informar o caminho correto.")
    playlist_dir = Path(args.playlist_dir) if args.playlist_dir else data_dir / "library"
    mapping = load_mapping(Path(args.mapping) if args.mapping else None)

    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    if args.media_id:
        media_rows = conn.execute(
            "SELECT id, title, kind, duration, source_name, status FROM media WHERE id = ? ORDER BY created, id",
            (args.media_id,),
        ).fetchall()
        if not media_rows:
            parser.error(f"ID de mídia não encontrado na bridge: {args.media_id}")
    else:
        media_rows = conn.execute(
            "SELECT id, title, kind, duration, source_name, status FROM media ORDER BY created, id"
        ).fetchall()

    imported = 0
    skipped = 0
    used_item_ids: set[str] = set()

    for media in media_rows:
        media_id = str(media["id"])
        title = str(media["title"] or media_id)
        status = str(media["status"] or "").strip().casefold()
        if status not in ("concluido", "stoat_enviado_sem_registro"):
            print(f"[IGNORADO] {media_id} ({title}): upload não está concluído (status={status or 'vazio'}).")
            skipped += 1
            continue
        kind = str(media["kind"] or "Filme").strip().casefold()
        expected_type = "Movie" if kind in ("filme", "movie", "movies") else "Episode" if kind in ("série", "serie", "series", "episode", "episódio", "episodio") else ""
        if not expected_type:
            print(f"[IGNORADO] {media_id}: tipo não reconhecido: {media['kind']!r}")
            skipped += 1
            continue

        parts = conn.execute(
            "SELECT media_id, part_no, attachment_id, filename, size FROM parts WHERE media_id = ? ORDER BY part_no ASC",
            (media_id,),
        ).fetchall()
        if not parts:
            print(f"[IGNORADO] {media_id} ({title}): nenhum anexo registrado na tabela parts.")
            skipped += 1
            continue

        part_numbers = [int(part["part_no"]) for part in parts]
        expected_numbers = list(range(1, len(parts) + 1))
        if part_numbers != expected_numbers:
            print(
                f"[ERRO] {media_id} ({title}): sequência de partes incompleta ou fora de ordem "
                f"(esperado 1..{len(parts)}, recebido {part_numbers[:12]}...)."
            )
            skipped += 1
            continue

        map_value = mapping.get(media_id)
        series_metadata: dict[str, Any] = {}
        if isinstance(map_value, dict):
            series_metadata = map_value
            item_id = str(map_value.get("itemId") or f"stoat_episode_{media_id}")
            create_missing = not bool(map_value.get("itemId"))
        else:
            item_id = str(map_value) if map_value else ""
            create_missing = bool(item_id and item_id.startswith("stoat_movie_"))
        if not item_id:
            if expected_type == "Episode":
                print(
                    f"[MAPEAMENTO OBRIGATÓRIO] {media_id} ({title}): séries não são "
                    "associadas por título de episódio. Informe itemId ou seriesTitle, "
                    "seasonNumber e episodeNumber no JSON de mapeamento."
                )
                skipped += 1
                continue
            try:
                match = find_item(args.worker_url, args.secret, title, expected_type)
            except Exception as exc:
                print(f"[AMBÍGUO] {media_id} ({title}): {exc}")
                skipped += 1
                continue
            if match:
                item_id = str(match["Id"])
            else:
                # Filmes podem ser criados numa biblioteca virtual Filme, sem Drive.
                item_id = f"stoat_movie_{media_id}"
                create_missing = True

        if item_id in used_item_ids:
            print(f"[DUPLICADO] {media_id} ({title}): o Items.Id {item_id} já foi associado a outro registro desta bridge. Informe o mapeamento correto.")
            skipped += 1
            continue
        used_item_ids.add(item_id)

        total_duration = float(media["duration"] or 0)
        try:
            durations = read_durations(media_id, playlist_dir, len(parts), total_duration)
        except Exception as exc:
            print(f"[ERRO] {exc}")
            skipped += 1
            continue

        invalid_part = next(
            (part for part in parts if not re.fullmatch(r"[A-Za-z0-9_-]+", str(part["attachment_id"] or "").strip())),
            None,
        )
        if invalid_part:
            print(f"[ERRO] {media_id} ({title}): part_no={invalid_part['part_no']} tem attachment_id ausente ou inválido.")
            skipped += 1
            continue

        segments = []
        for part, duration in zip(parts, durations):
            attachment_id = str(part["attachment_id"] or "").strip()
            segments.append({
                "attachmentId": attachment_id,
                "duration": duration,
                "filename": str(part["filename"] or ""),
                "size": int(part["size"] or 0),
            })

        # Recupera os metadados reais do HLS já codificado sem reenviar
        # nenhum anexo. Isso permite corrigir itens já importados no D1.
        media_info = None
        probe = shutil.which("ffprobe")
        probe_candidates = [
            data_dir / "work" / media_id / "part_00000.ts",
            data_dir / "work" / media_id / "part_00001.ts",
            playlist_dir / media_id / "part_00000.ts",
            playlist_dir / media_id / "part_00001.ts",
        ]
        probe_path = next((path for path in probe_candidates if path.is_file()), None)
        if probe and probe_path:
            probe_run = subprocess.run(
                [probe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(probe_path)],
                capture_output=True, text=True,
            )
            if probe_run.returncode == 0:
                try:
                    media_info = json.loads(probe_run.stdout)
                    if not any(stream.get("codec_type") == "video" for stream in media_info.get("streams", [])):
                        media_info = None
                    elif total_duration > 0:
                        media_info.setdefault("format", {})["duration"] = str(total_duration)
                except (TypeError, ValueError):
                    media_info = None

        payload = {
            "itemId": item_id,
            "durationSeconds": total_duration if total_duration > 0 else sum(durations),
            "sizeBytes": sum(int(part["size"] or 0) for part in parts),
            "segments": segments,
        }
        if media_info:
            payload["mediaInfo"] = media_info
        if create_missing:
            payload.update({
                "createIfMissing": True,
                "mediaId": media_id,
                "title": title,
                "kind": "Série" if expected_type == "Episode" else "Filme",
            })
            if series_metadata:
                payload.update(series_metadata)
        print(f"[{'ENVIANDO' if args.apply else 'SIMULAÇÃO'}] {media_id} | {title} | {expected_type} | Item={item_id} | {len(segments)} segmentos")
        if args.apply:
            response = requests.post(
                args.worker_url.rstrip("/") + "/internal/stoat/ingest",
                headers={"Authorization": f"Bearer {args.secret}"},
                json=payload,
                timeout=120,
            )
            if not response.ok:
                print(f"[FALHA] {media_id}: HTTP {response.status_code} - {response.text[:500]}")
                skipped += 1
                continue
            print(f"[OK] {response.json()}")
        imported += 1

    conn.close()
    print(f"\nConcluído: {imported} manifesto(s) {'enviado(s)' if args.apply else 'pronto(s) para envio'}; {skipped} ignorado(s).")
    if not args.apply:
        print("Para gravar no D1, repita o comando acrescentando --apply.")
    return 0 if skipped == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
