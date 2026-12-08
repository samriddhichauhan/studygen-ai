import { useSyncExternalStore } from "react";

// Answers the student saved and key points they bookmarked, per document,
// kept in this browser like the rest of the library.
//
// item = { id, kind: "answer" | "point" | "definition" | "formula" | "fact",
//          text, title?, question?, page?, pages?, at }
const PREFIX = "studygen:saved:";
const EVENT = "studygen:saved-change";
const EMPTY = [];

const cache = new Map();

function read(docId) {
  if (cache.has(docId)) return cache.get(docId);
  let items = EMPTY;
  try {
    const parsed = JSON.parse(localStorage.getItem(PREFIX + docId) || "[]");
    if (Array.isArray(parsed) && parsed.length) items = parsed;
  } catch {
    /* unreadable: start empty */
  }
  cache.set(docId, items);
  return items;
}

function write(docId, items) {
  cache.set(docId, items.length ? items : EMPTY);
  try {
    if (items.length) localStorage.setItem(PREFIX + docId, JSON.stringify(items));
    else localStorage.removeItem(PREFIX + docId);
  } catch {
    // Storage full or disabled: keep the in-memory copy for this session.
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(callback) {
  const onStorage = (e) => {
    if (e.key?.startsWith(PREFIX)) {
      cache.delete(e.key.slice(PREFIX.length));
      callback();
    }
  };
  window.addEventListener(EVENT, callback);
  window.addEventListener("storage", onStorage);
  return () => {
    window.removeEventListener(EVENT, callback);
    window.removeEventListener("storage", onStorage);
  };
}

/** Saved items for one document, newest first. */
export function useSaved(docId) {
  return useSyncExternalStore(subscribe, () => read(docId));
}

export function loadSaved(docId) {
  return read(docId);
}

/** A stable id from the content, so the same key point is bookmarked once. */
export function savedId(kind, text) {
  let h = 0;
  const s = `${kind}:${text}`;
  for (let i = 0; i < s.length; i++) h = (Math.imul(31, h) + s.charCodeAt(i)) | 0;
  return `${kind}-${(h >>> 0).toString(36)}`;
}

export function isSaved(docId, id) {
  return read(docId).some((x) => x.id === id);
}

export function saveItem(docId, item) {
  const items = read(docId).filter((x) => x.id !== item.id);
  write(docId, [{ ...item, at: Date.now() }, ...items].slice(0, 300));
}

export function unsaveItem(docId, id) {
  write(docId, read(docId).filter((x) => x.id !== id));
}

/** Adds the item if it isn't saved yet, removes it if it is. Returns true when saved. */
export function toggleSaved(docId, item) {
  if (isSaved(docId, item.id)) {
    unsaveItem(docId, item.id);
    return false;
  }
  saveItem(docId, item);
  return true;
}

export function clearSaved(docId) {
  write(docId, []);
}
