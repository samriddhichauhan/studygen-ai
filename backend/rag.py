"""Retrieval-Augmented Generation: ingest PDFs, retrieve chunks, answer with Gemini."""
import logging
import re
import math
import threading
import time
from collections import OrderedDict

import numpy as np

import config
import embeddings
import vector_store
from chunking import chunk_pages, search_text
from keyword_search import BM25
from gemini_client import call_model
from pdf_processing import ExtractedDocument, extract_pdf

logger = logging.getLogger("studygen")

NOT_FOUND_ANSWER = "I couldn't find that in the document."

# The frontend renders simple Markdown but not LaTeX, which Gemini likes to use.
PLAIN_TEXT = "Write any formula as plain text, like W = m * g, without LaTeX or $ signs."


def plain_math(text: str) -> str:
    """Remove LaTeX inline-math markers the model may still add: "$W = m * g$" -> "W = m * g"."""
    text = re.sub(r"\$\$?([^$\n]{1,200}?)\$\$?", r"\1", text)
    return text.replace("\\times", "×").replace("\\cdot", "·")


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
    vectors = embeddings.embed_texts([c.search_text for c in chunks])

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
    # Headings are indexed with their chunks, so a section's name finds its text.
    entry = (rows, BM25([search_text(r["text"], r.get("section", "")) for r in rows]),
             np.array([r["embedding"] for r in rows], dtype=float))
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
            hits.append({"text": row["text"], "page": row["page"], "chunk_index": idx, "score": score,
                         "section": row.get("section", "")})
        if len(hits) == k:
            break

    selected, used = [], 0
    for hit in hits:
        if selected and used + len(hit["text"]) > config.MAX_CONTEXT_CHARS:
            break
        selected.append(hit)
        used += len(hit["text"])
    return selected


# Follow-up questions: how much of the recent conversation is used.
HISTORY_TURNS = 6  # messages (3 questions and their answers)
HISTORY_ANSWER_CHARS = 500


def recent_history(history: list[dict] | None) -> list[dict]:
    """The last few well-formed chat messages, with answers shortened."""
    turns = []
    for turn in (history or [])[-HISTORY_TURNS:]:
        text = " ".join(str(turn.get("text", "")).split())
        if turn.get("role") not in ("user", "assistant") or not text:
            continue
        if turn["role"] == "assistant":
            text = text[:HISTORY_ANSWER_CHARS]
        turns.append({"role": turn["role"], "text": text[:1000]})
    return turns


def retrieve_for_chat(document_id: str, question: str, history: list[dict]) -> list[dict]:
    """Chunks for the question; for a follow-up, also for the question in context.

    "Why does that happen?" alone finds little, so the previous question is
    added to a second, local search. Chunks for the question itself come first,
    so changing the topic still works. No extra model call is made.
    """
    hits = retrieve(document_id, question)
    previous = [t["text"] for t in history if t["role"] == "user"]
    if not previous:
        return hits
    seen = {h["chunk_index"] for h in hits}
    used = sum(len(h["text"]) for h in hits)
    for hit in retrieve(document_id, f"{previous[-1]} {question}"):
        if hit["chunk_index"] in seen:
            continue
        if hits and used + len(hit["text"]) > config.MAX_CONTEXT_CHARS:
            break
        hits.append(hit)
        seen.add(hit["chunk_index"])
        used += len(hit["text"])
    return hits


def _label(hit: dict) -> str:
    """[Page 3] or [Page 3 · Chapter 2: Forces]: the heading helps the model place the excerpt."""
    section = hit.get("section") or ""
    if section and not hit["text"].startswith(section):
        return f"[Page {hit['page']} · {section}]"
    return f"[Page {hit['page']}]"


def build_prompt(question: str, hits: list[dict], history: list[dict] | None = None) -> str:
    # Excerpts in page order read more naturally than in score order.
    ordered = sorted(hits, key=lambda h: h["chunk_index"])
    excerpts = "\n\n".join(f"{_label(h)}\n{h['text']}" for h in ordered)
    conversation = ""
    if history:
        lines = "\n".join(f"{'Student' if t['role'] == 'user' else 'Tutor'}: {t['text']}" for t in history)
        conversation = (
            f"Conversation so far:\n{lines}\n\n"
            'The question may refer to the conversation (like "it" or "explain that more simply"). '
            "Use the conversation only to understand what is being asked; take every fact from the excerpts.\n\n"
        )
    return (
        "Read the document excerpts and answer the question in one or two full sentences, "
        "using only facts from the excerpts and naming the page, like (page 3). Do not use "
        f'outside knowledge. If the excerpts do not answer it, say "{NOT_FOUND_ANSWER}" '
        f"{PLAIN_TEXT}\n\n"
        f"Excerpts:\n{excerpts}\n\n"
        f"{conversation}"
        f"Question: {question}"
    )


