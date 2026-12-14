// تخزين محلي (IndexedDB) لعمليات المسح أثناء انقطاع الإنترنت، وقائمة الطلبة للتحقق الفوري.
const DB_NAME = 'attendance-offline'
const VERSION = 1

function openDb(idb = globalThis.indexedDB) {
  return new Promise((resolve, reject) => {
    const req = idb.open(DB_NAME, VERSION)
    req.onupgradeneeded = () => {
      const db = req.result
      if (!db.objectStoreNames.contains('queue')) {
        const q = db.createObjectStore('queue', { keyPath: 'client_uuid' })
        q.createIndex('session', 'session_id')
      }
      if (!db.objectStoreNames.contains('rosters')) db.createObjectStore('rosters', { keyPath: 'session_id' })
    }
    req.onsuccess = () => resolve(req.result)
    req.onerror = () => reject(req.error)
  })
}

function tx(db, store, mode, fn) {
  return new Promise((resolve, reject) => {
    const t = db.transaction(store, mode)
    const s = t.objectStore(store)
    let result
    Promise.resolve(fn(s)).then((r) => { result = r })
    t.oncomplete = () => resolve(result)
    t.onerror = () => reject(t.error)
  })
}

const reqP = (r) => new Promise((res, rej) => { r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error) })

export function uuid() {
  if (globalThis.crypto?.randomUUID) return crypto.randomUUID()
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16)
  })
}

export async function enqueue(item, idb) {
  const db = await openDb(idb)
  const rec = { client_uuid: item.client_uuid || uuid(), scanned_at: new Date().toISOString(), kind: 'scan', ...item }
  await tx(db, 'queue', 'readwrite', (s) => s.put(rec))
  return rec
}

export async function pending(sessionId, idb) {
  const db = await openDb(idb)
  return tx(db, 'queue', 'readonly', (s) => reqP(s.index('session').getAll(sessionId)))
}

export async function removeItems(uuids, idb) {
  const db = await openDb(idb)
  await tx(db, 'queue', 'readwrite', (s) => { uuids.forEach((u) => s.delete(u)) })
}

export async function saveRoster(sessionId, roster, idb) {
  const db = await openDb(idb)
  await tx(db, 'rosters', 'readwrite', (s) => s.put({ session_id: sessionId, roster, saved_at: Date.now() }))
}

export async function loadRoster(sessionId, idb) {
  const db = await openDb(idb)
  const r = await tx(db, 'rosters', 'readonly', (s) => reqP(s.get(sessionId)))
  return r?.roster || null
}

/**
 * يزامن العناصر المخزنة. sendScans/sendFaces دوال ترسل دفعة وتعيد النتائج.
 * العنصر يُحذف محلياً فقط بعد أن يرد السيرفر عليه (أي نتيجة نهائية).
 */
export async function syncSession(sessionId, { sendScans, sendFaces }, idb) {
  const items = await pending(sessionId, idb)
  if (!items.length) return { synced: 0, results: [] }
  const scans = items.filter((i) => i.kind === 'scan')
  const faces = items.filter((i) => i.kind === 'face')
  const results = []
  if (scans.length && sendScans) {
    const r = await sendScans(scans.map(({ code, client_uuid, scanned_at, device_id }) => ({ code, client_uuid, scanned_at, device_id })))
    results.push(...r)
  }
  if (faces.length && sendFaces) {
    const r = await sendFaces(faces.map(({ embedding, real, client_uuid, scanned_at }) => ({ embedding, real, client_uuid, captured_at: scanned_at })))
    results.push(...r)
  }
  const done = results.map((r) => r.client_uuid).filter(Boolean)
  await removeItems(done, idb)
  return { synced: done.length, results }
}

/** تحقق محلي فوري من الباركود مقابل قائمة الطلبة المخزنة (عند انقطاع الإنترنت) */
export function localLookup(roster, code) {
  if (!roster) return null
  const c = String(code).trim()
  return roster.find((s) => s.barcode === c || s.student_no === c) || null
}
