import hashlib
import logging
import os
import re
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import config
import embeddings
import flashcards
import notes_export
import practice
import rag
import study_db
import study_notes
import study_tools
import vector_store
from gemini_client import AIError
from pdf_processing import PdfProcessingError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("studygen")

PREVIEW_CHARS = 2000
SCANNED_MESSAGE = (
    "No readable text was found in this PDF. It is probably scanned (its pages are pictures of text), "
    "so it needs OCR (text recognition) first. Open it in a tool that can recognise text, for example "
    "Google Drive (Open with > Google Docs) or a PDF editor's \"Recognise text\" option, save it as a new "
    "PDF, and upload that."
)


def _forget(document_id: str) -> None:
    """Drop cached indexes, summaries and key points of a removed document."""
    rag.forget_document(document_id)
    study_tools.forget_document(document_id)
    study_notes.forget_document(document_id)


vector_store.on_delete(_forget)


def _cleanup_expired() -> None:
    try:
        vector_store.delete_expired(config.DOCUMENT_TTL_HOURS)
    except Exception:
        logger.exception("Could not clean up expired documents")


def _cleanup_loop(stop: threading.Event) -> None:
    """Remove expired documents regularly, not only when the server starts."""
    while not stop.wait(config.CLEANUP_INTERVAL_MINUTES * 60):
        _cleanup_expired()


@asynccontextmanager
async def lifespan(app: FastAPI):
    _cleanup_expired()
    stop = threading.Event()
    if config.DOCUMENT_TTL_HOURS > 0 and config.CLEANUP_INTERVAL_MINUTES > 0:
        threading.Thread(target=_cleanup_loop, args=(stop,), daemon=True, name="expiry").start()
    # Load the embedding model in the background so the first upload is fast.
    threading.Thread(target=embeddings.get_model, daemon=True).start()
    yield
    stop.set()


app = FastAPI(
    title="StudyGen API",
    lifespan=lifespan,
    docs_url="/docs" if config.API_DOCS else None,
    redoc_url=None,
    openapi_url="/openapi.json" if config.API_DOCS else None,
)

LEARNER_HEADER = "X-StudyGen-Learner"

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=False,  # no cookies: the learner id is an explicit header
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type", LEARNER_HEADER],
)


@app.middleware("http")
async def security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Cache-Control", "no-store")
    return response


# ---------------------------------------------------------------------------
# Learners and document ownership
# ---------------------------------------------------------------------------
_LEARNER = re.compile(r"[A-Za-z0-9_-]{16,64}")


def learner_id(x_studygen_learner: str | None = Header(default=None)) -> str:
    """The browser's random learner id. StudyGen has no accounts: this id keeps
    one student's documents, flashcards and progress apart from another's.
    Without the header (single-user installs, older clients) it is "local"."""
    if x_studygen_learner is None:
        return study_db.LOCAL_OWNER
    if not _LEARNER.fullmatch(x_studygen_learner):
        raise HTTPException(status_code=400, detail="Invalid learner id.")
    return x_studygen_learner


def _authorize(document_id: str, learner: str) -> None:
    """404 unless the document belongs to this learner.

    Documents recorded before owners existed are claimed by the first learner
    who uses them. Another learner's document looks exactly like a missing one,
    so its existence is never revealed."""
    _check_id(document_id)
    owner = study_db.owner_of(document_id)
    if owner is None:
        if study_db.has_document(document_id):
            study_db.claim_unowned(learner)
        else:
            try:
                info = vector_store.document_info(document_id)
            except vector_store.DocumentNotFound:
                raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
            study_db.upsert_document(document_id, info.get("filename") or "document.pdf",
                                     info.get("page_count") or 0, owner=learner)
        owner = study_db.owner_of(document_id)
    if owner != learner:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)


_upload_slots = threading.BoundedSemaphore(max(1, config.MAX_CONCURRENT_UPLOADS))


@app.get("/")
def home():
    return {"message": "StudyGen Backend Running 🚀"}


# ---------------------------------------------------------------------------
# Upload PDF
# ---------------------------------------------------------------------------
def _display_name(filename: str | None) -> str:
    """Filename for display only; it is never used as a path."""
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    return name[:255] or "document.pdf"


def _page_list(pages: list[int]) -> str:
    shown = ", ".join(map(str, pages[:20]))
    return shown + (f" and {len(pages) - 20} more" if len(pages) > 20 else "")


