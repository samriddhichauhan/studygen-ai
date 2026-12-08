import { apiRequest } from "../api";
import { updateDocument } from "./library";

// API calls for flashcards, AI Explain, practice and progress. Everything
// persistent (cards, bookmarks, reviews, results) is stored by the backend.

const post = (body, method = "POST") => ({
  method,
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
});

// Long generations keep running when the student leaves the tab; a second
// request for the same thing shares the first.
const running = new Map();
const started = new Map();

function shared(key, docId, request) {
  if (running.has(key)) return running.get(key);
  const p = request()
    .catch((err) => {
      if (err.status === 404) updateDocument(docId, { expired: true });
      throw err;
    })
    .finally(() => {
      running.delete(key);
      started.delete(key);
    });
  running.set(key, p);
  started.set(key, Date.now());
  return p;
}

export const inProgress = (kind, docId) => running.get(`${kind}:${docId}`) || null;
export const startedAt = (kind, docId) => started.get(`${kind}:${docId}`) || Date.now();

// ---- Flashcards ----
export const generateFlashcards = (docId, count) =>
  shared(`flashcards:${docId}`, docId, () => apiRequest(`/documents/${docId}/flashcards`, post({ count })));

export const fetchFlashcards = (docId) => apiRequest(`/documents/${docId}/flashcards`).then((d) => d.cards);

export const fetchSavedFlashcards = () => apiRequest("/flashcards?bookmarked=true").then((d) => d.cards);

export const setFlashcardBookmark = (cardId, bookmarked) =>
  apiRequest(`/flashcards/${cardId}`, post({ bookmarked }, "PATCH"));

export const reviewFlashcard = (cardId, result) => apiRequest(`/flashcards/${cardId}/review`, post({ result }));

// ---- AI Explain ----
export const explainPassage = (docId, { text, style, page, question, history }) =>
  apiRequest(`/documents/${docId}/explain`, post({ text, style, page: page || null, question: question || null, history }));

// ---- Practice ----
export const generatePractice = (docId, { count, difficulty, types }) =>
  shared(`practice:${docId}`, docId, () =>
    apiRequest(`/documents/${docId}/practice`, post({ count, difficulty, types }))
  );

export const gradeShortAnswer = (reference, answer) => apiRequest("/practice/grade", post({ reference, answer }));

// ---- Progress ----
/** attempts: [{ question, topic, qtype: "mcq" | "true_false" | "short", correct, page }] */
export const recordSession = (docId, mode, difficulty, attempts) =>
  apiRequest("/progress/sessions", post({ document_id: docId, mode, difficulty, attempts }));

export const fetchProgress = (docId) =>
  apiRequest(`/progress${docId ? `?document_id=${encodeURIComponent(docId)}` : ""}`);
