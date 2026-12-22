// Persistência opcional das variáveis de instalação no Cloudflare KV.
//
// O binding DRIVEFLIN_CONFIG é opcional para permitir a publicação inicial
// usando o D1 já existente, sem exigir a criação prévia de um namespace KV.
// Quando o binding estiver presente, os valores abaixo são mesclados e
// persistidos no KV. Sem o binding, o Worker usa diretamente env/secrets.
//
// Segredos também podem ser cadastrados diretamente no Worker com Wrangler:
// npx wrangler secret put NOME_DA_VARIAVEL

export const KV_CONFIG_KEY = "config";
const CACHE_TTL_MS = 5000;

export const PERSISTED_VARS = [
  "GDRIVE_CLIENT_ID",
  "GDRIVE_CLIENT_SECRET",
  "GDRIVE_REFRESH_TOKEN",
  "GDRIVE_TEAM_DRIVE_ID",
  "TMDB_API_KEY",
  "RCLONE_PASS",
  "RCLONE_SALT",
] as const;

type Stored = Partial<Record<(typeof PERSISTED_VARS)[number], string>> & { updatedAt?: string };

let cache: { value: Stored; exp: number } | null = null;

function hasKV(env: any): boolean {
  return !!env?.DRIVEFLIN_CONFIG &&
    typeof env.DRIVEFLIN_CONFIG.get === "function" &&
    typeof env.DRIVEFLIN_CONFIG.put === "function";
}

async function readStored(env: any): Promise<Stored> {
  if (cache && Date.now() < cache.exp) return cache.value;
  let value: Stored = {};
  try {
    const raw = await env.DRIVEFLIN_CONFIG.get(KV_CONFIG_KEY);
    if (raw) value = JSON.parse(raw) as Stored;
  } catch (e) {
    console.error("[config] falha ao ler o KV:", (e as any)?.message || e);
    if (cache) return cache.value;
  }
  cache = { value, exp: Date.now() + CACHE_TTL_MS };
  return value;
}

export async function withPersistedVars<T extends Record<string, any>>(
  env: T,
  ctx?: { waitUntil?: (p: Promise<any>) => void }
): Promise<T> {
  // Sem KV, não bloqueia a inicialização: usa as variáveis/secrets do Worker.
  if (!hasKV(env)) return env;

  const stored = await readStored(env);
  const eff: any = { ...env };
  const next: Stored = { ...stored };
  let changed = false;

  for (const name of PERSISTED_VARS) {
    const fromEnv = String((env as any)[name] ?? "").trim();
    const fromKv = String(stored[name] ?? "").trim();
    if (fromEnv) {
      if (fromEnv !== fromKv) {
        next[name] = fromEnv;
        changed = true;
      }
    } else if (fromKv) {
      eff[name] = fromKv;
    }
  }

  if (changed) {
    next.updatedAt = new Date().toISOString();
    cache = { value: next, exp: Date.now() + CACHE_TTL_MS };
    const write = env.DRIVEFLIN_CONFIG.put(KV_CONFIG_KEY, JSON.stringify(next)).catch((e: any) => {
      console.error("[config] falha ao gravar no KV:", (e as any)?.message || e);
      cache = null;
    });
    if (ctx?.waitUntil) ctx.waitUntil(write);
    else await write;
  }
  return eff;
}
