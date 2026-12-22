
export interface StoatSegment {
  attachmentId: string;
  duration: number;
}

const STOAT_CDN = "https://cdn.stoatusercontent.com/attachments";

export function getStoatAttachmentUrl(attachmentId: string): string {
  const id = String(attachmentId || "").trim();

  if (!/^[A-Za-z0-9_-]+$/.test(id)) {
    throw new Error("ID de anexo Stoat inválido.");
  }

  return `${STOAT_CDN}/${encodeURIComponent(id)}`;
}

export function buildStoatPlaylist(
  segments: StoatSegment[],
  segmentPath = "segments",
  apiKey = ""
): string {
  if (!segments.length) {
    throw new Error("Nenhum segmento encontrado para este vídeo.");
  }

  const durations = segments.map(segment => {
    const duration = Number(segment.duration);

    if (!Number.isFinite(duration) || duration <= 0) {
      throw new Error("Duração de segmento inválida.");
    }

    return duration;
  });

  const targetDuration = Math.ceil(Math.max(...durations));

  const lines = [
    "#EXTM3U",
    "#EXT-X-VERSION:3",
    `#EXT-X-TARGETDURATION:${targetDuration}`,
    "#EXT-X-MEDIA-SEQUENCE:0",
    "#EXT-X-PLAYLIST-TYPE:VOD"
  ];

  segments.forEach((segment, index) => {
    lines.push(`#EXTINF:${durations[index].toFixed(6)},`);
    const auth = apiKey ? `?api_key=${encodeURIComponent(apiKey)}` : "";
    lines.push(`${segmentPath}/${index}.ts${auth}`);
  });

  lines.push("#EXT-X-ENDLIST");

  return lines.join("\n") + "\n";
}
