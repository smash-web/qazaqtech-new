import type { GlobalConfig } from 'payload'
import { hiddenUnless, isStaff } from '../access'

/**
 * Стиль редакции для ИИ-писателя — выводится из правок редакторов (раздел «Правки редакции»):
 *  • портрет стиля: как редакция строит статью, в каком порядке подаёт факты, ритм предложений и абзацев;
 *  • словарь замен: слова и обороты ИИ → как их правят редакторы (с числом случаев);
 *  • образец: свежий текст, сильно отредактированный человеком, — пример стиля для писателя.
 */
export const AiStyle: GlobalConfig = {
  slug: 'ai-style',
  label: 'Стиль редакции',
  admin: {
    group: 'Обучение ИИ',
    hidden: hiddenUnless('developer', 'admin', 'editor'),
    description:
      'Как пишет наша редакция — ИИ выводит это из ваших правок и учитывает в каждой новой статье. ' +
      'Портрет можно поправить вручную; чтобы ИИ его больше не переписывал — снимите «Обновлять автоматически».',
  },
  access: { read: isStaff, update: isStaff },
  fields: [
    {
      type: 'row',
      fields: [
        { name: 'autoUpdate', label: 'Обновлять портрет автоматически', type: 'checkbox', defaultValue: true },
        { name: 'useInWriter', label: 'Учитывать в статьях ИИ', type: 'checkbox', defaultValue: true },
        { name: 'profileUpdatedAt', label: 'Портрет обновлён', type: 'date', admin: { readOnly: true } },
        { name: 'editsSinceProfile', label: 'Новых правок с обновления', type: 'number', defaultValue: 0, admin: { readOnly: true } },
      ],
    },
    {
      name: 'profile', label: 'Портрет стиля редакции', type: 'textarea',
      admin: { rows: 18, description: 'Структура статьи, порядок подачи, ритм, лексика, чего избегать. Обновляется после каждых 3 новых правок.' },
    },
    {
      name: 'lexiconText', label: 'Словарь замен (ИИ → редакция)', type: 'textarea',
      admin: { rows: 12, readOnly: true, description: 'Собирается из правок сам: слева как писал ИИ, справа как исправили, в скобках — сколько раз.' },
    },
    {
      name: 'exemplar', label: 'Образец текста редакции', type: 'textarea',
      admin: { rows: 10, readOnly: true, description: 'Свежая статья, сильнее всего переписанная человеком. Писатель берёт из неё стиль, не факты.' },
    },
    { name: 'lexicon', type: 'json', admin: { hidden: true } },
  ],
}
