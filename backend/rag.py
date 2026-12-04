"""Retrieval-Augmented Generation: ingest PDFs, retrieve chunks, answer with Ollama."""
import logging
import math
import threading
import time
from collections import OrderedDict

import numpy as np

import config
import embeddings
import vector_store
from chunking import chunk_pages
from keyword_search import BM25
from ollama_client import call_ollama
from pdf_processing import ExtractedDocument, extract_pdf

logger = logging.getLogger("studygen")

NOT_FOUND_ANSWER = "I couldn't find that in the document."


# ---------------------------------------------------------------------------
# Ingestion
# ---------------------------------------------------------------------------
def ingest_pdf(content: bytes, filename: str) -> tuple[dict, ExtractedDocument]:
    """Extract, chunk, embed and store a PDF.

    Returns (info, extracted). info["document_id"] is None when the PDF has no
    extractable text (blank or scanned), because there is nothing to search.
    Raises pdf_processing.PdfProcessingError for unreadable PDFs.
    """
    started = time.perf_counter()
    extracted = extract_pdf(content)

    info = {
        "document_id": None,
        "filename": filename,
        "page_count": extracted.page_count,
        "pages_with_text": len(extracted.pages),
        "pages_without_text": extracted.pages_without_text,
        "chunk_count": 0,
        "metadata": extracted.metadata,
    }
    if not extracted.has_text:
        return info, extracted

    chunks = chunk_pages(extracted.pages)
    vectors = embeddings.embed_texts([c.text for c in chunks])

    document_id = vector_store.new_document_id()
    stored = {
        "filename": filename,
        "page_count": extracted.page_count,
        "pages_with_text": len(extracted.pages),
        "chunk_count": len(chunks),
        "pages_without_text": ",".join(map(str, extracted.pages_without_text)),
        **{f"pdf_{k}": v for k, v in extracted.metadata.items()},
    }
    vector_store.store_document(document_id, stored, chunks, vectors)

    info["document_id"] = document_id
    info["chunk_count"] = len(chunks)
    logger.info(
        "Ingested %r: %d pages, %d chunks in %.1fs",
        filename, extracted.page_count, len(chunks), time.perf_counter() - started,
    )
    return info, extracted


# ---------------------------------------------------------------------------
# Retrieval
# ---------------------------------------------------------------------------
_RRF_K = 60            # standard Reciprocal Rank Fusion constant
_CANDIDATES = 20       # candidates taken from each retriever before fusion
_index_cache: OrderedDict[str, tuple[list[dict], BM25, np.ndarray]] = OrderedDict()
_cache_lock = threading.Lock()


def _keyword_index(document_id: str) -> tuple[list[dict], BM25, np.ndarray]:
    """All chunks + a BM25 index + the chunk vectors, cached for recent documents."""
    with _cache_lock:
        if document_id in _index_cache:
            _index_cache.move_to_end(document_id)
            return _index_cache[document_id]
    rows = vector_store.all_chunks(document_id)
    entry = (rows, BM25([r["text"] for r in rows]), np.array([r["embedding"] for r in rows], dtype=float))
    with _cache_lock:
        _index_cache[document_id] = entry
        while len(_index_cache) > 8:
            _index_cache.popitem(last=False)
    return entry


def forget_document(document_id: str) -> None:
    with _cache_lock:
        _index_cache.pop(document_id, None)
        _summary_cache.pop(document_id, None)


def retrieve(document_id: str, question: str, k: int | None = None) -> list[dict]:
    """Most relevant chunks of this document, best first, within the context budget.

    Hybrid retrieval: semantic search in ChromaDB and BM25 keyword search are
    merged with Reciprocal Rank Fusion. A chunk is only used if it is
    semantically related to the question (cosine >= MIN_RELEVANCE) or contains
    a rare, distinctive word from it (a name, code or number), so common-word
    coincidences never put unrelated text in front of the model.
    """
    k = k or config.RETRIEVAL_TOP_K
    query_vector = embeddings.embed_query(question)
    dense = vector_store.query(document_id, query_vector, _CANDIDATES)

    rows, bm25, vectors = _keyword_index(document_id)
    cosine = vectors @ np.array(query_vector, dtype=float)
    keyword_scores = bm25.scores(question)
    lexical = [i for i in np.argsort(keyword_scores)[::-1][:_CANDIDATES] if keyword_scores[i] > 0]

    fused: dict[int, float] = {}
    for rank, hit in enumerate(dense):
        fused[hit["chunk_index"]] = fused.get(hit["chunk_index"], 0) + 1 / (_RRF_K + rank + 1)
    for rank, i in enumerate(lexical):
        idx = rows[i]["chunk_index"]
        fused[idx] = fused.get(idx, 0) + 1 / (_RRF_K + rank + 1)

    by_index = {r["chunk_index"]: (pos, r) for pos, r in enumerate(rows)}
    hits = []
    for idx in sorted(fused, key=fused.get, reverse=True):
        pos, row = by_index[idx]
        score = round(float(cosine[pos]), 4)
        if score >= config.MIN_RELEVANCE or bm25.matches_rare_term(question, pos):
            hits.append({"text": row["text"], "page": row["page"], "chunk_index": idx, "score": score})
        if len(hits) == k:
            break

    selected, used = [], 0
    for hit in hits:
        if selected and used + len(hit["text"]) > config.MAX_CONTEXT_CHARS:
            break
        selected.append(hit)
        used += len(hit["text"])
    return selected


