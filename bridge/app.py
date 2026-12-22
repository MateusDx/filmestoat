import os, re, json, uuid, sqlite3, subprocess, shutil, threading, time
from dotenv import load_dotenv
load_dotenv()
from pathlib import Path
from urllib.parse import quote
import requests
from flask import Flask, request, render_template, redirect, url_for, flash, Response, abort, send_from_directory

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("DATA_DIR", ROOT/"data"))
UPLOADS = DATA/"uploads"
WORK = DATA/"work"
LIBRARY = DATA/"library"
for p in (DATA, UPLOADS, WORK, LIBRARY): p.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "change-this-secret")
DB = DATA/"bridge.db"
MAX_PART_MB = int(os.getenv("MAX_PART_MB", "19"))
SAFE_PART_MB = min(MAX_PART_MB, 18) # leave margin for platform overhead
STOAT_API = os.getenv("STOAT_API", "https://stoat.chat/api").rstrip("/")
STOAT_FILES = os.getenv("STOAT_FILES", "https://cdn.stoatusercontent.com").rstrip("/")
TOKEN = os.getenv("STOAT_BOT_TOKEN", "")
CHANNEL = os.getenv("STOAT_CHANNEL_ID", "")
PUBLIC_BASE = os.getenv("PUBLIC_BASE_URL", "http://127.0.0.1:5000").rstrip("/")
FILMESTOAT_URL = os.getenv("FILMESTOAT_URL", "").rstrip("/")
FILMESTOAT_INGEST_SECRET = os.getenv("FILMESTOAT_INGEST_SECRET", "")
UPLOAD_LOCK = threading.Lock()

def db():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    with db() as c:
        c.execute("""CREATE TABLE IF NOT EXISTS media(
          id TEXT PRIMARY KEY, title TEXT, kind TEXT, created REAL, status TEXT,
          source_name TEXT, duration REAL, error TEXT)""")
        c.execute("""CREATE TABLE IF NOT EXISTS parts(
          media_id TEXT, part_no INTEGER, attachment_id TEXT, filename TEXT,
          size INTEGER, PRIMARY KEY(media_id,part_no))""")
init_db()

def stoat_headers():
    if not TOKEN: raise RuntimeError("Configure STOAT_BOT_TOKEN no arquivo .env")
    return {"X-Bot-Token": TOKEN}

def stoat_upload(path: Path):
    # Stoat file API: multipart/form-data; the returned id is attached to a message.
    with path.open("rb") as f:
        r = requests.post(f"{STOAT_FILES}/attachments", headers=stoat_headers(),
                          files={"file": (path.name, f, "video/mp2t")}, timeout=180)
    if not r.ok: raise RuntimeError(f"Falha no upload Stoat ({r.status_code}): {r.text[:400]}")
    data = r.json()
    fid = data.get("id") or data.get("_id")
    if not fid: raise RuntimeError(f"Stoat não retornou ID do anexo: {data}")
    return fid

def stoat_message(content, attachment_ids=None):
    if not CHANNEL: raise RuntimeError("Configure STOAT_CHANNEL_ID no arquivo .env")
    payload = {"content": content}
    if attachment_ids: payload["attachments"] = attachment_ids
    r = requests.post(f"{STOAT_API}/channels/{CHANNEL}/messages",
                      headers={**stoat_headers(), "Content-Type":"application/json"},
                      json=payload, timeout=60)
    if not r.ok: raise RuntimeError(f"Falha ao publicar mensagem ({r.status_code}): {r.text[:400]}")
    return r.json() if r.content else {}

