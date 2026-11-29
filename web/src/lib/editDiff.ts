/**
 * Сравнение версий статьи для журнала правок редакции.
 * Lexical → блоки (абзац / подзаголовок / пункт списка / цитата) → текст со структурными метками,
 * пословный diff (LCS) и сводка: что и насколько поменялось в тексте и структуре.
 */

export type Block = { kind: 'p' | 'h' | 'li' | 'quote'; text: string }
export type DiffOp = ['=' | '+' | '-', string]

type LexNode = { type?: string; text?: string; tag?: string; children?: LexNode[] }

function nodeText(n: LexNode): string {
  if (typeof n.text === 'string') return n.text
  if (n.type === 'linebreak') return ' '
  return (n.children || []).map(nodeText).join('')
}

/** Lexical JSON → плоский список блоков */
export function lexicalBlocks(content: unknown): Block[] {
  const root = (content as { root?: LexNode } | null)?.root
  const out: Block[] = []
  const walk = (nodes: LexNode[] | undefined) => {
    for (const n of nodes || []) {
      const text = nodeText(n).replace(/\s+/g, ' ').trim()
      if (n.type === 'heading') { if (text) out.push({ kind: 'h', text }) }
      else if (n.type === 'list') { for (const li of n.children || []) { const t = nodeText(li).replace(/\s+/g, ' ').trim(); if (t) out.push({ kind: 'li', text: t }) } }
      else if (n.type === 'quote') { if (text) out.push({ kind: 'quote', text }) }
      else if (n.type === 'paragraph') { if (text) out.push({ kind: 'p', text }) }
      else if (n.children) walk(n.children)
    }
  }
  walk(root?.children)
  return out
}

const PREFIX: Record<Block['kind'], string> = { p: '', h: '## ', li: '- ', quote: '> ' }

/** Блоки → читаемый текст (как в промпте писателя: «## » подзаголовки, «- » списки) */
export const blocksText = (blocks: Block[]) => blocks.map((b) => PREFIX[b.kind] + b.text).join('\n\n')

const tokenize = (s: string) => s.match(/\n+|[^\s]+|[ \t]+/g) || []

/** Пословный diff; соседние операции одного типа склеиваются */
export function wordDiff(a: string, b: string): DiffOp[] {
  const x = tokenize(a)
  const y = tokenize(b)
  // общий префикс/суффикс — чтобы таблица LCS была маленькой
  let pre = 0
  while (pre < x.length && pre < y.length && x[pre] === y[pre]) pre++
  let suf = 0
  while (suf < x.length - pre && suf < y.length - pre && x[x.length - 1 - suf] === y[y.length - 1 - suf]) suf++
  const xs = x.slice(pre, x.length - suf)
  const ys = y.slice(pre, y.length - suf)
  const ops: DiffOp[] = []
  const push = (op: DiffOp[0], t: string) => {
    const last = ops[ops.length - 1]
    if (last && last[0] === op) last[1] += t
    else ops.push([op, t])
  }
  if (pre) push('=', x.slice(0, pre).join(''))
  if (xs.length * ys.length > 4_000_000) {
    // слишком длинно для LCS — считаем блок целиком заменённым
    push('-', xs.join(''))
    push('+', ys.join(''))
  } else {
    const n = xs.length, m = ys.length
    const dp = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1))
    for (let i = n - 1; i >= 0; i--)
      for (let j = m - 1; j >= 0; j--)
        dp[i][j] = xs[i] === ys[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1])
    let i = 0, j = 0
    while (i < n && j < m) {
      if (xs[i] === ys[j]) { push('=', xs[i]); i++; j++ }
      else if (dp[i + 1][j] >= dp[i][j + 1]) { push('-', xs[i]); i++ }
      else { push('+', ys[j]); j++ }
    }
    while (i < n) push('-', xs[i++])
    while (j < m) push('+', ys[j++])
  }
  if (suf) push('=', x.slice(x.length - suf).join(''))
  return ops
}

const words = (s: string) => (s.match(/[^\s#>\-]+/g) || []).length
const count = (bs: Block[], k: Block['kind']) => bs.filter((b) => b.kind === k).length

/** Ритм текста: средняя длина предложения и абзаца в словах */
function rhythm(bs: Block[]): { sentence: number; paragraph: number } {
  const paras = bs.filter((b) => b.kind === 'p')
  const sentences = paras.flatMap((b) => b.text.split(/(?<=[.!?…])\s+/)).filter((x) => x.trim())
  const total = paras.reduce((s, b) => s + words(b.text), 0)
  const r = (x: number) => Math.round(x * 10) / 10
  return { sentence: r(total / Math.max(1, sentences.length)), paragraph: r(total / Math.max(1, paras.length)) }
}

export type EditStats = {
  wordsBefore: number
  wordsAfter: number
  wordsAdded: number
  wordsRemoved: number
  changeRatio: number // доля изменённых слов, 0–1
  paragraphs: [number, number]
  headings: [number, number]
  listItems: [number, number]
  sentenceWords: [number, number] // средняя длина предложения, слов: было → стало
  paragraphWords: [number, number] // средняя длина абзаца, слов
  titleChanged: boolean
  excerptChanged: boolean
  textChanged: boolean
}

export function editStats(
  before: { title: string; excerpt: string; blocks: Block[] },
  after: { title: string; excerpt: string; blocks: Block[] },
  ops: DiffOp[],
): EditStats {
  const added = ops.filter((o) => o[0] === '+').reduce((s, o) => s + words(o[1]), 0)
  const removed = ops.filter((o) => o[0] === '-').reduce((s, o) => s + words(o[1]), 0)
  const wb = words(blocksText(before.blocks))
  const wa = words(blocksText(after.blocks))
  return {
    wordsBefore: wb,
    wordsAfter: wa,
    wordsAdded: added,
    wordsRemoved: removed,
    changeRatio: Math.min(1, Math.round(((added + removed) / Math.max(1, wb + wa)) * 1000) / 1000),
    paragraphs: [count(before.blocks, 'p'), count(after.blocks, 'p')],
    headings: [count(before.blocks, 'h'), count(after.blocks, 'h')],
    listItems: [count(before.blocks, 'li'), count(after.blocks, 'li')],
    sentenceWords: [rhythm(before.blocks).sentence, rhythm(after.blocks).sentence],
    paragraphWords: [rhythm(before.blocks).paragraph, rhythm(after.blocks).paragraph],
    titleChanged: before.title !== after.title,
    excerptChanged: before.excerpt !== after.excerpt,
    textChanged: ops.some((o) => o[0] !== '='),
  }
}
