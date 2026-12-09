import { useSyncExternalStore } from "react";
import { apiRequest } from "../../api";
import { updateDocument } from "../../lib/library";

// Study notes, per document and mode ("detailed" | "concise").
//
// The server writes notes in the background; this module starts that job,
// polls its progress, and keeps the finished notes (and the student's own
// edits to them) in this browser, so they stay readable after the document
// expires on the server.

export const MODES = [
  {
    id: "detailed",
    label: "Detailed study notes",
    short: "Detailed",
    blurb: "Full explanations, examples, steps, tables and formulas: learn the material without the PDF.",
  },
  {
    id: "concise",
    label: "Concise revision notes",
    short: "Concise",
    blurb: "The essentials of every topic in tight bullet points, for revising before an exam.",
  },
];

const PREFIX = "studygen:notes:";
const EVENT = "studygen:notes-change";
const POLL_MS = 2500;

const key = (id, mode) => `${id}:${mode}`;
const jobs = new Map(); // key -> { snapshot, promise }
let version = 0;

function notify() {
  version += 1;
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(callback) {
  window.addEventListener(EVENT, callback);
  const onStorage = (e) => e.key?.startsWith(PREFIX) && callback();
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(EVENT, callback);
    window.removeEventListener("storage", onStorage);
  };
}

/** Re-renders whenever notes or a notes job change. */
export function useNotesVersion() {
  return useSyncExternalStore(subscribe, () => version);
}

// ---------------------------------------------------------------------------
// Saved notes: { notes, edits: { [sectionKey]: markdown }, savedAt }
// ---------------------------------------------------------------------------
const memory = new Map(); // fallback when localStorage is full

export function loadNotes(id, mode) {
  if (memory.has(key(id, mode))) return memory.get(key(id, mode));
  try {
    const parsed = JSON.parse(localStorage.getItem(PREFIX + key(id, mode)) || "null");
    return parsed?.notes?.sections ? parsed : null;
  } catch {
    return null;
  }
}

/** Saves; returns false when the browser had no room (the notes stay for this session). */
function saveNotes(id, mode, entry) {
  memory.delete(key(id, mode));
  let stored = true;
  try {
    if (entry) localStorage.setItem(PREFIX + key(id, mode), JSON.stringify(entry));
    else localStorage.removeItem(PREFIX + key(id, mode));
  } catch {
    memory.set(key(id, mode), entry);
    stored = false;
  }
  notify();
  return stored;
}

function keepNotes(id, mode, notes, edits = {}) {
  const stored = saveNotes(id, mode, { notes, edits, savedAt: Date.now() });
  updateDocument(id, { notesAt: Date.now() });
  return stored;
}

export function saveEdit(id, mode, sectionKey, markdown) {
  const entry = loadNotes(id, mode);
  if (!entry) return false;
  const edits = { ...entry.edits };
  if (markdown === null) delete edits[sectionKey];
  else edits[sectionKey] = markdown;
  return saveNotes(id, mode, { ...entry, edits });
}

export function forgetNotes(id) {
  for (const m of MODES) {
    memory.delete(key(id, m.id));
    try {
      localStorage.removeItem(PREFIX + key(id, m.id));
    } catch {
      /* ignore */
    }
  }
}

// ---------------------------------------------------------------------------
// Jobs
// ---------------------------------------------------------------------------
export function jobFor(id, mode) {
  return jobs.get(key(id, mode))?.snapshot || null;
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

function track(id, mode, first) {
  const k = key(id, mode);
  const job = { snapshot: { ...first, startedAt: Date.now() - (first.progress?.elapsed || 0) * 1000 } };
  jobs.set(k, job);
  notify();
  job.promise = (async () => {
    let snap = first;
    try {
      while (snap.status === "running") {
        await sleep(POLL_MS);
        snap = await apiRequest(`/documents/${id}/notes?mode=${mode}`);
        job.snapshot = { ...snap, startedAt: job.snapshot.startedAt };
        notify();
      }
      if (snap.status === "done") {
        // New notes replace the old ones, and edits made to the old ones.
        keepNotes(id, mode, snap.notes);
        return snap.notes;
      }
      throw new Error(snap.error || "The notes could not be written.");
    } catch (err) {
      if (err.status === 404) updateDocument(id, { expired: true });
      job.snapshot = { status: "failed", error: err.message, startedAt: job.snapshot.startedAt };
      throw err;
    } finally {
      if (jobs.get(k) === job && job.snapshot.status !== "failed") jobs.delete(k);
      notify();
    }
  })();
  job.promise.catch(() => {});
  return job.promise;
}

/** Starts writing notes (or picks up notes the server already has). Resolves with the notes. */
export async function generateNotes(id, mode, { refresh = false } = {}) {
  const running = jobs.get(key(id, mode));
  if (running?.snapshot.status === "running") return running.promise;
  const snap = await apiRequest(`/documents/${id}/notes`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ mode, refresh }),
  }).catch((err) => {
    if (err.status === 404) updateDocument(id, { expired: true });
    throw err;
  });
  return track(id, mode, snap);
}

/** A job running on the server (started in another tab, or before a reload): follow it. */
export async function resumeNotes(id, mode) {
  if (jobs.has(key(id, mode))) return;
  try {
    const snap = await apiRequest(`/documents/${id}/notes?mode=${mode}`);
    if (snap.status === "running") track(id, mode, snap);
    else if (snap.status === "done" && !loadNotes(id, mode)) keepNotes(id, mode, snap.notes);
  } catch {
    /* offline or expired: the saved notes (if any) still show */
  }
}

export function clearFailedJob(id, mode) {
  jobs.delete(key(id, mode));
  notify();
}

const regenerating = new Map(); // key -> Set of section indexes

export function regeneratingSections(id, mode) {
  return regenerating.get(key(id, mode)) || new Set();
}

/** Writes one section again; the other sections and their edits are kept. */
export async function regenerateSection(id, mode, index) {
  const k = key(id, mode);
  const busy = new Set(regeneratingSections(id, mode)).add(index);
  regenerating.set(k, busy);
  notify();
  try {
    const result = await apiRequest(`/documents/${id}/notes/sections/${index}/regenerate`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode }),
    });
    const edits = { ...(loadNotes(id, mode)?.edits || {}) };
    delete edits[index];
    // The exam section and report are rebuilt from all sections: an edited copy would be stale.
    delete edits.exam;
    delete edits.report;
    keepNotes(id, mode, result.notes, edits);
    return result.notes;
  } catch (err) {
    if (err.status === 404 && /no longer available/i.test(err.message)) updateDocument(id, { expired: true });
    throw err;
  } finally {
    const now = new Set(regeneratingSections(id, mode));
    now.delete(index);
    regenerating.set(k, now);
    notify();
  }
}
