// معالجة الوجه داخل المتصفح بمكتبة @vladmandic/human:
// - كشف الوجه (BlazeFace) + شبكة الوجه (FaceMesh) + القزحية (للرمش)
// - استخراج البصمة (FaceRes → متجه 1024)
// - نماذج كشف الانتحال: antispoof (صورة/شاشة) و liveness
// الصور لا تغادر الجهاز؛ يُرسل المتجه الرقمي فقط.
let humanPromise = null

const CONFIG = {
  modelBasePath: '/models/',
  backend: 'webgl',
  cacheSensitivity: 0,
  debug: false,
  filter: { enabled: true, equalization: false },
  face: {
    enabled: true,
    detector: { enabled: true, rotation: false, maxDetected: 1, minConfidence: 0.5, return: false },
    mesh: { enabled: true },
    iris: { enabled: true },
    attention: { enabled: false },
    description: { enabled: true },
    emotion: { enabled: false },
    antispoof: { enabled: true },
    liveness: { enabled: true },
  },
  body: { enabled: false },
  hand: { enabled: false },
  object: { enabled: false },
  gesture: { enabled: true },
  segmentation: { enabled: false },
}

export async function getHuman(maxFaces = 1) {
  if (!humanPromise) {
    humanPromise = (async () => {
      const { default: Human } = await import('@vladmandic/human')
      const h = new Human(CONFIG)
      await h.load()
      await h.warmup()
      return h
    })().catch((e) => { humanPromise = null; throw e })
  }
  const h = await humanPromise
  h.config.face.detector.maxDetected = maxFaces
  return h
}

export async function detect(human, video) {
  const res = await human.detect(video)
  return res
}

// نقاط شبكة الوجه (FaceMesh، 468 نقطة): طرف الأنف، حافتا الوجه، وجفون العينين
const NOSE = 1
const EDGE_A = 234
const EDGE_B = 454
const EYES = [[159, 145, 33, 133], [386, 374, 362, 263]] // [أعلى، أسفل، زاوية، زاوية]

const pt = (mesh, i) => (mesh && mesh[i] ? mesh[i] : null)
const dist = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1])

/**
 * التفات الرأس من موضع الأنف بين حافتي الوجه (يعمل على كل الأجهزة).
 * 0 = مواجه، ويكبر كلما التفت؛ القيمة بوحدة تقارب الدرجات.
 */
export function meshYaw(face) {
  const mesh = face?.mesh
  const n = pt(mesh, NOSE)
  const a = pt(mesh, EDGE_A)
  const b = pt(mesh, EDGE_B)
  if (!n || !a || !b) return null
  const w = b[0] - a[0]
  if (Math.abs(w) < 1) return null
  const ratio = (n[0] - a[0]) / w // 0.5 تقريباً عند النظر للأمام
  return (ratio - 0.5) * 180
}

/** زاوية التفات الرأس (yaw) بالدرجات تقريباً. الإشارة تحدد الاتجاه فقط */
export function yawDeg(face) {
  const m = meshYaw(face)
  if (m !== null) return m
  const yaw = face?.rotation?.angle?.yaw
  return typeof yaw === 'number' ? (yaw * 180) / Math.PI : 0
}

/** نسبة انفتاح العينين (ارتفاع/عرض) من شبكة الوجه، أو null */
export function eyeOpenness(face) {
  const mesh = face?.mesh
  const vals = []
  for (const [t, b, c1, c2] of EYES) {
    const T = pt(mesh, t); const B = pt(mesh, b); const C1 = pt(mesh, c1); const C2 = pt(mesh, c2)
    if (T && B && C1 && C2 && dist(C1, C2) > 0) vals.push(dist(T, B) / dist(C1, C2))
  }
  return vals.length ? vals.reduce((x, y) => x + y, 0) / vals.length : null
}

/** رمشة: إيماءة المكتبة، أو انخفاض انفتاح العينين بوضوح عن قيمته المعتادة لهذا الشخص */
export function isBlinking(result, ctx = {}) {
  if ((result.gesture || []).some((g) => typeof g.gesture === 'string' && g.gesture.includes('blink'))) return true
  const e = eyeOpenness(result.face?.[0])
  if (e === null) return false
  ctx.eyeOpen = Math.max(e, (ctx.eyeOpen || 0) * 0.995) // خط أساس العين المفتوحة يتكيّف ببطء
  return ctx.eyeOpen > 0.15 && e < ctx.eyeOpen * 0.6
}

/** متوسط سطوع إطار الفيديو (0–255) — لفحص الإضاءة */
export function brightness(video) {
  const c = document.createElement('canvas')
  c.width = 64
  c.height = 48
  const g = c.getContext('2d', { willReadFrequently: true })
  g.drawImage(video, 0, 0, 64, 48)
  const d = g.getImageData(0, 0, 64, 48).data
  let s = 0
  for (let i = 0; i < d.length; i += 4) s += 0.299 * d[i] + 0.587 * d[i + 1] + 0.114 * d[i + 2]
  return s / (d.length / 4)
}

