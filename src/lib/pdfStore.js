// Keeps each uploaded PDF in this browser (IndexedDB) so the study workspace
// can show the original pages. The backend never sends the file back, and
// nothing here leaves the student's machine.
const DB_NAME = "studygen";
const STORE = "pdfs";

let dbPromise = null;

function openDb() {
  if (!("indexedDB" in window)) return Promise.reject(new Error("IndexedDB unavailable"));
  if (!dbPromise) {
    dbPromise = new Promise((resolve, reject) => {
      const req = indexedDB.open(DB_NAME, 1);
      req.onupgradeneeded = () => req.result.createObjectStore(STORE);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
    dbPromise.catch(() => {
      dbPromise = null;
    });
  }
  return dbPromise;
}

function run(mode, fn) {
  return openDb().then(
    (db) =>
      new Promise((resolve, reject) => {
        const tx = db.transaction(STORE, mode);
        const req = fn(tx.objectStore(STORE));
        tx.oncomplete = () => resolve(req?.result);
        tx.onerror = () => reject(tx.error);
        tx.onabort = () => reject(tx.error);
      })
  );
}

export function savePdf(id, file) {
  return run("readwrite", (s) => s.put(file, id)).catch(() => {});
}

/** Resolves to a Blob, or null when this browser doesn't have the file. */
export function loadPdf(id) {
  return run("readonly", (s) => s.get(id))
    .then((blob) => blob || null)
    .catch(() => null);
}

export function deletePdf(id) {
  return run("readwrite", (s) => s.delete(id)).catch(() => {});
}