# Plain `def` (not async): parsing and embedding are CPU-bound, so FastAPI runs
# this in a worker thread and the server stays responsive.
@app.post("/upload-pdf")
def upload_pdf(file: UploadFile = File(...), summarize: bool = True, learner: str = Depends(learner_id)):
    """Index a PDF. With summarize=false the summary is skipped so the upload
    returns in seconds; fetch it afterwards from POST /documents/{id}/summary."""
    display_name = _display_name(file.filename)

    if not display_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    max_bytes = config.MAX_UPLOAD_MB * 1024 * 1024
    content = file.file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413, detail=f"The PDF is larger than the {config.MAX_UPLOAD_MB} MB limit."
        )
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    # The signature must be in the first KB (as PDF readers require), whatever the
    # file is called; the extension alone proves nothing.
    if b"%PDF-" not in content[:1024]:
        raise HTTPException(status_code=400, detail="The file is not a valid PDF.")

    # The same file uploaded again by the same learner: reuse its index instead of
    # processing it again (no re-embedding, cached summary and key points kept).
    content_hash = hashlib.sha256(content).hexdigest()
    duplicate = _existing_upload(learner, content_hash, display_name) if config.DEDUPLICATE_UPLOADS else None
    if duplicate:
        if summarize and not duplicate["summary"]:
            try:
                duplicate["summary"] = rag.cached_summary(duplicate["document_id"])
            except AIError as exc:
                duplicate["summary_error"] = exc.message
        return duplicate

    if not _upload_slots.acquire(timeout=config.UPLOAD_QUEUE_SECONDS):
        raise HTTPException(status_code=503, detail="The server is busy processing other PDFs. Please try again in a minute.")
    # The PDF is processed in memory: the user-supplied filename never touches a path.
    try:
        info, extracted = rag.ingest_pdf(content, display_name)
    except PdfProcessingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except Exception:
        logger.exception("Failed to process an upload")
        raise HTTPException(status_code=500, detail="Something went wrong while processing the PDF.")
    finally:
        _upload_slots.release()

    if info.get("document_id"):
        study_db.upsert_document(info["document_id"], display_name, extracted.page_count,
                                 owner=learner, content_hash=content_hash)

    warnings = []
    summary, summary_error = None, None
    if not extracted.has_text:
        summary_error = SCANNED_MESSAGE
    else:
        if extracted.pages_without_text:
            warnings.append(
                f"{len(extracted.pages_without_text)} of {extracted.page_count} pages have no "
                f"readable text (page {_page_list(extracted.pages_without_text)}); they may be "
                "scanned images and cannot be searched."
            )
        try:
            if summarize:
                summary = rag.cached_summary(info["document_id"])
        except AIError as exc:
            # The document is indexed and chat still works once the AI is back;
            # the summary failure is reported separately, never as the summary.
            summary_error = exc.message

    full_text = extracted.full_text
    return {
        **info,
        "duplicate": False,
        "extracted_text": full_text[:PREVIEW_CHARS],
        "text_truncated": len(full_text) > PREVIEW_CHARS,
        "summary": summary,
        "summary_error": summary_error,
        "warnings": warnings,
    }


def _existing_upload(learner: str, content_hash: str, display_name: str) -> dict | None:
    """The upload response for an identical PDF this learner already has, if it is still indexed."""
    for document_id in study_db.find_by_hash(learner, content_hash):
        try:
            vector_store.touch(document_id)  # a fresh 24 hours
            info = vector_store.document_info(document_id)
            rows = vector_store.all_chunks(document_id)
        except vector_store.DocumentNotFound:
            continue
        logger.info("Upload is a duplicate of %s; reusing its index", document_id)
        study_db.upsert_document(document_id, display_name, info.get("page_count") or 0)
        without = [int(p) for p in str(info.get("pages_without_text") or "").split(",") if p.strip().isdigit()]
        preview, total = "", 0
        for row in rows:
            total += len(row["text"]) + 2
            if len(preview) < PREVIEW_CHARS:
                preview += ("\n\n" if preview else "") + row["text"]
        warnings = []
        if without:
            warnings.append(
                f"{len(without)} of {info.get('page_count')} pages have no readable text (page {_page_list(without)}); "
                "they may be scanned images and cannot be searched."
            )
        return {
            "document_id": document_id,
            "filename": display_name,
            "page_count": info.get("page_count") or 0,
            "pages_with_text": info.get("pages_with_text") or 0,
            "pages_without_text": without,
            "chunk_count": info.get("chunk_count") or len(rows),
            "metadata": {k[4:]: v for k, v in info.items() if k.startswith("pdf_")},
            "extracted_text": preview[:PREVIEW_CHARS],
            "text_truncated": total > PREVIEW_CHARS,
            "summary": rag.peek_summary(document_id),
            "summary_error": None,
            "warnings": warnings,
            "duplicate": True,
        }
    return None


