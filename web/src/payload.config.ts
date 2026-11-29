import path from 'path'
import { fileURLToPath } from 'url'
import { buildConfig } from 'payload'
import { postgresAdapter } from '@payloadcms/db-postgres'
import { lexicalEditor } from '@payloadcms/richtext-lexical'
import { en } from '@payloadcms/translations/languages/en'
import { ru } from '@payloadcms/translations/languages/ru'
import { vercelBlobStorage } from '@payloadcms/storage-vercel-blob'
import sharp from 'sharp'

import { Articles } from './collections/Articles'
import { Pages } from './collections/Pages'
import { Categories, Glossary, Media, Sources } from './collections/Taxonomy'
import { Users } from './collections/Users'
import { InstagramSettings } from './globals/InstagramSettings'
import { TikTokSettings } from './globals/TikTokSettings'
import { TelegramSettings } from './globals/TelegramSettings'
import { ReelsSettings } from './globals/ReelsSettings'
import { PipelineSettings } from './globals/PipelineSettings'
import { SiteSettings } from './globals/SiteSettings'
import { AiRules, ArticleEdits } from './collections/EditorialLearning'
import { AiStyle } from './globals/AiStyle'

const filename = fileURLToPath(import.meta.url)
const dirname = path.dirname(filename)
const siteURL = process.env.NEXT_PUBLIC_SITE_URL || 'http://localhost:3000'

export default buildConfig({
  serverURL: siteURL,
  admin: {
    user: Users.slug,
    meta: { titleSuffix: ' — Редакция' },
    importMap: { baseDir: path.resolve(dirname) },
    components: {
      beforeDashboard: ['/components/admin/Dashboard#Dashboard'],
      beforeNavLinks: ['/components/admin/NavQuick#NavQuick'],
      graphics: { Logo: '/components/admin/Brand#Logo', Icon: '/components/admin/Brand#Icon' },
    },
  },
  collections: [Articles, Categories, Pages, Media, Sources, Glossary, Users, ArticleEdits, AiRules],
  globals: [SiteSettings, PipelineSettings, InstagramSettings, TikTokSettings, TelegramSettings, ReelsSettings, AiStyle],
  editor: lexicalEditor(),
  secret: process.env.PAYLOAD_SECRET || '',
  db: postgresAdapter({
    // Простаивающие экземпляры функций быстро отпускают соединения: у пулера Supabase лимит 200 клиентов,
    // и при частых деплоях или обходе сайта роботами он исчерпывался (ошибка EMAXCONN).
    pool: {
      connectionString: process.env.DATABASE_URI || '',
      max: Number(process.env.DB_POOL_MAX || 5),
      idleTimeoutMillis: 10_000,
      connectionTimeoutMillis: 10_000,
    },
    // Отдельная схема: таблицы CMS не видны через публичный REST API Supabase
    schemaName: process.env.PAYLOAD_DB_SCHEMA || 'public',
    // В dev схема синхронизируется автоматически; в проде — только миграции (npm run payload migrate)
    push: process.env.NODE_ENV !== 'production',
  }),
  plugins: [
    // Медиафайлы — в Vercel Blob (файловая система Vercel только для чтения).
    // Без токена (локальная разработка, Docker) файлы сохраняются в папку media/.
    vercelBlobStorage({
      enabled: Boolean(process.env.BLOB_READ_WRITE_TOKEN),
      token: process.env.BLOB_READ_WRITE_TOKEN || '',
      // Картинки отдаются напрямую из Blob (CDN), а не через /api/media/file: иначе каждая картинка —
      // отдельный вызов функции со своим подключением к БД, и страница с 25 фото исчерпывала лимит соединений.
      collections: { media: { disablePayloadAccessControl: true } },
      clientUploads: true, // загрузка из браузера напрямую в Blob, минуя лимит 4.5 МБ функций
      addRandomSuffix: true,
    }),
  ],
  i18n: { supportedLanguages: { ru, en }, fallbackLanguage: 'ru' },
  typescript: { outputFile: path.resolve(dirname, 'payload-types.ts') },
  cors: [siteURL],
  csrf: [siteURL],
  sharp,
})
