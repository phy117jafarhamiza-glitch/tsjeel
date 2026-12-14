// قارئ باركود/QR متتابع: BarcodeDetector الأصلي عند توفره (أسرع)، وإلا zxing-js.
const FORMATS = ['qr_code', 'code_128', 'code_39', 'ean_13', 'ean_8', 'itf', 'codabar', 'upc_a', 'data_matrix']

export async function openCamera(video, facingMode = 'environment') {
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: false,
    video: { facingMode, width: { ideal: 1280 }, height: { ideal: 720 } },
  })
  video.srcObject = stream
  video.setAttribute('playsinline', 'true')
  video.muted = true
  await video.play()
  return stream
}

export function stopCamera(stream) {
  stream?.getTracks().forEach((t) => t.stop())
}

/**
 * يبدأ المسح المتتابع. onCode(text) تُستدعى لكل رمز جديد.
 * نفس الرمز لا يُعاد خلال cooldownMs لتجنب التكرار أثناء بقاء البطاقة أمام الكاميرا.
 */
export async function startContinuousScan(video, onCode, { cooldownMs = 2500 } = {}) {
  let stopped = false
  const recent = new Map()
  const emit = (text) => {
    const now = Date.now()
    if (recent.has(text) && now - recent.get(text) < cooldownMs) return
    recent.set(text, now)
    onCode(text)
  }

  if ('BarcodeDetector' in window) {
    let supported = FORMATS
    try { supported = (await window.BarcodeDetector.getSupportedFormats()).filter((f) => FORMATS.includes(f)) } catch { /* */ }
    if (supported.length) {
      const detector = new window.BarcodeDetector({ formats: supported })
      const loop = async () => {
        if (stopped) return
        try {
          if (video.readyState >= 2) {
            const codes = await detector.detect(video)
            codes.forEach((c) => c.rawValue && emit(c.rawValue))
          }
        } catch { /* إطار غير جاهز */ }
        setTimeout(loop, 120)
      }
      loop()
      return { engine: 'BarcodeDetector', stop: () => { stopped = true } }
    }
  }
  // Fallback: zxing (يُحمَّل عند الحاجة فقط)
  const { BrowserMultiFormatReader } = await import('@zxing/browser')
  const reader = new BrowserMultiFormatReader(undefined, { delayBetweenScanAttempts: 120 })
  const controls = await reader.decodeFromVideoElement(video, (result) => {
    if (result && !stopped) emit(result.getText())
  })
  return { engine: 'zxing', stop: () => { stopped = true; controls.stop() } }
}

/**
 * قارئ USB (يتصرف كلوحة مفاتيح): يجمع الأحرف السريعة المتتالية وينتهي بـ Enter.
 * يعيد دالة لإزالة المستمع.
 */
export function listenUsbScanner(onCode, { maxGapMs = 60 } = {}) {
  let buf = ''
  let last = 0
  const handler = (e) => {
    const tag = (e.target?.tagName || '').toLowerCase()
    if (tag === 'input' || tag === 'textarea') return // لا نتدخل في الكتابة اليدوية
    const now = Date.now()
    if (now - last > maxGapMs * 5) buf = ''
    last = now
    if (e.key === 'Enter') {
      if (buf.length >= 3) onCode(buf)
      buf = ''
    } else if (e.key.length === 1) {
      buf += e.key
    }
  }
  window.addEventListener('keydown', handler)
  return () => window.removeEventListener('keydown', handler)
}
