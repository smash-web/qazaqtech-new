import type { CollectionAfterChangeHook, CollectionConfig } from 'payload'
import { hiddenUnless, isEditor, isStaff } from '../access'
import { blocksText, editStats, lexicalBlocks, wordDiff, type Block } from '../lib/editDiff'

/**
 * Обучение ИИ на правках редакции.
 *  1. «Правки редакции» — каждая правка человека в статье, подготовленной ИИ: было / стало, пословный diff,
 *     сводка изменений текста и структуры. Сохранения одного редактора подряд (в пределах 30 минут)
 *     склеиваются в одну правку: «было» — версия ИИ до первого сохранения.
 *  2. Конвейер раз в день разбирает новые правки ИИ-аналитиком (что поменяли и зачем) и выводит
 *     обобщённые правила → «Правила для ИИ». Подтверждённые правила писатель учитывает в новых статьях.
 */

const MERGE_WINDOW_MS = 30 * 60 * 1000

type Snap = { title: string; excerpt: string; blocks: Block[] }
const snap = (d: Record<string, unknown> | null | undefined): Snap => ({
  title: String(d?.title || ''),
  excerpt: String(d?.excerpt || ''),
  blocks: lexicalBlocks(d?.content),
})
const sameText = (a: Snap, b: Snap) =>
  a.title === b.title && a.excerpt === b.excerpt && blocksText(a.blocks) === blocksText(b.blocks)

/** Короткая сводка для списка: «+12 / −30 слов · заголовок · структура» */
function summarize(st: ReturnType<typeof editStats>): string {
  const parts = [`+${st.wordsAdded} / −${st.wordsRemoved} слов (${Math.round(st.changeRatio * 100)}%)`]
  if (st.titleChanged) parts.push('заголовок')
  if (st.excerptChanged) parts.push('анонс')
  const [p0, p1] = st.paragraphs, [h0, h1] = st.headings, [l0, l1] = st.listItems
  if (p0 !== p1 || h0 !== h1 || l0 !== l1) parts.push('структура')
  return parts.join(' · ')
}

/** afterChange для статей: записывает правку человека в статье ИИ */
export const trackEditorialEdit: CollectionAfterChangeHook = async ({ doc, previousDoc, operation, req }) => {
  try {
    const user = req.user as { id?: number | string; role?: string; name?: string | null; email?: string } | null
    if (operation !== 'update' || !user || user.role === 'bot' || !previousDoc || !doc?.aiGenerated) return doc
    const before = snap(previousDoc)
    const after = snap(doc)
    if (sameText(before, after)) return doc // кнопки соцсетей, статус, рубрика — не правка текста
    const editor = user.name || user.email || String(user.id || '')
    const { payload } = req
    // склейка: последняя ещё не разобранная правка того же редактора за 30 минут
    const recent = await payload.find({
      collection: 'article-edits',
      where: { and: [{ article: { equals: doc.id } }, { editor: { equals: editor } }, { analyzedAt: { exists: false } }] },
      sort: '-updatedAt', limit: 1, depth: 0, req, overrideAccess: true,
    })
    const prev = recent.docs[0] as { id: number | string; updatedAt: string; blocksBefore?: Block[]; titleBefore?: string; excerptBefore?: string; editCount?: number } | undefined
    const merge = prev && Date.now() - Date.parse(prev.updatedAt) < MERGE_WINDOW_MS
    const base: Snap = merge
      ? { title: prev.titleBefore || '', excerpt: prev.excerptBefore || '', blocks: prev.blocksBefore || [] }
      : before
    if (sameText(base, after)) {
      // правку откатили к версии ИИ — записывать нечего
      if (merge) await payload.delete({ collection: 'article-edits', id: prev.id, req, overrideAccess: true })
      return doc
    }
    const textBefore = blocksText(base.blocks)
    const textAfter = blocksText(after.blocks)
    const full = (s: Snap, t: string) => `# ${s.title}\n\n${s.excerpt}\n\n${t}`
    const diff = wordDiff(full(base, textBefore), full(after, textAfter))
    const stats = editStats(base, after, diff)
    const data = {
      article: doc.id,
      editor,
      articleStatus: String(doc.status || ''),
      titleBefore: base.title, titleAfter: after.title,
      excerptBefore: base.excerpt, excerptAfter: after.excerpt,
      textBefore, textAfter,
      blocksBefore: base.blocks,
      diff,
      stats,
      summary: summarize(stats),
      editCount: (merge ? prev.editCount || 1 : 0) + 1,
    }
    if (merge) await payload.update({ collection: 'article-edits', id: prev.id, data, req, overrideAccess: true })
    else await payload.create({ collection: 'article-edits', data, req, overrideAccess: true })
  } catch (err) {
    // журнал правок не должен мешать сохранению статьи
    req.payload.logger.error({ err }, 'article-edits: не удалось записать правку')
  }
  return doc
}