def _sources(hits: list[dict]) -> list[dict]:
    return [
        {
            "page": h["page"],
            "score": h["score"],
            "excerpt": h["text"],
        }
        for h in hits
    ]


_CITATION = re.compile(r"\s*\((?:on |see )?pages? (\d+(?:\s*(?:,|and|-|–)\s*\d+)*)\)", re.IGNORECASE)
_NUMBER = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w])")
_LIST_MARKER = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+")
_SENTENCE = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])")
MIN_CITATION_SUPPORT = 0.4


def _cited_pages(text: str) -> list[int]:
    pages = []
    for match in _CITATION.finditer(text):
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
        if re.search(r"[-–]", match.group(1)) and len(numbers) == 2 and 0 <= numbers[1] - numbers[0] <= 20:
            numbers = list(range(numbers[0], numbers[1] + 1))
        pages.extend(numbers)
    return pages


_NUMBER_WORDS = ("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
                 "fifteen sixteen seventeen eighteen nineteen twenty").split()


def _numbers(text: str) -> set[str]:
    """Numbers in the text, including small numbers written as words ("two" -> "2")."""
    found = {n.replace(",", "") for n in _NUMBER.findall(text)}
    words = set(re.findall(r"[a-z]+", text.lower()))
    found.update(str(i) for i, w in enumerate(_NUMBER_WORDS) if w in words)
    return found


def verify_citations(answer: str, hits: list[dict], question: str = "") -> tuple[str, list[int]]:
    """Check every sentence of an answer against the excerpts it was written from.

    - A cited page must be one of the excerpts' pages and its text must support
      the sentence (share most of its content words). Otherwise the citation is
      moved to the excerpt page that does support it, or removed.
    - A sentence stating a number that appears in no excerpt (nor the question)
      is dropped as unsupported, unless it is the only sentence.
    Returns the checked answer and the pages it cites, in order of first use.
    The answer is None when every sentence states numbers the excerpts don't
    contain: nothing in it can be trusted.
    """
    from keyword_search import tokenize

    page_tokens: dict[int, set[str]] = {}
    for hit in hits:
        page_tokens.setdefault(hit["page"], set()).update(tokenize(hit["text"]))
    known_numbers = _numbers(" ".join(h["text"] for h in hits) + " " + question)

    def support(tokens: set[str], page: int) -> float:
        return len(tokens & page_tokens.get(page, set())) / len(tokens) if tokens else 0.0

    lines_out, cited, dropped, kept = [], [], 0, 0
    for line in answer.split("\n"):
        marker = _LIST_MARKER.match(line)
        prefix = marker.group(0) if marker else ""
        body = line[len(prefix):]
        sentences_out = []
        for sentence in _SENTENCE.split(body) if body.strip() else []:
            plain = _CITATION.sub("", sentence)
            tokens = set(tokenize(plain))
            invented = _numbers(plain) - known_numbers
            if invented:
                logger.info("Answer check: dropped a sentence with unsupported numbers %s", sorted(invented))
                dropped += 1
                sentences_out.append(None)
                continue
            pages = _cited_pages(sentence)
            if pages:
                good = [p for p in dict.fromkeys(pages) if support(tokens, p) >= MIN_CITATION_SUPPORT]
                if not good:
                    best = max(page_tokens, key=lambda p: support(tokens, p), default=None)
                    if best is not None and support(tokens, best) >= MIN_CITATION_SUPPORT:
                        good = [best]
                if good != list(dict.fromkeys(pages)):
                    logger.info("Answer check: citation %s changed to %s", pages, good)
                label = ""
                if good:
                    label = f" (page {good[0]})" if len(good) == 1 else f" (pages {', '.join(map(str, good))})"
                match = _CITATION.search(sentence)
                trailing = re.search(r"[.!?]*$", plain.rstrip()).group(0)
                core = plain.rstrip()[: len(plain.rstrip()) - len(trailing)] if trailing else plain.rstrip()
                sentence = f"{core}{label}{trailing}" if match else sentence
                cited.extend(good)
            kept += 1
            sentences_out.append(sentence)
        text = " ".join(s for s in sentences_out if s)
        if body.strip() and not text:
            continue  # the whole line was unsupported
        lines_out.append(prefix + text if body.strip() else line)

    if kept == 0 and dropped:
        return None, []
    return "\n".join(lines_out).strip(), list(dict.fromkeys(cited))


