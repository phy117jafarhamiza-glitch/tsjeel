// معرّف جهاز عشوائي ثابت (لخيار ربط الجهاز). لا يحتوي أي معلومات شخصية.
import { uuid } from './offline'

export function deviceId() {
  try {
    let id = localStorage.getItem('att_device_id')
    if (!id) {
      id = uuid()
      localStorage.setItem('att_device_id', id)
    }
    return id
  } catch {
    return null
  }
}

// تغذية راجعة: صوت + اهتزاز
let ctx
export function feedback(kind = 'ok') {
  try {
    ctx = ctx || new (window.AudioContext || window.webkitAudioContext)()
    const o = ctx.createOscillator()
    const g = ctx.createGain()
    o.connect(g)
    g.connect(ctx.destination)
    o.frequency.value = kind === 'ok' ? 880 : kind === 'warn' ? 520 : 220
    g.gain.value = 0.15
    o.start()
    o.stop(ctx.currentTime + (kind === 'ok' ? 0.12 : 0.3))
  } catch { /* لا صوت */ }
  if (navigator.vibrate) navigator.vibrate(kind === 'ok' ? 60 : [80, 60, 80])
}
