'use client'

import { useField } from '@payloadcms/ui'

type Op = ['=' | '+' | '-', string]
type Stats = {
  wordsAdded?: number; wordsRemoved?: number; changeRatio?: number
  paragraphs?: [number, number]; headings?: [number, number]; listItems?: [number, number]
  sentenceWords?: [number, number]; paragraphWords?: [number, number]
}
type Analysis = { types?: string[]; summary?: string; changes?: { what?: string; why?: string }[] }

const pair = (label: string, v?: [number, number]) =>
  v && v[0] !== v[1] ? <span key={label}>{label}: {v[0]} → {v[1]}</span> : null

/** Правка редакции: текст ИИ с подсветкой — удалённое красным, добавленное зелёным */
export function EditDiff() {
  const { value: diff } = useField<Op[]>({ path: 'diff' })
  const { value: stats } = useField<Stats>({ path: 'stats' })
  const { value: analysis } = useField<Analysis>({ path: 'analysis' })
  if (!Array.isArray(diff) || !diff.length) return null
  const structure = [pair('абзацы', stats?.paragraphs), pair('подзаголовки', stats?.headings), pair('пункты списков', stats?.listItems), pair('слов в предложении', stats?.sentenceWords), pair('слов в абзаце', stats?.paragraphWords)].filter(Boolean)
  return (
    <div className="qt-diff">
      <p className="qt-diff__stats">
        <b className="qt-diff__plus">+{stats?.wordsAdded ?? 0}</b> / <b className="qt-diff__minus">−{stats?.wordsRemoved ?? 0}</b> слов
        {typeof stats?.changeRatio === 'number' && <> · изменено {Math.round(stats.changeRatio * 100)}% текста</>}
        {structure.length > 0 && <> · структура: {structure.map((s, i) => <span key={i}>{i ? ', ' : ''}{s}</span>)}</>}
      </p>
      {analysis?.summary && (
        <div className="qt-diff__analysis">
          <b>Разбор ИИ:</b> {analysis.summary}
          {analysis.types?.length ? <div className="qt-diff__types">{analysis.types.map((t) => <span key={t}>{t}</span>)}</div> : null}
        </div>
      )}
      <div className="qt-diff__text">
        {diff.map(([op, t], i) =>
          op === '=' ? <span key={i}>{t}</span> : op === '+' ? <ins key={i}>{t}</ins> : <del key={i}>{t}</del>,
        )}
      </div>
    </div>
  )
}