# ---------------------------------------------------------------------------
# Ask (AI chat)
# ---------------------------------------------------------------------------
class ChatTurn(BaseModel):
    role: Literal["user", "assistant"]
    text: str = Field(..., max_length=8000)


class AskRequest(BaseModel):
    question: str = Field(..., max_length=2000)
    document_id: str | None = None
    # Recent messages, so follow-up questions ("why?", "explain that") make sense.
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)
    # Deprecated: raw text from older frontends that do not send document_id.
    context: str = Field(default="", max_length=50000)


@app.post("/ask")
def ask(data: AskRequest, learner: str = Depends(learner_id)):
    question = data.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please type a question.")

    try:
        if data.document_id:
            _authorize(data.document_id, learner)
            history = [turn.model_dump() for turn in data.history]
            return rag.answer_question(data.document_id, question, history)
        if data.context.strip():
            answer = rag.answer_from_context(data.context, question)
            return {"answer": answer, "sources": [], "pages": []}
    except vector_store.DocumentNotFound:
        raise HTTPException(
            status_code=404,
            detail="This document is no longer available. Please upload the PDF again.",
        )
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    raise HTTPException(
        status_code=400, detail="There is no PDF text to answer from. Upload a PDF first."
    )


# ---------------------------------------------------------------------------
# Documents
# ---------------------------------------------------------------------------
@app.get("/documents/{document_id}")
def get_document(document_id: str, learner: str = Depends(learner_id)):
    _authorize(document_id, learner)
    try:
        return {"document_id": document_id, **vector_store.document_info(document_id),
                "expires_at": vector_store.expires_at(document_id)}
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail="Document not found.")


@app.post("/documents/{document_id}/summary")
def document_summary(document_id: str, learner: str = Depends(learner_id)):
    """Summary of the whole document (generated once, then cached)."""
    _authorize(document_id, learner)
    try:
        return {"document_id": document_id, "summary": rag.cached_summary(document_id)}
    except vector_store.DocumentNotFound:
        raise HTTPException(
            status_code=404,
            detail="This document is no longer available. Please upload the PDF again.",
        )
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)


# ---------------------------------------------------------------------------
# Quiz and key points
# ---------------------------------------------------------------------------
_NOT_AVAILABLE = "This document is no longer available. Please upload the PDF again."


class QuizRequest(BaseModel):
    num_questions: Literal[5, 10, 15] = 5
    difficulty: Literal["easy", "medium", "hard"] = "medium"


@app.post("/documents/{document_id}/quiz")
def document_quiz(document_id: str, data: QuizRequest, learner: str = Depends(learner_id)):
    """A new multiple-choice quiz from across the whole document."""
    _authorize(document_id, learner)
    try:
        return study_tools.generate_quiz(document_id, data.num_questions, data.difficulty)
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except study_tools.StudyToolError as exc:
        raise HTTPException(status_code=502, detail=exc.message)


@app.post("/documents/{document_id}/key-points")
def document_key_points(document_id: str, refresh: bool = False, learner: str = Depends(learner_id)):
    """Revision notes by section: points, definitions, formulas, facts, keywords
    (cached after the first call; refresh=true extracts them again)."""
    _authorize(document_id, learner)
    try:
        return study_tools.cached_key_points(document_id, refresh=refresh)
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except study_tools.StudyToolError as exc:
        raise HTTPException(status_code=502, detail=exc.message)


# ---------------------------------------------------------------------------
# Study notes (the Notes tab)
# ---------------------------------------------------------------------------
NotesMode = Literal["concise", "detailed"]


class NotesRequest(BaseModel):
    mode: NotesMode = "detailed"
    refresh: bool = False


@app.post("/documents/{document_id}/notes")
def start_notes(document_id: str, data: NotesRequest, learner: str = Depends(learner_id)):
    """Start writing notes from every page, in the background (or return the
    notes already written). Poll GET .../notes?mode= for progress."""
    _authorize(document_id, learner)
    try:
        _register(document_id)
        result = study_notes.start(document_id, data.mode, refresh=data.refresh)
    except (vector_store.DocumentNotFound, study_tools.StudyToolError) as exc:
        raise _ai_errors(exc)
    if result["status"] == "running" and not result["progress"]["done"]:
        study_db.log_activity(document_id, "notes", {"mode": data.mode})
    return result


@app.get("/documents/{document_id}/notes")
def notes_status(document_id: str, mode: NotesMode = "detailed", learner: str = Depends(learner_id)):
    """Progress while notes are written: parts done, the sections so far; then the notes."""
    _authorize(document_id, learner)
    return study_notes.status(document_id, mode)