def answer_question(document_id: str, question: str, history: list[dict] | None = None) -> dict:
    """Raises vector_store.DocumentNotFound and gemini_client.AIError.

    `history` is the recent chat ([{"role": "user" | "assistant", "text": ...}])
    so follow-up questions are understood. Still one model call per question."""
    history = recent_history(history)
    hits = retrieve_for_chat(document_id, question, history)
    if not hits:
        return {"answer": NOT_FOUND_ANSWER, "sources": [], "pages": []}

    prompt = build_prompt(question, hits, history)
    answer = plain_math(call_model(prompt))
    if "couldn't find that in the document" in answer.lower():
        return {"answer": NOT_FOUND_ANSWER, "sources": [], "pages": []}

    # Citations must point at pages whose text supports the sentence.
    answer, cited = verify_citations(answer, hits, question)
    if answer is None:
        return {"answer": NOT_FOUND_ANSWER, "sources": [], "pages": []}
    pages = cited or sorted({h["page"] for h in hits})
    # The excerpts the answer cites come first in the sources.
    order = {p: i for i, p in enumerate(cited)}
    sources = sorted(hits, key=lambda h: order.get(h["page"], len(order)))  # stable: retrieval order otherwise
    return {"answer": answer, "sources": _sources(sources), "pages": pages}


def answer_from_context(context: str, question: str) -> str:
    """Legacy path for clients that still send raw text instead of a document id."""
    prompt = f"""You are StudyGen, a study assistant. Answer using ONLY the text below.
If the text does not contain the answer, reply: "{NOT_FOUND_ANSWER}"

Text:
{context[:config.MAX_CONTEXT_CHARS]}

Question: {question}
Answer:"""
    return call_model(prompt)


