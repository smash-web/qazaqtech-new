/**
 * Фото по внешней ссылке (временный режим без Vercel Blob).
 * Wikimedia Commons разрешает хотлинк и сама отдаёт уменьшенные копии —
 * берём стандартные ширины миниатюр (другие Commons может не отдавать).
 */
const STEPS = [330, 500, 960, 1280, 1920]

/** Ссылка на миниатюру нужной ширины; для не-Commons или маленьких оригиналов — исходная ссылка */
export function sizedImage(url: string, want: number, origWidth?: number | null): string {
  url = url.split('?')[0] // Commons добавляет ?utm_source=… к ссылкам на оригиналы
  const m = url.match(/^(https:\/\/upload\.wikimedia\.org\/wikipedia\/commons)\/(\w\/\w\w)\/([^/?#]+)$/)
  if (!m) return url
  const w = STEPS.find((s) => s >= want) ?? STEPS[STEPS.length - 1]
  if (origWidth && w >= origWidth) return url
  const [, base, dir, name] = m
  // Миниатюры SVG Commons отдаёт в PNG: …/Name.svg/1280px-Name.svg.png
  const ext = /\.svg$/i.test(name) ? '.png' : ''
  return `${base}/thumb/${dir}/${name}/${w}px-${name}${ext}`
}

type MediaLike = {
  externalUrl?: string | null
  url?: string | null
  thumbnailURL?: string | null
  width?: number | null
  sizes?: Record<string, { url?: string | null; width?: number | null; height?: number | null } | undefined> | null
}

const SIZE_WIDTH: Record<string, number> = { card: 640, hero: 1280, og: 1200 }

/** afterRead для media: если задан externalUrl — подменяем url/sizes на внешние миниатюры */
export function applyExternalUrl<T extends MediaLike>(doc: T): T {
  const ext = doc?.externalUrl?.trim()
  if (!ext) return doc
  const sizes: NonNullable<MediaLike['sizes']> = { ...(doc.sizes || {}) }
  for (const [name, w] of Object.entries(SIZE_WIDTH)) {
    sizes[name] = { ...(sizes[name] || {}), url: sizedImage(ext, w, doc.width) }
  }
  return { ...doc, url: sizedImage(ext, 1280, doc.width), thumbnailURL: sizedImage(ext, 330, doc.width), sizes }
}