@app.post("/documents/{document_id}/notes/sections/{index}/regenerate")
def regenerate_notes_section(document_id: str, index: int, data: NotesRequest, learner: str = Depends(learner_id)):
    """Write one section again (for example one whose pages failed) and return the updated notes."""
    _authorize(document_id, learner)
    try:
        notes = study_notes.regenerate_section(document_id, data.mode, index)
    except IndexError:
        raise HTTPException(status_code=404, detail="That section doesn't exist. Generate the notes again.")
    except (vector_store.DocumentNotFound, AIError, study_tools.StudyToolError) as exc:
        raise _ai_errors(exc)
    return {"status": "done", "mode": data.mode, "error": "", "progress": None, "notes": notes}


class ExportRequest(BaseModel):
    title: str = Field(..., min_length=1, max_length=300)
    markdown: str = Field(..., min_length=1, max_length=3_000_000)


@app.post("/notes/export/docx")
def export_notes_docx(data: ExportRequest):
    """The notes (as shown, including the student's edits) as a Word document."""
    # The header must be plain ASCII: keep letters, digits and a few separators.
    name = re.sub(r"[^A-Za-z0-9_\- .]+", "", data.title).strip()[:80] or "notes"
    return Response(
        content=notes_export.to_docx(data.title, data.markdown),
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        headers={"Content-Disposition": f'attachment; filename="{name}.docx"'},
    )


@app.delete("/documents/{document_id}")
def delete_document(document_id: str, learner: str = Depends(learner_id)):
    _authorize(document_id, learner)
    # An expired document is gone from the vector store but may still have study data.
    had_study_data = study_db.has_document(document_id) or bool(study_db.list_flashcards(document_id))
    if not vector_store.delete_document(document_id) and not had_study_data:
        raise HTTPException(status_code=404, detail="Document not found.")
    _forget(document_id)
    study_db.delete_document(document_id)
    return {"deleted": document_id}


# ---------------------------------------------------------------------------
# Shared helpers for the study features
# ---------------------------------------------------------------------------
def _register(document_id: str) -> None:
    """Remember the document's name for progress tracking (documents uploaded
    before progress tracking existed are added on first use).
    Raises vector_store.DocumentNotFound."""
    info = vector_store.document_info(document_id)
    study_db.upsert_document(document_id, info.get("filename") or "document.pdf", info.get("page_count") or 0)


def _ai_errors(exc: Exception):
    """HTTP error for the exceptions the study features raise."""
    if isinstance(exc, vector_store.DocumentNotFound):
        return HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    if isinstance(exc, AIError):
        return HTTPException(status_code=exc.status_code, detail=exc.message)
    if isinstance(exc, study_tools.StudyToolError):
        return HTTPException(status_code=502, detail=exc.message)
    return None


def _check_id(document_id: str) -> None:
    if not vector_store.is_valid_document_id(document_id):
        raise HTTPException(status_code=404, detail="Document not found.")


# ---------------------------------------------------------------------------
# Flashcards
# ---------------------------------------------------------------------------
class FlashcardRequest(BaseModel):
    count: Literal[10, 20, 30] = 10


class BookmarkRequest(BaseModel):
    bookmarked: bool


class ReviewRequest(BaseModel):
    result: Literal["known", "learning"]


@app.post("/documents/{document_id}/flashcards")
def make_flashcards(document_id: str, data: FlashcardRequest, learner: str = Depends(learner_id)):
    """A new deck from the whole document (bookmarked cards from earlier decks are kept)."""
    _authorize(document_id, learner)
    try:
        _register(document_id)
        cards = flashcards.generate_flashcards(document_id, data.count)
    except (vector_store.DocumentNotFound, AIError, study_tools.StudyToolError) as exc:
        raise _ai_errors(exc)
    return {"document_id": document_id, "requested": data.count, "generated": len(cards),
            "cards": study_db.replace_flashcards(document_id, cards)}


@app.get("/documents/{document_id}/flashcards")
def document_flashcards(document_id: str, learner: str = Depends(learner_id)):
    """The stored deck (still available after the document expires)."""
    _authorize(document_id, learner)
    return {"document_id": document_id, "cards": study_db.list_flashcards(document_id)}


@app.get("/flashcards")
def all_flashcards(bookmarked: bool | None = None, document_id: str | None = None,
                   learner: str = Depends(learner_id)):
    """Cards across this learner's documents; bookmarked=true gives the revision set."""
    study_db.claim_unowned(learner)
    if document_id is not None:
        _authorize(document_id, learner)
    cards = study_db.list_flashcards(document_id, bookmarked, owner=learner)
    names = study_db.document_names(learner)
    return {"cards": [{**c, "document_name": names.get(c["document_id"], "Unknown document")} for c in cards]}


