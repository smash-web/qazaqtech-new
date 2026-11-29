// Загрузка готового рилса в Supabase Storage (бакет `reels`, публичное чтение).
// Вызывает только workflow сборки рилсов: проверяем OIDC-токен GitHub Actions (те же условия, что в конвейере),
// выдаём одноразовую подписанную ссылку на загрузку одного файла. Старые видео (>10 дней) удаляем — лимит 1 ГБ.
import { createClient } from 'npm:@supabase/supabase-js@2'
import { createRemoteJWKSet, jwtVerify } from 'npm:jose@5'

const ISSUER = 'https://token.actions.githubusercontent.com'
const AUDIENCE = 'techtalq-reels'
const REPO = 'smash-web/qazaqtech-new'
const BUCKET = 'reels'
const KEEP_DAYS = 10
const jwks = createRemoteJWKSet(new URL(`${ISSUER}/.well-known/jwks`))

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })

async function cleanup(sb: ReturnType<typeof createClient>) {
  const { data } = await sb.storage.from(BUCKET).list('', { limit: 1000, sortBy: { column: 'created_at', order: 'asc' } })
  const cutoff = Date.now() - KEEP_DAYS * 86400_000
  const old = (data || []).filter((f) => f.created_at && Date.parse(f.created_at) < cutoff).map((f) => f.name)
  if (old.length) await sb.storage.from(BUCKET).remove(old)
  return old.length
}

Deno.serve(async (req) => {
  if (req.method !== 'POST') return json({ error: 'method' }, 405)
  const token = (req.headers.get('Authorization') || '').replace(/^Bearer\s+/i, '')
  try {
    const { payload } = await jwtVerify(token, jwks, { issuer: ISSUER, audience: AUDIENCE, algorithms: ['RS256'] })
    if (payload.repository !== REPO || payload.ref !== 'refs/heads/main' ||
        !String(payload.workflow_ref || '').startsWith(`${REPO}/.github/workflows/reels.yml@`)) {
      return json({ error: 'forbidden' }, 403)
    }
  } catch {
    return json({ error: 'unauthorized' }, 401)
  }
  const { name } = await req.json().catch(() => ({ name: '' }))
  if (typeof name !== 'string' || !/^[a-z0-9][a-z0-9-]{2,120}\.mp4$/.test(name)) return json({ error: 'bad name' }, 400)
  const sb = createClient(Deno.env.get('SUPABASE_URL')!, Deno.env.get('SUPABASE_SERVICE_ROLE_KEY')!)
  const removed = await cleanup(sb).catch(() => 0)
  const { data, error } = await sb.storage.from(BUCKET).createSignedUploadUrl(name, { upsert: true })
  if (error || !data) return json({ error: error?.message || 'sign failed' }, 500)
  const publicUrl = sb.storage.from(BUCKET).getPublicUrl(name).data.publicUrl
  return json({ uploadUrl: data.signedUrl, publicUrl, removed })
})