def build_prompt(question: str, hits: list[dict]) -> str:
    # Excerpts in page order read more naturally than in score order.
    ordered = sorted(hits, key=lambda h: h["chunk_index"])
    excerpts = "\n\n".join(f"[Page {h['page']}]\n{h['text']}" for h in ordered)
    # Ollama wraps this in the model's own chat template, so the prompt must not
    # end with its own "Answer:" cue: phi then stops mid-sentence.
    return (
        "Read the document excerpts and answer the question in one or two full sentences, "
        "using only facts from the excerpts and naming the page, like (page 3). Do not use "
        f'outside knowledge. If the excerpts do not answer it, say "{NOT_FOUND_ANSWER}"\n\n'
        f"Excerpts:\n{excerpts}\n\n"
        f"Question: {question}"
    )


# Small models sometimes keep writing after the answer (even inventing a next
# "User:" turn); cut them off there. Passing `stop` to Ollama replaces the
# model's own stop words, so the chat-template markers are repeated here.
ANSWER_STOP = [
    "\n\n\n", "\nQuestion:", "\nExcerpts:",
    "User:", "Assistant:", "System:", "<|user|>", "<|end|>",
]


def looks_unfinished(answer: str) -> bool:
    """phi occasionally stops mid-sentence ("...an average of only")."""
    return not answer.rstrip().endswith((".", "!", "?", ")", '"', "'", "]", "*"))


def _sources(hits: list[dict]) -> list[dict]:
    return [
        {
            "page": h["page"],
            "score": h["score"],
            "excerpt": h["text"],
        }
        for h in hits
    ]


def answer_question(document_id: str, question: str) -> dict:
    """Raises vector_store.DocumentNotFound and ollama_client.OllamaError."""
    hits = retrieve(document_id, question)
    if not hits:
        return {"answer": NOT_FOUND_ANSWER, "sources": [], "pages": []}

    prompt = build_prompt(question, hits)
    answer = call_ollama(prompt, stop=ANSWER_STOP)
    if looks_unfinished(answer):
        # One retry with a different sample; keep the longer, finished one.
        retry = call_ollama(prompt, stop=ANSWER_STOP, temperature=0.6)
        if not looks_unfinished(retry) or len(retry) > len(answer):
            answer = retry
    if "couldn't find that in the document" in answer.lower():
        return {"answer": NOT_FOUND_ANSWER, "sources": [], "pages": []}

    return {
        "answer": answer,
        "sources": _sources(hits),
        "pages": sorted({h["page"] for h in hits}),
    }


def answer_from_context(context: str, question: str) -> str:
    """Legacy path for clients that still send raw text instead of a document id."""
    prompt = f"""You are StudyGen, a study assistant. Answer using ONLY the text below.
If the text does not contain the answer, reply: "{NOT_FOUND_ANSWER}"

Text:
{context[:config.MAX_CONTEXT_CHARS]}

Question: {question}
Answer:"""
    return call_ollama(prompt)


# ---------------------------------------------------------------------------
# Whole-document summary
# ---------------------------------------------------------------------------
def _representative_text(rows: list[dict], budget: int) -> str:
    """Pick the chunks closest to the section's average meaning, kept in reading order."""
    if sum(len(r["text"]) for r in rows) <= budget:
        return "\n".join(r["text"] for r in rows)
    vectors = np.array([r["embedding"] for r in rows], dtype=float)
    centroid = vectors.mean(axis=0)
    ranked = np.argsort(-(vectors @ centroid))
    chosen, used = [], 0
    for i in ranked:
        length = len(rows[i]["text"])
        if chosen and used + length > budget:
            continue
        chosen.append(int(i))
        used += length
    return "\n".join(rows[i]["text"] for i in sorted(chosen))


_summary_cache: OrderedDict[str, str] = OrderedDict()


def cached_summary(document_id: str) -> str:
    """summarize_document, remembered for recently used documents."""
    with _cache_lock:
        if document_id in _summary_cache:
            return _summary_cache[document_id]
    summary = summarize_document(document_id)
    with _cache_lock:
        _summary_cache[document_id] = summary
        while len(_summary_cache) > 32:
            _summary_cache.popitem(last=False)
    return summary


def summarize_document(document_id: str) -> str:
    """Summarise the whole document with a bounded number of model calls.

    The document is split into up to SUMMARY_MAX_SECTIONS consecutive sections.
    Each section is summarised from its most representative chunks, then the
    section notes are merged into one summary (map-reduce).
    """
    rows = vector_store.all_chunks(document_id)
    if not rows:
        return ""
    total = sum(len(r["text"]) for r in rows)
    n_sections = max(1, min(
        config.SUMMARY_MAX_SECTIONS, math.ceil(total / config.SUMMARY_SECTION_CHARS), len(rows)
    ))
    size = math.ceil(len(rows) / n_sections)
    sections = [rows[i:i + size] for i in range(0, len(rows), size)]

    notes = []
    for section in sections:
        first, last = section[0]["page"], section[-1]["page"]
        pages = f"page {first}" if first == last else f"pages {first}-{last}"
        text = _representative_text(section, config.SUMMARY_SECTION_CHARS)
        prompt = (
            f"Summarize this part of a document ({pages}) in 3 to 5 simple bullet points. "
            f"Use only the text given.\n\nText:\n{text}"
        )
        notes.append((pages, call_ollama(prompt)))

    if len(notes) == 1:
        return notes[0][1]

    combined = "\n\n".join(f"Notes on {pages}:\n{note}" for pages, note in notes)
    prompt = (
        "Combine these notes into one summary of the whole document as 5 to 8 simple "
        "bullet points for a student. Use only the notes given.\n\n"
        f"{combined}"
    )
    return call_ollama(prompt)
