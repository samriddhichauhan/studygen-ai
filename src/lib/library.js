import { useSyncExternalStore } from "react";

// The student's documents, kept in this browser. The backend stores the
// vectors; this keeps what the UI needs to list and reopen documents without
// a list endpoint: names, page counts, the cached summary and the chat.
const KEY = "studygen:library";
const CHAT_PREFIX = "studygen:chat:";
const QUIZ_PREFIX = "studygen:quiz:";
const SAVED_PREFIX = "studygen:saved:";
const RESULTS_KEY = "studygen:quiz-results";
const EVENT = "studygen:library-change";

let cache = null;

function read() {
  if (cache) return cache;
  try {
    const parsed = JSON.parse(localStorage.getItem(KEY) || "[]");
    cache = Array.isArray(parsed) ? parsed : [];
  } catch {
    cache = [];
  }
  return cache;
}

function write(docs) {
  cache = docs;
  try {
    localStorage.setItem(KEY, JSON.stringify(docs));
  } catch {
    // Storage full or disabled: keep the in-memory copy for this session.
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(callback) {
  const onStorage = (e) => {
    if (e.key === KEY) {
      cache = null;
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

/** All documents, most recently opened first. */
export function useLibrary() {
  return useSyncExternalStore(subscribe, read);
}

export function useDocument(id) {
  const docs = useLibrary();
  return docs.find((d) => d.id === id) || null;
}

export function getDocument(id) {
  return read().find((d) => d.id === id) || null;
}

function sorted(docs) {
  return [...docs].sort((a, b) => (b.lastOpenedAt || 0) - (a.lastOpenedAt || 0));
}

/** Builds a library entry from the /upload-pdf response. The same PDF uploaded
 * again comes back with the same id: its summary and history here are kept. */
export function addFromUpload(data) {
  const now = Date.now();
  const existing = read().find((d) => d.id === data.document_id);
  const doc = {
    ...(existing || {}),
    id: data.document_id,
    filename: data.filename || "Untitled.pdf",
    title: data.metadata?.title || "",
    author: data.metadata?.author || "",
    pageCount: data.page_count || 0,
    pagesWithText: data.pages_with_text ?? data.page_count ?? 0,
    pagesWithoutText: data.pages_without_text || [],
    chunkCount: data.chunk_count || 0,
    preview: data.extracted_text || "",
    previewTruncated: Boolean(data.text_truncated),
    warnings: data.warnings || [],
    summary: data.summary || existing?.summary || "",
    summaryError: data.summary_error || "",
    summaryAt: data.summary ? now : existing?.summaryAt || null,
    uploadedAt: existing?.uploadedAt || now,
    lastOpenedAt: now,
    expired: false,
  };
  write(sorted([doc, ...read().filter((d) => d.id !== doc.id)]));
  return doc;
}

export function updateDocument(id, patch) {
  const docs = read();
  if (!docs.some((d) => d.id === id)) return;
  write(sorted(docs.map((d) => (d.id === id ? { ...d, ...patch } : d))));
}

export function removeDocument(id) {
  write(read().filter((d) => d.id !== id));
  try {
    localStorage.removeItem(CHAT_PREFIX + id);
    localStorage.removeItem(QUIZ_PREFIX + id);
    localStorage.removeItem(SAVED_PREFIX + id);
    localStorage.removeItem("studygen:practice:" + id);
    localStorage.removeItem("studygen:explain:" + id);
    for (const mode of ["detailed", "concise"]) localStorage.removeItem(`studygen:notes:${id}:${mode}`);
    localStorage.setItem(RESULTS_KEY, JSON.stringify(loadQuizResults().filter((r) => r.docId !== id)));
    window.dispatchEvent(new Event("studygen:saved-change"));
  } catch {
    /* ignore */
  }
}

/** A document known to the server but not to this browser (e.g. a shared link). */
export function addFromServer(id, info) {
  if (getDocument(id)) return;
  const now = Date.now();
  write(
    sorted([
      {
        id,
        filename: info.filename || "Untitled.pdf",
        title: info.pdf_title || "",
        author: info.pdf_author || "",
        pageCount: info.page_count || 0,
        pagesWithText: info.pages_with_text ?? 0,
        pagesWithoutText: info.pages_without_text
          ? String(info.pages_without_text).split(",").filter(Boolean).map(Number)
          : [],
        chunkCount: info.chunk_count || 0,
        preview: "",
        previewTruncated: false,
        warnings: [],
        summary: "",
        summaryError: "",
        summaryAt: null,
        uploadedAt: info.created_at ? info.created_at * 1000 : now,
        lastOpenedAt: now,
        expired: false,
      },
      ...read(),
    ])
  );
}

// ---------------------------------------------------------------------------
// Chat history, per document
// ---------------------------------------------------------------------------
export function loadChat(id) {
  try {
    const parsed = JSON.parse(localStorage.getItem(CHAT_PREFIX + id) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

export function saveChat(id, messages) {
  try {
    // Loading placeholders are never stored.
    const kept = messages.filter((m) => !m.pending).slice(-100);
    localStorage.setItem(CHAT_PREFIX + id, JSON.stringify(kept));
    window.dispatchEvent(new Event(EVENT));
  } catch {
    /* ignore */
  }
}

// ---------------------------------------------------------------------------
// Quiz session (questions + the student's progress), per document
// ---------------------------------------------------------------------------
export function loadQuizSession(id) {
  try {
    const parsed = JSON.parse(localStorage.getItem(QUIZ_PREFIX + id) || "null");
    return parsed?.quiz?.questions?.length ? parsed : null;
  } catch {
    return null;
  }
}

export function saveQuizSession(id, session) {
  try {
    if (session) localStorage.setItem(QUIZ_PREFIX + id, JSON.stringify(session));
    else localStorage.removeItem(QUIZ_PREFIX + id);
  } catch {
    /* ignore */
  }
}

// ---------------------------------------------------------------------------
// Finished quizzes (for the dashboard), all documents
// ---------------------------------------------------------------------------
export function loadQuizResults() {
  try {
    const parsed = JSON.parse(localStorage.getItem(RESULTS_KEY) || "[]");
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

/** result = { docId, score, total, difficulty } */
export function recordQuizResult(result) {
  try {
    const all = [...loadQuizResults(), { ...result, at: Date.now() }].slice(-200);
    localStorage.setItem(RESULTS_KEY, JSON.stringify(all));
    window.dispatchEvent(new Event(EVENT));
  } catch {
    /* ignore */
  }
}

/** Timestamps of questions asked across all documents (for the activity strip). */
export function questionTimestamps(docs) {
  const times = [];
  for (const d of docs) {
    for (const m of loadChat(d.id)) {
      if (m.role === "user" && m.at) times.push(m.at);
    }
  }
  return times;
}

// ---------------------------------------------------------------------------
// One-time migration from the single-document keys the old UI used.
// ---------------------------------------------------------------------------
export function migrateLegacyStorage() {
  try {
    const id = localStorage.getItem("document_id");
    if (id && !getDocument(id)) {
      let info = {};
      try {
        info = JSON.parse(localStorage.getItem("document_info") || "{}") || {};
      } catch {
        info = {};
      }
      addFromUpload({
        document_id: id,
        filename: localStorage.getItem("filename"),
        page_count: info.page_count,
        chunk_count: info.chunk_count,
        extracted_text: localStorage.getItem("extracted_text"),
        text_truncated: info.text_truncated,
        warnings: info.warnings,
        summary: localStorage.getItem("summary"),
        summary_error: localStorage.getItem("summary_error"),
      });
    }
    for (const k of ["document_id", "filename", "extracted_text", "summary", "summary_error", "document_info"]) {
      localStorage.removeItem(k);
    }
  } catch {
    /* storage unavailable */
  }
}
