import { ImageResponse } from 'next/og'
import sharp from 'sharp'
import { getCMS } from '@/lib/cms'
import { brandLogo, COVER_THEME, LOGO_RATIO } from '@/lib/cover'
import { loadFont } from '@/lib/ogFonts'
import { SITE } from '@/lib/site'

// Карусель рубрики «IT сөздік» (1080×1350, JPEG): 0 — обложка с термином, 1…N — слайды объяснения, N+1 — финал.
const W = 1080
const H = 1350
const PAD = 84

type Sozdik = { slides?: { title: string; text: string }[] }
type GlossaryDoc = { term: string; kk?: string | null; sozdik?: Sozdik | null }

function textSize(n: number) {
  return n <= 90 ? 50 : n <= 140 ? 45 : n <= 190 ? 41 : 37
}

function termSize(n: number) {
  return n <= 12 ? 120 : n <= 18 ? 100 : n <= 26 ? 84 : n <= 36 ? 70 : 60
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
  const slides = doc?.sozdik?.slides || []
  if (!doc || !slides.length || !Number.isInteger(idx) || idx < 0 || idx > slides.length + 1) {
    return new Response('Not found', { status: 404 })
  }

  const { ink, sky } = COVER_THEME
  const total = slides.length + 2
  const kkRaw = (doc.kk || doc.term).replace(/\s*\(.*?\)\s*$/, '')
  const kk = kkRaw.charAt(0).toLocaleUpperCase('kk-KZ') + kkRaw.slice(1)
  const en = doc.term.replace(/\s*\(.*?\)\s*$/, '')
  const cover = idx === 0
  const last = idx === slides.length + 1
  const slide = !cover && !last ? slides[idx - 1] : null
  const host = SITE.url.replace(/^https?:\/\//, '')
  const lastLines = ['Күн сайын — бір жаңа IT термин', 'Сақтап қойыңыз', 'Жазылыңыз: @techtalq.kz']
  const allText = `IT СӨЗДІК${kk}${en}${slide?.title || ''}${slide?.text || ''}${lastLines.join('')}${host}Күннің терминіАғылшыншаБүгінгі сөз0123456789/→#`
  const logoSrc = await brandLogo(SITE.url, cover ? 'white' : 'dark') // на синей обложке — белый логотип
  const [black, bold, regular] = await Promise.all([
    loadFont('Inter', 800, allText), loadFont('Inter', 700, allText), loadFont('Inter', 500, allText),
  ])
  const fonts = [
    black && { name: 'Inter', data: black, weight: 800 as const, style: 'normal' as const },
    bold && { name: 'Inter', data: bold, weight: 700 as const, style: 'normal' as const },
    regular && { name: 'Inter', data: regular, weight: 500 as const, style: 'normal' as const },
  ].filter(Boolean) as { name: string; data: ArrayBuffer; weight: 800 | 700 | 500; style: 'normal' }[]

  const tag = (
    <div style={{ display: 'flex' }}>
      <div style={{ display: 'flex', fontSize: 24, fontWeight: 800, letterSpacing: 3, padding: '10px 18px', borderRadius: 8,
        backgroundColor: sky, color: '#fff' }}>IT СӨЗДІК</div>
    </div>
  )

  const png = new ImageResponse(
    (
      <div style={{ width: '100%', height: '100%', display: 'flex', flexDirection: 'column', position: 'relative',
        backgroundColor: cover ? sky : ink, color: '#fff', fontFamily: 'Inter', padding: `${PAD - 12}px ${PAD}px ${PAD}px` }}>
        <div style={{ position: 'absolute', right: -260, top: -220, width: 760, height: 760, borderRadius: 9999,
          border: `110px solid ${cover ? '#ffffff' : sky}${cover ? '22' : '18'}`, display: 'flex' }} />
        <div style={{ position: 'absolute', left: -180, bottom: -260, width: 520, height: 520, borderRadius: 9999,
          border: `80px solid ${cover ? '#ffffff' : sky}${cover ? '18' : '10'}`, display: 'flex' }} />

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          {logoSrc ? <img src={logoSrc} width={Math.round(LOGO_RATIO * 42)} height={42} alt="" /> : <div style={{ display: 'flex', fontSize: 34, fontWeight: 800 }}>TechTalQ</div>}
          <div style={{ display: 'flex', fontSize: 26, fontWeight: 700, color: 'rgba(255,255,255,0.65)' }}>{`${idx + 1}/${total}`}</div>
        </div>

        {cover ? (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center' }}>
            <div style={{ display: 'flex' }}>
              <div style={{ display: 'flex', fontSize: 26, fontWeight: 800, letterSpacing: 3, padding: '10px 18px', borderRadius: 8,
                backgroundColor: ink, color: '#fff' }}>IT СӨЗДІК</div>
            </div>
            <div style={{ display: 'flex', fontSize: 30, fontWeight: 700, marginTop: 44, color: 'rgba(255,255,255,0.85)' }}>Бүгінгі сөз</div>
            <div style={{ display: 'flex', fontSize: termSize(kk.length), fontWeight: 800, lineHeight: 1.02, letterSpacing: -3, marginTop: 14 }}>{kk}</div>
            <div style={{ display: 'flex', width: 110, height: 8, borderRadius: 4, backgroundColor: ink, marginTop: 40 }} />
            <div style={{ display: 'flex', fontSize: 30, fontWeight: 700, marginTop: 34, color: 'rgba(255,255,255,0.8)' }}>Ағылшынша</div>
            <div style={{ display: 'flex', fontSize: 54, fontWeight: 800, marginTop: 8, color: ink }}>{en}</div>
          </div>
        ) : last ? (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center', alignItems: 'flex-start' }}>
            {tag}
            <div style={{ display: 'flex', fontSize: 92, fontWeight: 800, lineHeight: 1.05, letterSpacing: -2, marginTop: 44 }}>{kk}</div>
            <div style={{ display: 'flex', width: 96, height: 8, borderRadius: 4, backgroundColor: sky, marginTop: 36 }} />
            {lastLines.map((l, i) => (
              <div key={i} style={{ display: 'flex', fontSize: 42, fontWeight: i === 2 ? 800 : 500, marginTop: i ? 22 : 40,
                color: i === 2 ? sky : 'rgba(255,255,255,0.88)' }}>{l}</div>
            ))}
          </div>
        ) : (
          <div style={{ display: 'flex', flexDirection: 'column', flex: 1, justifyContent: 'center' }}>
            {tag}
            <div style={{ display: 'flex', fontSize: 34, fontWeight: 700, marginTop: 40, color: sky }}>{kk}</div>
            <div style={{ display: 'flex', fontSize: 66, fontWeight: 800, lineHeight: 1.1, letterSpacing: -1.5, marginTop: 14 }}>{slide!.title}</div>
            <div style={{ display: 'flex', fontSize: textSize(slide!.text.length), fontWeight: 500, lineHeight: 1.35,
              marginTop: 34, color: 'rgba(255,255,255,0.9)' }}>{slide!.text}</div>
          </div>
        )}

        <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', fontSize: 26, fontWeight: 700,
          color: 'rgba(255,255,255,0.65)' }}>
          <div style={{ display: 'flex' }}>{host}</div>
          {!last && <div style={{ display: 'flex', color: cover ? ink : sky }}>→</div>}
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
