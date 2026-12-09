import { apiRequest, apiUpload } from "../api";
import { addFromUpload, getDocument, removeDocument, updateDocument } from "./library";
import { deletePdf, savePdf } from "./pdfStore";

export const MAX_UPLOAD_MB = 20;

export function validatePdf(file) {
  if (!file) return "Please choose a PDF file.";
  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (!isPdf) return `"${file.name}" isn't a PDF. StudyGen reads PDF files only.`;
  if (file.size > MAX_UPLOAD_MB * 1024 * 1024)
    return `That file is ${(file.size / 1024 / 1024).toFixed(1)} MB. The limit is ${MAX_UPLOAD_MB} MB.`;
  return null;
}

/**
 * Uploads and indexes a PDF. Resolves to the library entry.
 * onProgress({ stage: "uploading" | "processing", fraction }) follows the upload.
 * The summary is generated afterwards (see requestSummary) so this returns
 * as soon as the document is searchable.
 */
export async function uploadPdf(file, onProgress) {
  const problem = validatePdf(file);
  if (problem) throw new Error(problem);

  const form = new FormData();
  form.append("file", file);
  onProgress?.({ stage: "uploading", fraction: 0 });
  const data = await apiUpload("/upload-pdf?summarize=false", form, (fraction) =>
    onProgress?.(fraction >= 1 ? { stage: "processing", fraction: 1 } : { stage: "uploading", fraction })
  );

  if (!data.document_id) {
    // Blank or scanned PDF: nothing to search, so nothing to open.
    throw new Error(
      data.summary_error ||
        data.warnings?.[0] ||
        "No readable text was found in this PDF. It is probably scanned, so it needs OCR (text recognition) first."
    );
  }
  const doc = { ...addFromUpload(data), duplicate: Boolean(data.duplicate) };
  await savePdf(doc.id, file);
  return doc;
}

const inFlight = new Map();

/**
 * Generates (or fetches the server's cached) whole-document summary. Calls
 * for the same document share one request, so leaving and reopening the
 * workspace never starts a second generation.
 */
export function requestSummary(id) {
  if (inFlight.has(id)) return inFlight.get(id);
  updateDocument(id, { summaryError: "" });
  const p = apiRequest(`/documents/${id}/summary`, { method: "POST" })
    .then((data) => {
      updateDocument(id, { summary: data.summary, summaryError: "", summaryAt: Date.now() });
      return data.summary;
    })
    .catch((err) => {
      updateDocument(id, { summaryError: err.message, ...(err.status === 404 ? { expired: true } : {}) });
      throw err;
    })
    .finally(() => inFlight.delete(id));
  inFlight.set(id, p);
  return p;
}

export function isSummarizing(id) {
  return inFlight.has(id);
}

/** Removes the document from the server (if still there) and from this browser. */
export async function deleteDocument(id) {
  const doc = getDocument(id);
  try {
    await apiRequest(`/documents/${id}`, { method: "DELETE" });
  } catch (err) {
    // Already expired on the server: still remove it locally.
    if (err.status !== 404) throw err;
  }
  removeDocument(id);
  await deletePdf(id);
  return doc;
}

// ---------------------------------------------------------------------------
// Quiz and key points
// ---------------------------------------------------------------------------
const quizInFlight = new Map();
const startedAt = new Map(); // "quiz:<id>" / "keypoints:<id>" -> Date.now() when started

/** When a running quiz or key-points request started (for the elapsed-time display). */
export function startedAtFor(kind, id) {
  return startedAt.get(`${kind}:${id}`) || Date.now();
}

/**
 * Generates a new quiz from across the whole document. Several model calls,
 * so it can take a minute or more; a second call for the same document while
 * one is running shares it.
 */
export function generateQuiz(id, numQuestions, difficulty) {
  if (quizInFlight.has(id)) return quizInFlight.get(id);
  const p = apiRequest(`/documents/${id}/quiz`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ num_questions: numQuestions, difficulty }),
  })
    .catch((err) => {
      if (err.status === 404) updateDocument(id, { expired: true });
      throw err;
    })
    .finally(() => {
      quizInFlight.delete(id);
      startedAt.delete(`quiz:${id}`);
    });
  quizInFlight.set(id, p);
  startedAt.set(`quiz:${id}`, Date.now());
  return p;
}

export function quizInProgress(id) {
  return quizInFlight.get(id) || null;
}

const keyPointsInFlight = new Map();

/** Extracts (or fetches the server's cached) key points and stores them in the library. */
export function requestKeyPoints(id, { refresh = false } = {}) {
  if (keyPointsInFlight.has(id)) return keyPointsInFlight.get(id);
  updateDocument(id, { keyPointsError: "" });
  const p = apiRequest(`/documents/${id}/key-points${refresh ? "?refresh=true" : ""}`, { method: "POST" })
    .then((data) => {
      updateDocument(id, { keyPoints: data, keyPointsError: "", keyPointsAt: Date.now() });
      return data;
    })
    .catch((err) => {
      updateDocument(id, { keyPointsError: err.message, ...(err.status === 404 ? { expired: true } : {}) });
      throw err;
    })
    .finally(() => {
      keyPointsInFlight.delete(id);
      startedAt.delete(`keypoints:${id}`);
    });
  keyPointsInFlight.set(id, p);
  startedAt.set(`keypoints:${id}`, Date.now());
  return p;
}

export function keyPointsInProgress(id) {
  return keyPointsInFlight.get(id) || null;
}
