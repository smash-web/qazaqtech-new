import { NextResponse } from 'next/server'
import { getCMS } from '@/lib/cms'
import { hasRole } from '@/access'
import { IG_SETTINGS, graph, igRedirectUri, readState } from '@/lib/instagram'
import { SITE } from '@/lib/site'

export const dynamic = 'force-dynamic'
const BACK = `${SITE.url}/admin/globals/instagram-settings`
const fail = (msg: string) => NextResponse.redirect(`${BACK}?ig_error=${encodeURIComponent(msg)}`)

/** Шаг 2: Meta вернула код — меняем его на токен, находим аккаунт Instagram и сохраняем в настройках */
export async function GET(req: Request) {
  const q = new URL(req.url).searchParams
  if (q.get('error') || q.get('error_reason')) {
    return fail(`Meta: подключение отменено (${q.get('error_description') || q.get('error_reason') || q.get('error')})`)
  }
  const payload = await getCMS()
  // Кто начал подключение — берём из подписанного state (его выдаёт только /instagram/connect разработчику).
  // На сессию не полагаемся: после диалога Meta браузер может вернуться без cookie админки.
  const raw = readState(q.get('state'))
  if (!raw) return fail('Ссылка подключения устарела (действует 15 минут) — нажмите «Подключить Instagram» ещё раз.')
  const [uid, mode] = raw.split('~')
  const starter = await payload.findByID({ collection: 'users', id: uid, overrideAccess: true, depth: 0 }).catch(() => null)
  if (!starter || !hasRole(starter as never, 'developer')) {
    return fail('Подключать Instagram может только разработчик.')
  }
  const code = q.get('code') || ''
  if (!code) return fail('Meta не вернула код подключения.')

  const appId = process.env.META_APP_ID || ''
  const secret = process.env.META_APP_SECRET || ''
  try {
    const tok = await graph('oauth/access_token', { client_id: appId, client_secret: secret, redirect_uri: igRedirectUri(), code })
    const token = String(tok.access_token || '')
    if (!token) throw new Error('Meta не выдала токен')

    if (mode === 'reels') {
      // Токен пользователя → долгосрочный (~60 дней); проверяем, что им виден наш аккаунт Instagram
      const long = await graph('oauth/access_token', {
        grant_type: 'fb_exchange_token', client_id: appId, client_secret: secret, fb_exchange_token: token,
      }).catch(() => ({ access_token: token, expires_in: 0 }) as Record<string, unknown>)
      const reelsToken = String(long.access_token || token)
      const sec = Number(long.expires_in || 0)
      const settings = (await payload.findGlobal({ slug: IG_SETTINGS, overrideAccess: true })) as { igUserId?: string }
      if (!settings.igUserId) throw new Error('Сначала подключите Instagram основной кнопкой.')
      const who = await graph(settings.igUserId, { fields: 'username', access_token: reelsToken })
      const me = await graph('me', { fields: 'name', access_token: reelsToken }).catch(() => ({}) as Record<string, unknown>)
      await payload.updateGlobal({
        slug: IG_SETTINGS,
        overrideAccess: true,
        data: {
          reelsAccessToken: reelsToken,
          reelsTokenExpiresAt: sec > 0 ? new Date(Date.now() + sec * 1000).toISOString() : null,
          reelsConnectedBy: `${String(me.name || '')} → @${String(who.username || '')}`,
        },
      } as never)
      return NextResponse.redirect(`${BACK}?ig=reels`)
    }

    // Срок жизни: у токена системного пользователя expires_at = 0 (бессрочный)
    let expiresAt: string | null = null
    try {
      const dbg = await graph('debug_token', { input_token: token, access_token: `${appId}|${secret}` })
      const exp = Number((dbg.data as { expires_at?: number } | undefined)?.expires_at || 0)
      if (exp > 0) expiresAt = new Date(exp * 1000).toISOString()
    } catch { /* срок не критичен */ }

    const acc = await graph('me/assigned_instagram_accounts', { fields: 'id,username', access_token: token })
    const list = (acc.data as { id: string; username?: string }[] | undefined) || []
    if (!list.length) throw new Error('В доступе нет ни одного аккаунта Instagram — при входе выберите аккаунт канала.')
    const ig = list[0]

    const now = new Date().toISOString()
    await payload.updateGlobal({
      slug: IG_SETTINGS,
      overrideAccess: true,
      data: {
        username: ig.username || '',
        igUserId: String(ig.id),
        accessToken: token,
        tokenUpdatedAt: now,
        tokenExpiresAt: expiresAt,
        lastError: list.length > 1 ? `Доступно аккаунтов: ${list.length}; выбран @${ig.username}.` : '',
      },
    } as never)
  } catch (e) {
    return fail(e instanceof Error ? e.message.slice(0, 300) : 'Не удалось подключить Instagram.')
  }
  return NextResponse.redirect(`${BACK}?ig=connected`)
}