export const ArticleEdits: CollectionConfig = {
  slug: 'article-edits',
  labels: { singular: 'Правка редакции', plural: 'Правки редакции' },
  admin: {
    group: 'Обучение ИИ',
    useAsTitle: 'titleAfter',
    defaultColumns: ['titleAfter', 'summary', 'editor', 'analyzedAt', 'updatedAt'],
    hidden: hiddenUnless('developer', 'admin', 'editor'),
    description:
      'Что редакция исправляет в статьях ИИ. Записывается само при сохранении статьи ИИ. Через 30–60 минут после правки ИИ разбирает её и выводит правила.',
  },
  defaultSort: '-updatedAt',
  access: { read: isStaff, create: () => false, update: isStaff, delete: isEditor },
  fields: [
    { name: 'diffView', type: 'ui', admin: { components: { Field: '/components/admin/EditDiff#EditDiff' } } },
    { name: 'article', label: 'Статья', type: 'relationship', relationTo: 'articles', index: true, admin: { readOnly: true } },
    {
      type: 'row',
      fields: [
        { name: 'editor', label: 'Редактор', type: 'text', index: true, admin: { readOnly: true } },
        { name: 'articleStatus', label: 'Статус статьи', type: 'text', admin: { readOnly: true } },
        { name: 'editCount', label: 'Сохранений', type: 'number', admin: { readOnly: true } },
      ],
    },
    { name: 'summary', label: 'Что изменено', type: 'text', admin: { readOnly: true } },
    { name: 'analysis', label: 'Разбор ИИ', type: 'json', admin: { readOnly: true, description: 'Типы правок и выводы аналитика' } },
    { name: 'analyzedAt', label: 'Разобрано', type: 'date', index: true, admin: { readOnly: true } },
    { name: 'stats', label: 'Сводка', type: 'json', admin: { readOnly: true } },
    {
      type: 'collapsible',
      label: 'Было / стало (текст)',
      admin: { initCollapsed: true },
      fields: [
        { name: 'titleBefore', label: 'Заголовок ИИ', type: 'text', admin: { readOnly: true } },
        { name: 'titleAfter', label: 'Заголовок после правки', type: 'text', admin: { readOnly: true } },
        { name: 'excerptBefore', label: 'Анонс ИИ', type: 'textarea', admin: { readOnly: true } },
        { name: 'excerptAfter', label: 'Анонс после правки', type: 'textarea', admin: { readOnly: true } },
        { name: 'textBefore', label: 'Текст ИИ', type: 'textarea', admin: { readOnly: true } },
        { name: 'textAfter', label: 'Текст после правки', type: 'textarea', admin: { readOnly: true } },
      ],
    },
    { name: 'blocksBefore', type: 'json', admin: { hidden: true } },
    { name: 'diff', type: 'json', admin: { hidden: true } },
  ],
}

export const AiRules: CollectionConfig = {
  slug: 'ai-rules',
  labels: { singular: 'Правило для ИИ', plural: 'Правила для ИИ' },
  admin: {
    group: 'Обучение ИИ',
    useAsTitle: 'rule',
    defaultColumns: ['rule', 'category', 'evidence', 'active', 'updatedAt'],
    hidden: hiddenUnless('developer', 'admin', 'editor'),
    description:
      'Выводы из правок редакции. Включённые правила ИИ-писатель учитывает в каждой новой статье. ' +
      'Правило включается само, когда его подтвердили правки в 2+ статьях; выключите, если оно неверное, или допишите своё.',
  },
  defaultSort: '-evidence',
  access: { read: isStaff, create: isStaff, update: isStaff, delete: isEditor },
  fields: [
    { name: 'rule', label: 'Правило', type: 'textarea', required: true },
    {
      type: 'row',
      fields: [
        { name: 'category', label: 'Тип', type: 'text', admin: { description: 'стиль, терминология, заголовок, структура, факты, грамматика, объём' } },
        { name: 'evidence', label: 'Подтверждений', type: 'number', defaultValue: 1, admin: { description: 'В скольких статьях редакция правила так же' } },
        { name: 'active', label: 'Применять', type: 'checkbox', defaultValue: false },
        { name: 'locked', label: 'Закреплено редактором', type: 'checkbox', defaultValue: false, admin: { description: 'ИИ не будет менять и выключать это правило' } },
      ],
    },
    { name: 'examples', label: 'Примеры (было → стало)', type: 'json', admin: { readOnly: true } },
    { name: 'editIds', type: 'json', admin: { hidden: true } },
  ],
}