def register_with_filmestoat(title, kind, media_id, duration, parts, playlist):
    """Register already-uploaded Stoat attachment IDs in Filmestoat; never uploads media again."""
    if not FILMESTOAT_URL or not FILMESTOAT_INGEST_SECRET:
        return None

    expected_type = "Movie" if kind.strip().casefold() in ("filme", "movie", "movies") else "Episode"
    if expected_type == "Episode":
        raise RuntimeError(
            "O registro automático de séries foi bloqueado para evitar associar episódios "
            "homônimos à série errada. Use bridge/import_existing_parts.py com mapeamento explícito."
        )
    headers = {"Authorization": f"Bearer {FILMESTOAT_INGEST_SECRET}"}
    catalog = requests.get(
        f"{FILMESTOAT_URL}/internal/stoat/catalog",
        params={"q": title, "limit": 100},
        headers=headers,
        timeout=30,
    )
    catalog.raise_for_status()
    items = catalog.json().get("Items", [])
    exact = [
        item for item in items
        if str(item.get("Name", "")).strip().casefold() == title.strip().casefold()
        and item.get("Type") == expected_type
    ]
    if len(exact) > 1:
        raise RuntimeError(
            f"Filmestoat encontrou {len(exact)} itens com o mesmo título '{title}'. "
            "Use o importador com mapeamento explícito para evitar associação errada."
        )

    if exact:
        item_id = str(exact[0]["Id"])
        create_missing = False
    elif expected_type == "Movie":
        item_id = f"stoat_movie_{media_id}"
        create_missing = True
    else:
        raise RuntimeError(
            f"Episódio '{title}' não encontrado no catálogo Filmestoat. "
            "Para séries, associe o episódio existente ou use o importador com mapeamento de série."
        )

    duration_values = []
    for line in playlist.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.startswith("#EXTINF:"):
            try:
                duration_values.append(float(line.split(":", 1)[1].split(",", 1)[0]))
            except ValueError:
                raise RuntimeError("Playlist HLS contém duração de segmento inválida.")
    if len(duration_values) != len(parts):
        raise RuntimeError(
            f"Playlist tem {len(duration_values)} durações, mas foram enviados {len(parts)} segmentos."
        )

    segments = []
    for part, part_duration in zip(parts, duration_values):
        with db() as conn:
            row = conn.execute(
                "SELECT attachment_id, filename, size FROM parts WHERE media_id=? AND part_no=?",
                (media_id, len(segments) + 1),
            ).fetchone()
        if not row or not row["attachment_id"]:
            raise RuntimeError(f"Segmento {len(segments) + 1} sem ID de anexo salvo na bridge.")
        segments.append({
            "attachmentId": row["attachment_id"],
            "duration": part_duration,
            "filename": row["filename"] or part.name,
            "size": int(row["size"] or 0),
        })

    # Probe o primeiro TS já codificado (não o arquivo de origem): é ele que
    # será entregue pelo HLS. O Filmestoat usa esses dados para anunciar as
    # trilhas reais ao Jellyfin; sem isso, cai em metadados genéricos.
    media_info = None
    probe = shutil.which("ffprobe")
    if probe and parts:
        probe_path = parts[0]
        probe_run = subprocess.run(
            [probe, "-v", "error", "-show_format", "-show_streams", "-of", "json", str(probe_path)],
            capture_output=True, text=True,
        )
        if probe_run.returncode == 0:
            try:
                media_info = json.loads(probe_run.stdout)
                if not any(stream.get("codec_type") == "video" for stream in media_info.get("streams", [])):
                    media_info = None
                elif duration > 0:
                    media_info.setdefault("format", {})["duration"] = str(duration)
            except (TypeError, ValueError):
                media_info = None

    payload = {
        "itemId": item_id,
        "durationSeconds": duration if duration > 0 else sum(duration_values),
        "sizeBytes": sum(segment["size"] for segment in segments),
        "segments": segments,
    }
    if media_info:
        payload["mediaInfo"] = media_info
    if create_missing:
        payload.update({
            "createIfMissing": True,
            "mediaId": media_id,
            "title": title,
            "kind": "Filme",
        })

    response = requests.post(
        f"{FILMESTOAT_URL}/internal/stoat/ingest",
        headers={**headers, "Content-Type": "application/json"},
        json=payload,
        timeout=120,
    )
    if not response.ok:
        raise RuntimeError(
            f"Filmestoat recusou o manifesto (HTTP {response.status_code}): {response.text[:500]}"
        )
    return response.json()


