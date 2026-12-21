// site/ is the source; dist/ (or the folder given as an argument) is exactly what goes to the server.
// site/index.html is a template: {{key}} comes from site/i18n/<lang>.json. English lands at /, the others at /<lang>/.
const fs = require('fs'), path = require('path')
const out = process.argv[2] || 'dist'
const LANGS = {
  en: 'English', tr: 'Türkçe', es: 'Español', pt: 'Português', fr: 'Français', de: 'Deutsch',
  ru: 'Русский', ar: 'العربية', hi: 'हिन्दी', zh: '简体中文', ja: '日本語', ko: '한국어',
}
const TAGS = { pt: 'pt-BR', zh: 'zh-Hans' }
const SITE = 'https://forkdive.zers.dev'

fs.mkdirSync(out, { recursive: true })
for (const f of fs.readdirSync(out)) fs.rmSync(path.join(out, f), { recursive: true, force: true })
fs.cpSync('site', out, { recursive: true, filter: f => !/[\\/]i18n$/.test(f) })
fs.copyFileSync('public/icon.svg', path.join(out, 'icon.svg'))

const template = fs.readFileSync('site/index.html', 'utf8')
const mark = fs.readFileSync('public/mark.svg', 'utf8').trim()
const escape = s => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;')
const read = lang => JSON.parse(fs.readFileSync(`site/i18n/${lang}.json`, 'utf8'))
const url = lang => lang === 'en' ? '/' : `/${lang}/`
const langs = Object.keys(LANGS).filter(l => fs.existsSync(`site/i18n/${l}.json`))
const keys = Object.keys(read('en'))

const alternates = [...langs.map(l => [TAGS[l] || l, url(l)]), ['x-default', '/']]
  .map(([tag, href]) => `<link rel="alternate" hreflang="${tag}" href="${SITE}${href}">`).join('\n')

for (const lang of langs) {
  const text = read(lang)
  const wrong = [...keys.filter(k => !text[k]), ...Object.keys(text).filter(k => !keys.includes(k))]
  if (wrong.length) throw new Error(`${lang}.json: missing or unknown keys: ${wrong.join(', ')}`)
  const menu = langs.map(l =>
    `<li><a href="${url(l)}" lang="${TAGS[l] || l}" data-lang="${l}"${l === lang ? ' aria-current="page"' : ''}>${LANGS[l]}</a></li>`).join('')
  const page = template
    .replaceAll('<!--mark-->', () => mark)
    .replace('<!--alternates-->', () => alternates)
    .replace('<!--languages-->', () => menu)
    .replace('/*languages*/', () => JSON.stringify(langs))
    .replaceAll('{{lang}}', TAGS[lang] || lang)
    .replaceAll('{{dir}}', lang === 'ar' ? 'rtl' : 'ltr')
    .replaceAll('{{url}}', SITE + url(lang))
    .replaceAll('{{language_name}}', LANGS[lang])
    .replace(/\{\{(\w+)\}\}/g, (_, k) => { if (!(k in text)) throw new Error('unknown key ' + k); return escape(text[k]) })
  const dir = path.join(out, lang === 'en' ? '' : lang)
  fs.mkdirSync(dir, { recursive: true })
  fs.writeFileSync(path.join(dir, 'index.html'), page)
}
console.log('built', langs.join(' '))