# ---------------------------------------------------------------------------
# Whole-document summary
# ---------------------------------------------------------------------------
def _representative_text(rows: list[dict], budget: int) -> str:
    """Chunks that cover the whole section, kept in reading order.

    The section is cut into as many consecutive stretches as there is room for
    chunks, and the most typical chunk of each stretch is taken. Picking only
    chunks close to the section's overall average would skip any part that is
    about something different, so summaries could miss whole topics."""
    if sum(len(r["text"]) for r in rows) <= budget:
        return "\n".join(r["text"] for r in rows)
    average = sum(len(r["text"]) for r in rows) / len(rows)
    slots = max(1, min(len(rows), int(budget // max(average, 1))))
    vectors = np.array([r["embedding"] for r in rows], dtype=float)
    chosen, used = [], 0
    for stretch in np.array_split(np.arange(len(rows)), slots):
        if not len(stretch):
            continue
        centre = vectors[stretch].mean(axis=0)
        best = int(stretch[np.argmax(vectors[stretch] @ centre)])
        length = len(rows[best]["text"])
        if chosen and used + length > budget:
            continue
        chosen.append(best)
        used += length
    return "\n".join(rows[i]["text"] for i in sorted(chosen))


_summary_cache: OrderedDict[str, str] = OrderedDict()
_summary_locks: dict[str, threading.Lock] = {}


def peek_summary(document_id: str) -> str | None:
    """The cached summary, if there is one (never calls the model)."""
    with _cache_lock:
        return _summary_cache.get(document_id)


def cached_summary(document_id: str) -> str:
    """summarize_document, remembered for recently used documents.

    Simultaneous requests for the same document (the upload page and the
    workspace, two tabs) share one generation instead of each calling Gemini."""
    with _cache_lock:
        if document_id in _summary_cache:
            return _summary_cache[document_id]
        lock = _summary_locks.setdefault(document_id, threading.Lock())
    with lock:
        with _cache_lock:
            if document_id in _summary_cache:  # made while we waited
                return _summary_cache[document_id]
        summary = summarize_document(document_id)
        with _cache_lock:
            _summary_cache[document_id] = summary
            while len(_summary_cache) > 32:
                _summary_cache.popitem(last=False)
            _summary_locks.pop(document_id, None)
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
            f"Use only the text given. Reply with the bullet points only. {PLAIN_TEXT}\n\nText:\n{text}"
        )
        notes.append((pages, plain_math(call_model(prompt))))

    if len(notes) == 1:
        return notes[0][1]

    combined = "\n\n".join(f"Notes on {pages}:\n{note}" for pages, note in notes)
    prompt = (
        "Combine these notes into one summary of the whole document as 5 to 8 simple "
        f"bullet points for a student. Use only the notes given. Reply with the bullet points only. {PLAIN_TEXT}\n\n"
        f"{combined}"
    )
    return plain_math(call_model(prompt))


# ---------------------------------------------------------------------------
# AI Explain: a passage the student selected, in one of four styles
# ---------------------------------------------------------------------------
EXPLAIN_STYLES = {
    "simple": (
        "Explain it in simple, everyday language for a beginner, in 3 to 6 short sentences. "
        "Avoid jargon; if a technical word is needed, say what it means."
    ),
    "detailed": (
        "Give a detailed explanation: what it means, the ideas it depends on, why it matters, and how it "
        "connects to the rest of the document. Use short paragraphs or bullet points."
    ),
    "examples": (
        "Explain it through 2 or 3 concrete real-world examples. The idea itself and every fact about it must "
        "come from the document; the examples may be everyday situations, introduced as illustrations "
        '(for example "Imagine...").'
    ),
    "steps": (
        "Explain it step by step, as a numbered list. Each step is one or two sentences and builds on the one before."
    ),
}
EXPLAIN_SELECTION_CHARS = 3000


def _page_rows(document_id: str, page: int) -> list[dict]:
    rows = [r for r in vector_store.all_chunks(document_id) if r["page"] == page]
    return [{"text": r["text"], "page": r["page"], "chunk_index": r["chunk_index"], "score": 1.0} for r in rows]


def explain(
    document_id: str,
    text: str,
    style: str,
    page: int | None = None,
    question: str | None = None,
    history: list[dict] | None = None,
) -> dict:
    """Explanation of a selected passage, using the document around it.

    Context: the chunks of the page it was selected on (when known) and the
    chunks most related to the passage (and to a follow-up question). One
    Gemini request. Raises vector_store.DocumentNotFound and AIError."""
    selection = " ".join(text.split())[:EXPLAIN_SELECTION_CHARS]
    history = recent_history(history)
    hits = _page_rows(document_id, page)[:3] if page else []
    if not hits:
        vector_store.document_info(document_id)  # DocumentNotFound for an unknown document
    query = f"{selection} {question}" if question else selection
    seen = {h["chunk_index"] for h in hits}
    used = sum(len(h["text"]) for h in hits)
    for hit in retrieve(document_id, query[:2000]):
        if hit["chunk_index"] in seen:
            continue
        if hits and used + len(hit["text"]) > config.MAX_CONTEXT_CHARS:
            break
        hits.append(hit)
        seen.add(hit["chunk_index"])
        used += len(hit["text"])

    ordered = sorted(hits, key=lambda h: h["chunk_index"])
    excerpts = "\n\n".join(f"{_label(h)}\n{h['text']}" for h in ordered) or "(no other related text found)"
    where = f" on page {page}" if page else ""
    conversation = ""
    if history:
        lines = "\n".join(f"{'Student' if t['role'] == 'user' else 'Tutor'}: {t['text']}" for t in history)
        conversation = f"Conversation so far:\n{lines}\n\n"
    task = (
        f"The student's follow-up question: {question}\nAnswer it about the selected passage. "
        if question else ""
    )
    prompt = (
        "You are a patient tutor. A student selected a passage from their study document"
        f"{where} and wants to understand it.\n"
        f"{EXPLAIN_STYLES[style]}\n"
        "Base the explanation on the selected passage and the document excerpts; do not add facts that are not in "
        "them. If something needed is not in the document, say so briefly. Name pages like (page 3) when you use "
        f"an excerpt. Use simple Markdown (short paragraphs, - bullets or 1. numbered lists). {PLAIN_TEXT} "
        "Start directly with the explanation: no greeting and no restating of the request.\n\n"
        f"Selected passage:\n\"\"\"{selection}\"\"\"\n\n"
        f"Document excerpts:\n{excerpts}\n\n"
        f"{conversation}{task}"
    ).rstrip()
    explanation = plain_math(call_model(prompt, temperature=0.3, max_tokens=1200))
    return {
        "explanation": explanation,
        "style": style,
        "sources": _sources(hits),
        "pages": sorted({h["page"] for h in hits}),
    }
