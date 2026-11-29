import { ImageResponse } from 'next/og'
import sharp from 'sharp'
import { getCMS } from '@/lib/cms'
import { brandLogo, COVER_THEME, LOGO_RATIO } from '@/lib/cover'
import { loadFont } from '@/lib/ogFonts'
import { SITE } from '@/lib/site'
import { asCategory } from '@/lib/types'

// Слайды карусели для Instagram, 1080×1350 (4:5), JPEG.
// /ig/<slug> — обложка (отдельный маршрут), /ig/<slug>/1…N — факты, /ig/<slug>/N+1 — финальный слайд.
// Тексты слайдов — в статье (поле carousel), их пишет ИИ в конвейере.
const W = 1080
const H = 1350
const PAD = 84

type Slide = { title: string; text: string }

function textSize(n: number) {
  return n <= 90 ? 50 : n <= 140 ? 45 : n <= 190 ? 41 : 37
}

export async function GET(_req: Request, { params }: { params: Promise<{ slug: string; n: string }> }) {
  const { slug, n } = await params
  const idx = Number(n)
  const payload = await getCMS()
  const res = await payload.find({
    collection: 'articles', where: { and: [{ status: { equals: 'published' } }, { slug: { equals: slug } }] },
    limit: 1, depth: 1,
  })
  const article = res.docs[0] as unknown as { title: string; category?: unknown; carousel?: { slides?: Slide[] } | null } | undefined
  const slides = article?.carousel?.slides || []
  if (!article || !Number.isInteger(idx) || idx < 1 || idx > slides.length + 1) return new Response('Not found', { status: 404 })

  const { ink, sky } = COVER_THEME
  const total = slides.length + 2
  const last = idx === slides.length + 1
  const slide = last ? null : slides[idx - 1]
  const host = SITE.url.replace(/^https?:\/\//, '')
  const label = (asCategory(article.category as never)?.name || 'Технология').toLocaleUpperCase('kk-KZ')
  const lastTitle = 'Толығырақ — сайтта'
  const lastLines = [`Толық жаңалықты ${host} сайтынан оқыңыз`, 'Пікіріңізді жазыңыз', 'Жазылыңыз: @techtalq.kz']
  const allText = `${slide?.title || ''}${slide?.text || ''}${label}${lastTitle}${lastLines.join('')}${host}0123456789/→`
  const logoSrc = await brandLogo(SITE.url)
  const [black, bold, regular] = await Promise.all([
    loadFont('Inter', 800, allText), loadFont('Inter', 700, allText), loadFont('Inter', 500, allText),
  ])
  const fonts = [
    black && { name: 'Inter', data: black, weight: 800 as const, style: 'normal' as const },
    bold && { name: 'Inter', data: bold, weight: 700 as const, style: 'normal' as const },
    regular && { name: 'Inter', data: regular, weight: 500 as const, style: 'normal' as const },
  ].filter(Boolean) as { name: string; data: ArrayBuffer; weight: 800 | 700 | 500; style: 'normal' }[]

  const png = new ImageResponse(
    (
      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', position: 'relative',
        backgroundColor: ink, color: '#fff', fontFamily: 'Inter', padding: `${PAD - 12}px ${PAD}px ${PAD}px` }}>
        {/* фоновые круги — фирменный знак-лупа, едва заметно */}
        <div style={{ position: 'absolute', right: -260, top: -220, width: 760, height: 760, borderRadius: 9999,
          border: `110px solid ${sky}18`, display: 'flex' }} />
        <div style={{ position: 'absolute', left: -180, bottom: -260, width: 520, height: 520, borderRadius: 9999,
          border: `80px solid ${sky}10`, display: 'flex' }} />

        {/* шапка: логотип и номер слайда */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          {logoSrc ? <img src={logoSrc} width={Math.round(LOGO_RATIO * 42)} height={42} alt="" /> : <div style={{ display: 'flex', fontSize: 34, fontWeight: 800 }}>TechTalQ</div>}
          <div style={{ display: 'flex', fontSize: 26, fontWeight: 700, color: 'rgba(255,255,255,0.55)' }}>{`${idx + 1}/${total}`}</div>
        </div>

        {last ? (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center', alignItems: 'flex-start' }}>
            {logoSrc && <img src={logoSrc} width={Math.round(LOGO_RATIO * 110)} height={110} alt="" />}
            <div style={{ display: 'flex', fontSize: 70, fontWeight: 800, lineHeight: 1.1, letterSpacing: -1.5, marginTop: 56 }}>{lastTitle}</div>
            <div style={{ display: 'flex', width: 96, height: 8, borderRadius: 4, backgroundColor: sky, marginTop: 36 }} />
            {lastLines.map((l, i) => (
              <div key={i} style={{ display: 'flex', fontSize: 40, fontWeight: i === 2 ? 800 : 500, marginTop: i ? 22 : 40,
                color: i === 2 ? sky : 'rgba(255,255,255,0.88)' }}>{l}</div>
            ))}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center' }}>
            <div style={{ display: 'flex' }}>
              <div style={{ display: 'flex', fontSize: 22, fontWeight: 800, letterSpacing: 2.5, padding: '9px 16px',
                borderRadius: 8, backgroundColor: sky, color: '#fff' }}>{label}</div>
            </div>
            <div style={{ display: 'flex', fontSize: 120, fontWeight: 800, color: sky, lineHeight: 1, marginTop: 44, letterSpacing: -4 }}>
              {String(idx).padStart(2, '0')}
            </div>
            <div style={{ display: 'flex', fontSize: 62, fontWeight: 800, lineHeight: 1.1, letterSpacing: -1.5, marginTop: 22 }}>
              {slide!.title}
            </div>
            <div style={{ display: 'flex', fontSize: textSize(slide!.text.length), fontWeight: 500, lineHeight: 1.35,
              marginTop: 34, color: 'rgba(255,255,255,0.9)' }}>
              {slide!.text}
            </div>
          </div>
        )}

        {/* подвал: сайт и подсказка листать */}
        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 26, fontWeight: 700,
          color: 'rgba(255,255,255,0.55)' }}>
          <div style={{ display: 'flex' }}>{host}</div>
          {!last && <div style={{ display: 'flex', color: sky }}>→</div>}
        </div>
      </div>
    ),
    { width: W, height: H, fonts: fonts.length ? fonts : undefined },
  )

  const jpg = await sharp(Buffer.from(await png.arrayBuffer())).jpeg({ quality: 90, mozjpeg: true }).toBuffer()
  return new Response(new Uint8Array(jpg), {
    headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'public, max-age=31536000, s-maxage=31536000, immutable' },
  })
}
