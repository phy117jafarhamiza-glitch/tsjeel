import { describe, expect, it } from 'vitest'
import { livenessAccumulator, stepDone } from './face'

const frame = (yawDeg, gestures = []) => ({
  face: [{ rotation: { angle: { yaw: (yawDeg * Math.PI) / 180 } }, embedding: [1] }],
  gesture: gestures.map((g) => ({ gesture: g })),
})

describe('liveness steps', () => {
  it('requires two head turns in opposite directions', () => {
    const ctx = {}
    expect(stepDone('turn_left', frame(5), ctx)).toBe(false)
    expect(stepDone('turn_left', frame(20), ctx)).toBe(true)
    expect(stepDone('turn_right', frame(25), ctx)).toBe(false) // نفس الاتجاه مرفوض
    expect(stepDone('turn_right', frame(-22), ctx)).toBe(true)
  })

  it('detects front pose and blink', () => {
    expect(stepDone('front', frame(3))).toBe(true)
    expect(stepDone('front', frame(30))).toBe(false)
    expect(stepDone('blink', frame(0, ['blink left eye']))).toBe(true)
    expect(stepDone('blink', frame(0, ['facing center']))).toBe(false)
    expect(stepDone('front', { face: [] })).toBe(false)
  })

  // وجه افتراضي بشبكة نقاط: الأنف بين حافتي الوجه (x=100..300)، وعينان بانفتاح معيّن.
  // rotation.yaw = 0 دائماً لمحاكاة الأجهزة التي لا تعطي زاوية الالتفات (سبب العلّة الأصلية).
  const meshFrame = (noseX, open = 0.3) => {
    const mesh = []
    mesh[1] = [noseX, 200, 0]
    mesh[234] = [100, 200, 0]
    mesh[454] = [300, 200, 0]
    for (const [t, b, c1, c2] of [[159, 145, 33, 133], [386, 374, 362, 263]]) {
      mesh[c1] = [0, 150, 0]; mesh[c2] = [40, 150, 0]
      mesh[t] = [20, 150 - open * 20, 0]; mesh[b] = [20, 150 + open * 20, 0]
    }
    return { face: [{ mesh, rotation: { angle: { yaw: 0 } }, embedding: [1] }], gesture: [] }
  }

  it('detects head turns from face landmarks when the library gives no yaw', () => {
    const ctx = {}
    expect(stepDone('front', meshFrame(200), ctx)).toBe(true)
    expect(stepDone('turn_left', meshFrame(205), ctx)).toBe(false) // حركة صغيرة جداً
    expect(stepDone('turn_left', meshFrame(170), ctx)).toBe(true)  // التفاتة خفيفة (~27)
    expect(stepDone('turn_right', meshFrame(160), ctx)).toBe(false) // الاتجاه نفسه مرفوض
    expect(stepDone('turn_right', meshFrame(232), ctx)).toBe(true)
    expect(stepDone('front', meshFrame(240))).toBe(false)
  })

  it('detects a blink from eye openness against the person baseline', () => {
    const ctx = {}
    expect(stepDone('blink', meshFrame(200, 0.3), ctx)).toBe(false) // عينان مفتوحتان
    expect(stepDone('blink', meshFrame(200, 0.28), ctx)).toBe(false)
    expect(stepDone('blink', meshFrame(200, 0.08), ctx)).toBe(true) // إغماض
  })

  it('averages anti-spoof scores across frames', () => {
    const acc = livenessAccumulator()
    acc.add({ real: 0.9, live: 0.8 })
    acc.add({ real: 0.1, live: 0.6 })
    const s = acc.summary(['front', 'blink'])
    expect(s.real).toBeCloseTo(0.5)
    expect(s.live).toBeCloseTo(0.7)
    expect(s.steps).toEqual([{ step: 'front' }, { step: 'blink' }])
  })
})
