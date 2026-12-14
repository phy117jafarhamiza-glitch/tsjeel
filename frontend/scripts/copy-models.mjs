// ينسخ نماذج الوجه من حزمة @vladmandic/human إلى public/models لتُخدم من نفس السيرفر
// (بدون CDN خارجي: خصوصية + عمل بدون إنترنت بعد أول تحميل).
import { cpSync, existsSync, mkdirSync, readdirSync } from 'node:fs'
import { join } from 'node:path'

const src = join('node_modules', '@vladmandic', 'human', 'models')
const dst = join('public', 'models')
const wanted = ['blazeface', 'facemesh', 'iris', 'faceres', 'antispoof', 'liveness']

if (!existsSync(src)) {
  console.error('models folder not found:', src)
  process.exit(1)
}
mkdirSync(dst, { recursive: true })
let n = 0
for (const f of readdirSync(src)) {
  if (wanted.some((w) => f === `${w}.json` || f === `${w}.bin`)) {
    cpSync(join(src, f), join(dst, f))
    n++
  }
}
console.log(`copied ${n} model files to ${dst}`)
