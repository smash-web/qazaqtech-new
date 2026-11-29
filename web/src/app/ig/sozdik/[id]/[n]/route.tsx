import { ImageResponse } from 'next/og'
import sharp from 'sharp'
import { getCMS } from '@/lib/cms'
import { COVER_THEME, LOGO_RATIO } from '@/lib/cover'
import { loadFont } from '@/lib/ogFonts'
import { SITE } from '@/lib/site'

// Рубрика «IT сөздік»: 2 слайда 1080×1350 на белом фоне.
// 0 — хук (интригующий вопрос, термин не называется), 1 — термин и объяснение.
const W = 1080
const H = 1350
const PAD = 84

type Sozdik = { hook?: string; what?: string; example?: string; fact?: string }
type GlossaryDoc = { term: string; kk?: string | null; sozdik?: Sozdik | null }

async function logoLight(): Promise<string | null> {
  try {
    const r = await fetch(`${SITE.url}/brand/logo-light.png`, { cache: 'force-cache' })
    return r.ok ? `data:image/png;base64,${Buffer.from(await r.arrayBuffer()).toString('base64')}` : null
  } catch {
    return null
  }
}

function hookSize(n: number) {
  return n <= 40 ? 92 : n <= 60 ? 80 : n <= 80 ? 70 : 62
}

export async function GET(_req: Request, { params }: { params: Promise<{ id: string; n: string }> }) {
  const { id, n } = await params
  const idx = Number(n)
  const payload = await getCMS()
  let doc: GlossaryDoc | null = null
  try {
    doc = (await payload.findByID({ collection: 'glossary', id, depth: 0 })) as unknown as GlossaryDoc
  } catch {
    doc = null
  }
  const c = doc?.sozdik || {}
  if (!doc || !c.hook || !c.what || (idx !== 0 && idx !== 1)) return new Response('Not found', { status: 404 })

  const { ink, sky } = COVER_THEME
  const kkRaw = (doc.kk || doc.term).replace(/\s*\(.*?\)\s*$/, '')
  const kk = kkRaw.charAt(0).toLocaleUpperCase('kk-KZ') + kkRaw.slice(1)
  const en = doc.term.replace(/\s*\(.*?\)\s*$/, '')
  const host = SITE.url.replace(/^https?:\/\//, '')
  const muted = '#5B6B86'
  const allText = `IT СӨЗДІК${c.hook}${kk}${en}${c.what}${c.example || ''}${c.fact || ''}Бұл не?МысалыБілесіз бе?Жауабы келесі бетте${host}Жазылыңыз @techtalq.kz12/→·`
  const logo = await logoLight()
  const [black, bold, regular] = await Promise.all([
    loadFont('Inter', 800, allText), loadFont('Inter', 700, allText), loadFont('Inter', 500, allText),
  ])
  const fonts = [
    black && { name: 'Inter', data: black, weight: 800 as const, style: 'normal' as const },
    bold && { name: 'Inter', data: bold, weight: 700 as const, style: 'normal' as const },
    regular && { name: 'Inter', data: regular, weight: 500 as const, style: 'normal' as const },
  ].filter(Boolean) as { name: string; data: ArrayBuffer; weight: 800 | 700 | 500; style: 'normal' }[]

  const header = (
    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
      {logo ? <img src={logo} width={Math.round(LOGO_RATIO * 44)} height={44} alt="" /> : <div style={{ display: 'flex', fontSize: 34, fontWeight: 800, color: ink }}>TechTalQ</div>}
      <div style={{ display: 'flex', fontSize: 24, fontWeight: 800, letterSpacing: 3, padding: '10px 18px', borderRadius: 8,
        backgroundColor: sky, color: '#fff' }}>IT СӨЗДІК</div>
    </div>
  )
  const block = (label: string, text: string, size: number) => (
    <div style={{ display: 'flex', flexDirection: 'column', marginTop: 34 }}>
      <div style={{ display: 'flex', fontSize: 26, fontWeight: 800, letterSpacing: 1.5, color: sky }}>{label}</div>
      <div style={{ display: 'flex', fontSize: size, fontWeight: 500, lineHeight: 1.35, marginTop: 8, color: ink }}>{text}</div>
    </div>
  )

  const png = new ImageResponse(
    (
      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', position: 'relative',
        backgroundColor: '#ffffff', color: ink, fontFamily: 'Inter', padding: `${PAD - 12}px ${PAD}px ${PAD}px` }}>
        {/* фирменные круги-«лупы» — светло-голубые */}
        <div style={{ position: 'absolute', right: -280, top: idx === 0 ? 560 : -260, width: 760, height: 760, borderRadius: 9999,
          border: `110px solid ${sky}14`, display: 'flex' }} />
        {header}

        {idx === 0 ? (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center' }}>
            <div style={{ display: 'flex', width: 110, height: 10, borderRadius: 5, backgroundColor: sky }} />
            <div style={{ display: 'flex', fontSize: hookSize(c.hook.length), fontWeight: 800, lineHeight: 1.08,
              letterSpacing: -2, marginTop: 40, color: ink }}>{c.hook}</div>
            <div style={{ display: 'flex', alignItems: 'center', marginTop: 56 }}>
              <div style={{ display: 'flex', fontSize: 32, fontWeight: 700, padding: '16px 26px', borderRadius: 999,
                backgroundColor: ink, color: '#fff' }}>Жауабы келесі бетте →</div>
            </div>
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center' }}>
            <div style={{ display: 'flex', fontSize: kk.length > 22 ? 70 : 86, fontWeight: 800, lineHeight: 1.04, letterSpacing: -2.5, color: sky }}>{kk}</div>
            <div style={{ display: 'flex', fontSize: 34, fontWeight: 700, marginTop: 10, color: muted }}>{en}</div>
            <div style={{ display: 'flex', width: 110, height: 8, borderRadius: 4, backgroundColor: ink, marginTop: 28 }} />
            {block('БҰЛ НЕ?', c.what, c.what.length > 150 ? 36 : 40)}
            {c.example && block('МЫСАЛЫ', c.example, 34)}
            {c.fact && (
              <div style={{ display: 'flex', marginTop: 34, padding: '22px 26px', borderRadius: 18, backgroundColor: `${sky}12`,
                fontSize: 30, fontWeight: 700, lineHeight: 1.35, color: ink }}>
                {`Білесіз бе? ${c.fact}`}
              </div>
            )}
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 26, fontWeight: 700, color: muted }}>
          <div style={{ display: 'flex' }}>{idx === 0 ? host : 'Жазылыңыз @techtalq.kz'}</div>
          <div style={{ display: 'flex', color: sky }}>{idx === 0 ? '1/2 →' : '2/2'}</div>
        </div>
      </div>
    ),
    { width: W, height: H, fonts: fonts.length ? fonts : undefined },
  )

  const jpg = await sharp(Buffer.from(await png.arrayBuffer())).jpeg({ quality: 92, mozjpeg: true }).toBuffer()
  return new Response(new Uint8Array(jpg), {
    headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, s-maxage=31536000, immutable' },
  })
}