/** فحص جودة اللقطة. يعيد رسالة خطأ بالعربية أو null */
export function qualityCheck(result, video) {
  const faces = result.face || []
  if (faces.length === 0) return 'لا يظهر وجه. قرّب وجهك من الكاميرا'
  if (faces.length > 1) return 'يجب أن يظهر وجه واحد فقط'
  const f = faces[0]
  const b = brightness(video)
  if (b < 50) return 'الإضاءة ضعيفة. انتقل لمكان أكثر إضاءة'
  if (b > 225) return 'الإضاءة قوية جداً'
  const [, , w] = f.box || [0, 0, 0, 0]
  if (w < video.videoWidth * 0.22) return 'قرّب وجهك أكثر'
  if ((f.boxScore ?? f.score ?? 1) < 0.7) return 'الصورة غير واضحة، ثبّت الموبايل'
  if (!f.embedding || f.embedding.length < 128) return 'جاري التحليل…'
  // النظارات الداكنة: لا يوجد نموذج مخصص لها، لكن خطوة "ارمش" في التسجيل تفشل إن كانت العينان مخفيتين،
  // ونعرض تنبيهاً صريحاً في التعليمات.
  return null
}

/** صورة مصغرة JPEG صغيرة (للعرض فقط، اختيارية حسب إعداد الكلية) */
export function thumbnail(video, box) {
  const c = document.createElement('canvas')
  c.width = 96
  c.height = 96
  const g = c.getContext('2d')
  const [x, y, w, h] = box
  const pad = 0.25
  g.drawImage(video, x - w * pad, y - h * pad, w * (1 + 2 * pad), h * (1 + 2 * pad), 0, 0, 96, 96)
  return c.toDataURL('image/jpeg', 0.7)
}

export const STEP_LABEL = {
  front: 'انظر مباشرة للكاميرا',
  turn_left: 'أدر رأسك قليلاً لليسار',
  turn_right: 'أدر رأسك قليلاً لليمين',
  blink: 'ارمش بعينيك',
}

/**
 * هل نفّذ المستخدم الحركة المطلوبة في هذا الإطار؟
 * اتجاه إشارة yaw يختلف بين الكاميرات الأمامية/الخلفية والأجهزة، لذلك نقبل الالتفات بأي اتجاه
 * لأول حركة التفات، ونشترط أن تكون الحركة الثانية بالاتجاه المعاكس (ctx.turnSign).
 * هذا يكفي لإثبات أن الرأس يتحرك ثلاثي الأبعاد (صورة ثابتة أو شاشة لا تستطيع ذلك).
 */
export function stepDone(step, result, ctx = {}) {
  const f = result.face?.[0]
  if (!f) return false
  const yaw = yawDeg(f)
  ctx.lastYaw = yaw
  if (step === 'front') return Math.abs(yaw) < TURN.front
  if (step === 'turn_left' || step === 'turn_right') {
    if (Math.abs(yaw) < TURN.min) return false
    const sign = Math.sign(yaw)
    if (ctx.turnSign && ctx.turnSign === sign) return false
    ctx.turnSign = sign
    return true
  }
  if (step === 'blink') return isBlinking(result, ctx)
  return false
}

/** عتبات الالتفات (بوحدة yawDeg): التفاتة خفيفة تكفي */
export const TURN = { front: 10, min: 12 }

/** تلميح حي أثناء خطوة الالتفات: يخبر المستخدم إن كانت الحركة غير كافية أو بالاتجاه نفسه */
export function turnHint(step, ctx) {
  if (step !== 'turn_left' && step !== 'turn_right') return null
  const y = ctx.lastYaw ?? 0
  if (ctx.turnSign && Math.sign(y) === ctx.turnSign && Math.abs(y) >= TURN.min) return 'الآن أدر رأسك للجهة الأخرى'
  if (Math.abs(y) >= TURN.min * 0.4) return 'أكثر قليلاً…'
  return null
}

/** يجمع درجات الحيوية عبر الإطارات (المتوسط أكثر مقاومة للتلاعب من أعلى قيمة) */
export function livenessAccumulator() {
  const real = []
  const live = []
  return {
    add(face) {
      if (typeof face?.real === 'number') real.push(face.real)
      if (typeof face?.live === 'number') live.push(face.live)
    },
    summary(steps = []) {
      const avg = (a) => (a.length ? a.reduce((x, y) => x + y, 0) / a.length : 0)
      return { real: avg(real), live: avg(live), frames: real.length, steps: steps.map((s) => ({ step: s })) }
    },
  }
}

/** حلقة كشف بسيطة على عنصر فيديو؛ تُرجع دالة إيقاف */
export function detectLoop(human, video, onResult, intervalMs = 150) {
  let stop = false
  const tick = async () => {
    if (stop) return
    try {
      if (video.readyState >= 2) await onResult(await human.detect(video))
    } catch { /* إطار غير صالح */ }
    if (!stop) setTimeout(tick, intervalMs)
  }
  tick()
  return () => { stop = true }
}