def ffmpeg_path():
    p = shutil.which("ffmpeg")
    if not p: raise RuntimeError("FFmpeg não encontrado. Instale e adicione ao PATH.")
    return p

def process_media(media_id, src, title, kind):
    folder = WORK/media_id
    folder.mkdir(parents=True, exist_ok=True)
    try:
        ff = ffmpeg_path()
        # Fixed target bitrate + short HLS segments keeps parts below 19 MB with headroom.
        # Segment size is verified after encoding; oversized segments trigger a lower-bitrate retry.
        success = False
        for video_k in (4500, 3500, 2800, 2200, 1800):
            for f in folder.glob("*"):
                if f.is_file(): f.unlink()
            playlist = folder/"index.m3u8"
            cmd = [ff, "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
                   "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "main",
                   "-level:v", "4.1", "-pix_fmt", "yuv420p", "-b:v", f"{video_k}k",
                   "-maxrate", f"{video_k}k", "-bufsize", f"{video_k*2}k",
                   "-sc_threshold", "0",
                   "-c:a", "aac", "-b:a", "128k", "-ar", "48000", "-ac", "2",
                   "-force_key_frames", "expr:gte(t,n_forced*20)",
                   "-f", "hls", "-hls_time", "20", "-hls_playlist_type", "vod",
                   "-hls_flags", "independent_segments",
                   "-hls_segment_filename", str(folder/"part_%05d.ts"), str(playlist)]
            run = subprocess.run(cmd, capture_output=True, text=True)
            if run.returncode != 0: raise RuntimeError(run.stderr[-1500:])
            parts = sorted(folder.glob("part_*.ts"))
            limit = SAFE_PART_MB*1024*1024
            if parts and max(p.stat().st_size for p in parts) <= limit:
                success = True
                break
        if not success: raise RuntimeError("Não foi possível manter todos os segmentos abaixo do limite seguro. Tente uma fonte menor ou ajuste a qualidade.")
        # Get duration
        probe = shutil.which("ffprobe")
        duration = 0
        if probe:
            pr = subprocess.run([probe,"-v","error","-show_entries","format=duration","-of","default=nw=1:nk=1",str(src)],capture_output=True,text=True)
            try: duration = float(pr.stdout.strip())
            except: pass
        with db() as c:
            c.execute("UPDATE media SET status='enviando', duration=? WHERE id=?", (duration,media_id))
        # Announce title, then upload/post one by one to guarantee exact order.
        stoat_message(f"🎬 {title}\nTipo: {kind}\nID da mídia: {media_id}\nInício dos segmentos em ordem.")
        for idx, part in enumerate(parts, start=1):
            if part.stat().st_size > limit: raise RuntimeError(f"Segmento {idx} excedeu o limite seguro.")
            aid = stoat_upload(part)
            caption = f"{media_id} | PARTE {idx:05d}/{len(parts):05d} | {part.name}"
            stoat_message(caption, [aid])
            with db() as c:
                c.execute("INSERT OR REPLACE INTO parts VALUES(?,?,?,?,?)",
                          (media_id,idx,aid,part.name,part.stat().st_size))
        # Build remote HLS manifest with our proxy route for ordered retrieval.
        lines = ["#EXTM3U", "#EXT-X-VERSION:3", "#EXT-X-TARGETDURATION:20", "#EXT-X-MEDIA-SEQUENCE:0"]
        # Read durations from ffmpeg playlist to preserve exact segment timings.
        durations = []
        if playlist.exists():
            for line in playlist.read_text(errors="ignore").splitlines():
                if line.startswith("#EXTINF:"):
                    try: durations.append(float(line.split(":")[1].split(",")[0]))
                    except: durations.append(20.0)
        for idx, part in enumerate(parts, start=1):
            dur = durations[idx-1] if idx-1 < len(durations) else 20.0
            lines += [f"#EXTINF:{dur:.3f},", f"{PUBLIC_BASE}/segment/{media_id}/{idx}"]
        lines.append("#EXT-X-ENDLIST")
        (LIBRARY/f"{media_id}.m3u8").write_text("\n".join(lines)+"\n", encoding="utf-8")
        # Registra os IDs já enviados no Worker. Se não houver configuração, mantém o modo bridge antigo.
        try:
            result = register_with_filmestoat(title, kind, media_id, duration, parts, playlist)
            if result:
                with db() as c:
                    c.execute("UPDATE media SET status='concluido', error=? WHERE id=?",
                              (f"Filmestoat: {result.get('playbackSource', 'registrado')} ({result.get('segmentCount', len(parts))} segmentos)", media_id))
            else:
                with db() as c: c.execute("UPDATE media SET status='concluido' WHERE id=?", (media_id,))
        except Exception as sync_error:
            # Upload Stoat já foi concluído; não repetir upload. Guardamos erro de registro para correção posterior.
            with db() as c:
                c.execute("UPDATE media SET status='stoat_enviado_sem_registro', error=? WHERE id=?",
                          (str(sync_error), media_id))
    except Exception as e:
        with db() as c: c.execute("UPDATE media SET status='erro', error=? WHERE id=?", (str(e),media_id))