@app.patch("/flashcards/{card_id}")
def bookmark_flashcard(card_id: int, data: BookmarkRequest, learner: str = Depends(learner_id)):
    try:
        return study_db.set_bookmark(card_id, data.bookmarked, owner=learner)
    except study_db.NotFound:
        raise HTTPException(status_code=404, detail="Flashcard not found.")


@app.post("/flashcards/{card_id}/review")
def review_flashcard(card_id: int, data: ReviewRequest, learner: str = Depends(learner_id)):
    try:
        return study_db.record_review(card_id, data.result, owner=learner)
    except study_db.NotFound:
        raise HTTPException(status_code=404, detail="Flashcard not found.")


# ---------------------------------------------------------------------------
# AI Explain
# ---------------------------------------------------------------------------
class ExplainRequest(BaseModel):
    text: str = Field(..., min_length=3, max_length=4000)
    style: Literal["simple", "detailed", "examples", "steps"] = "simple"
    page: int | None = Field(default=None, ge=1, le=100000)
    question: str | None = Field(default=None, max_length=1000)
    history: list[ChatTurn] = Field(default_factory=list, max_length=20)


@app.post("/documents/{document_id}/explain")
def explain_passage(document_id: str, data: ExplainRequest, learner: str = Depends(learner_id)):
    _authorize(document_id, learner)
    text = " ".join(data.text.split())
    if len(text) < 3:
        raise HTTPException(status_code=400, detail="Select a few words of the document to explain.")
    question = (data.question or "").strip() or None
    try:
        _register(document_id)
        result = rag.explain(document_id, text, data.style, data.page, question,
                             [t.model_dump() for t in data.history])
    except (vector_store.DocumentNotFound, AIError) as exc:
        raise _ai_errors(exc)
    study_db.log_activity(document_id, "explain", {"style": data.style, "follow_up": bool(question)})
    return result


# ---------------------------------------------------------------------------
# Practice mode
# ---------------------------------------------------------------------------
class PracticeRequest(BaseModel):
    count: int = Field(default=5, ge=config.PRACTICE_MIN_QUESTIONS, le=config.PRACTICE_MAX_QUESTIONS)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    types: list[Literal["mcq", "true_false", "short"]] = Field(default=["mcq", "true_false", "short"], min_length=1, max_length=3)


class GradeRequest(BaseModel):
    reference: str = Field(..., min_length=1, max_length=500)
    answer: str = Field(..., max_length=1000)


@app.post("/documents/{document_id}/practice")
def make_practice(document_id: str, data: PracticeRequest, learner: str = Depends(learner_id)):
    _authorize(document_id, learner)
    types = list(dict.fromkeys(data.types))  # unique, in the order given
    try:
        _register(document_id)
        return practice.generate_practice(document_id, data.count, data.difficulty, types)
    except (vector_store.DocumentNotFound, AIError, study_tools.StudyToolError) as exc:
        raise _ai_errors(exc)


@app.post("/practice/grade")
def grade_answer(data: GradeRequest):
    """Grades a short answer locally (no Gemini request)."""
    return practice.grade_short_answer(data.reference, data.answer)


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------
class Attempt(BaseModel):
    question: str = Field(..., min_length=1, max_length=500)
    topic: str = Field(default="General", max_length=80)
    qtype: Literal["mcq", "true_false", "short"] = "mcq"
    correct: bool
    page: int | None = Field(default=None, ge=1, le=100000)


class SessionRequest(BaseModel):
    document_id: str
    mode: Literal["quiz", "practice"]
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    attempts: list[Attempt] = Field(..., min_length=1, max_length=100)


@app.post("/progress/sessions")
def record_session(data: SessionRequest, learner: str = Depends(learner_id)):
    """A finished quiz or practice session, with one result per answered question."""
    _authorize(data.document_id, learner)  # also works after the document expired
    try:
        _register(data.document_id)
    except vector_store.DocumentNotFound:
        pass
    attempts = [{**a.model_dump(), "topic": a.topic.strip() or "General"} for a in data.attempts]
    return study_db.record_session(data.document_id, data.mode, data.difficulty, attempts)


@app.get("/progress")
def get_progress(document_id: str | None = None, learner: str = Depends(learner_id)):
    study_db.claim_unowned(learner)
    if document_id is not None:
        _authorize(document_id, learner)
    return study_db.progress(document_id, owner=learner)
