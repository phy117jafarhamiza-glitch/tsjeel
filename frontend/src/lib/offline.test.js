import 'fake-indexeddb/auto'
import { describe, expect, it, vi } from 'vitest'
import { enqueue, loadRoster, localLookup, pending, saveRoster, syncSession } from './offline'

describe('offline queue', () => {
  it('stores scans per session and syncs only acknowledged items', async () => {
    await enqueue({ session_id: 1, code: 'A1', client_uuid: 'u1' })
    await enqueue({ session_id: 1, code: 'A2', client_uuid: 'u2' })
    await enqueue({ session_id: 2, code: 'B1', client_uuid: 'u3' })
    expect((await pending(1)).map((x) => x.code).sort()).toEqual(['A1', 'A2'])

    // السيرفر يرد على عنصر واحد فقط (مثلاً انقطع الاتصال في منتصف الطلب)
    const sendScans = vi.fn(async (items) => [{ client_uuid: items[0].client_uuid, result: 'recorded' }])
    const r = await syncSession(1, { sendScans })
    expect(sendScans).toHaveBeenCalledOnce()
    expect(sendScans.mock.calls[0][0][0]).toHaveProperty('scanned_at')
    expect(r.synced).toBe(1)
    expect((await pending(1)).length).toBe(1)
    expect((await pending(2)).length).toBe(1)
  })

  it('sends queued face embeddings to the kiosk endpoint', async () => {
    await enqueue({ session_id: 9, kind: 'face', embedding: [0.1, 0.2], real: 0.9, client_uuid: 'f1' })
    const sendFaces = vi.fn(async (faces) => faces.map((f) => ({ client_uuid: f.client_uuid, result: 'recorded' })))
    const r = await syncSession(9, { sendScans: vi.fn(), sendFaces })
    expect(sendFaces.mock.calls[0][0][0]).toMatchObject({ embedding: [0.1, 0.2], real: 0.9, client_uuid: 'f1' })
    expect(r.synced).toBe(1)
    expect(await pending(9)).toEqual([])
  })

  it('caches roster and looks up by barcode or student number', async () => {
    const roster = { students: [{ id: 1, barcode: '111', student_no: 'S1' }] }
    await saveRoster(5, roster)
    const back = await loadRoster(5)
    expect(back).toEqual(roster)
    expect(localLookup(back.students, '111').id).toBe(1)
    expect(localLookup(back.students, ' S1 ').id).toBe(1)
    expect(localLookup(back.students, 'zzz')).toBeNull()
  })
})