@app.route("/", methods=["GET"])
def index():
    with db() as c: items = c.execute("SELECT * FROM media ORDER BY created DESC").fetchall()
    return render_template("index.html", items=items, max_mb=MAX_PART_MB)

@app.route("/upload", methods=["POST"])
def upload():
    f = request.files.get("file")
    if not f or not f.filename: flash("Selecione um arquivo de vídeo."); return redirect(url_for("index"))
    ext = Path(f.filename).suffix.lower()
    if ext not in (".mp4",".mkv",".mov",".avi",".m4v",".webm",".ts"):
        flash("Formato não reconhecido. Use MP4, MKV, MOV, AVI, M4V, WEBM ou TS."); return redirect(url_for("index"))
    title = (request.form.get("title") or Path(f.filename).stem).strip()[:180]
    kind = request.form.get("kind","Filme")
    media_id = uuid.uuid4().hex[:12]
    safe = re.sub(r"[^A-Za-z0-9._-]+","_",Path(f.filename).name)
    src = UPLOADS/f"{media_id}_{safe}"
    f.save(src)
    with db() as c:
        c.execute("INSERT INTO media VALUES(?,?,?,?,?,?,?,?)",
                  (media_id,title,kind,time.time(),"na_fila",f.filename,0,None))
    threading.Thread(target=process_media,args=(media_id,src,title,kind),daemon=True).start()
    flash(f"Processamento iniciado: {title}")
    return redirect(url_for("index"))

@app.route("/segment/<media_id>/<int:part_no>")
def segment(media_id, part_no):
    with db() as c:
        row = c.execute("SELECT attachment_id,filename FROM parts WHERE media_id=? AND part_no=?",(media_id,part_no)).fetchone()
    if not row: abort(404)
    # Proxy the Stoat attachment; filename is URL-escaped to avoid path ambiguity.
    url = f"{STOAT_FILES}/attachments/{row['attachment_id']}/{quote(row['filename'])}"
    upstream = requests.get(url, stream=True, timeout=60)
    if not upstream.ok: abort(upstream.status_code)
    return Response(upstream.iter_content(1024*256), content_type="video/mp2t",
                    headers={"Cache-Control":"public, max-age=3600"})

@app.route("/media/<media_id>/index.m3u8")
def media_playlist(media_id):
    p = LIBRARY/f"{media_id}.m3u8"
    if not p.exists(): abort(404)
    return send_from_directory(LIBRARY,p.name,mimetype="application/vnd.apple.mpegurl")

@app.route("/media/<media_id>.strm")
def strm(media_id):
    return Response(f"{PUBLIC_BASE}/media/{media_id}/index.m3u8\n",mimetype="text/plain")

@app.route("/health")
def health():
    return {"ok":True,"ffmpeg":bool(shutil.which("ffmpeg")),"stoat_configured":bool(TOKEN and CHANNEL)}

if __name__ == "__main__":
    app.run(host="0.0.0.0",port=int(os.getenv("PORT","5000")),debug=False,threaded=True)
