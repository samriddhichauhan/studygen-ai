import logging
import os
import threading
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

import config
import embeddings
import rag
import study_tools
import vector_store
from gemini_client import AIError
from pdf_processing import PdfProcessingError

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("studygen")

PREVIEW_CHARS = 2000


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        vector_store.delete_expired(config.DOCUMENT_TTL_HOURS)
    except Exception:
        logger.exception("Could not clean up expired documents")
    # Load the embedding model in the background so the first upload is fast.
    threading.Thread(target=embeddings.get_model, daemon=True).start()
    yield


app = FastAPI(title="StudyGen API", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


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
def upload_pdf(file: UploadFile = File(...), summarize: bool = True):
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
    if not content.lstrip()[:5] == b"%PDF-":
        raise HTTPException(status_code=400, detail="The file is not a valid PDF.")

    # The PDF is processed in memory: the user-supplied filename never touches a path.
    try:
        info, extracted = rag.ingest_pdf(content, display_name)
    except PdfProcessingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except Exception:
        logger.exception("Failed to process %r", display_name)
        raise HTTPException(status_code=500, detail="Something went wrong while processing the PDF.")

    warnings = []
    summary, summary_error = None, None
    if not extracted.has_text:
        summary_error = (
            "No readable text was found in this PDF. It may be blank or a scanned image; "
            "scanned PDFs need OCR, which StudyGen does not support yet."
        )
    else:
        if extracted.pages_without_text:
            warnings.append(
                f"{len(extracted.pages_without_text)} of {extracted.page_count} pages have no "
                f"readable text (page {_page_list(extracted.pages_without_text)}); they may be "
                "scanned images and cannot be searched."
            )
        try:
            if summarize:
                summary = rag.summarize_document(info["document_id"])
        except AIError as exc:
            # The document is indexed and chat still works once the AI is back;
            # the summary failure is reported separately, never as the summary.
            summary_error = exc.message

    full_text = extracted.full_text
    return {
        **info,
        "extracted_text": full_text[:PREVIEW_CHARS],
        "text_truncated": len(full_text) > PREVIEW_CHARS,
        "summary": summary,
        "summary_error": summary_error,
        "warnings": warnings,
    }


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
    context: str = ""


@app.post("/ask")
def ask(data: AskRequest):
    question = data.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please type a question.")

    try:
        if data.document_id:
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
def get_document(document_id: str):
    try:
        return {"document_id": document_id, **vector_store.document_info(document_id)}
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail="Document not found.")


@app.post("/documents/{document_id}/summary")
def document_summary(document_id: str):
    """Summary of the whole document (generated once, then cached)."""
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
def document_quiz(document_id: str, data: QuizRequest):
    """A new multiple-choice quiz from across the whole document."""
    try:
        return study_tools.generate_quiz(document_id, data.num_questions, data.difficulty)
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except study_tools.StudyToolError as exc:
        raise HTTPException(status_code=502, detail=exc.message)


@app.post("/documents/{document_id}/key-points")
def document_key_points(document_id: str, refresh: bool = False):
    """Revision notes by section: points, definitions, formulas, facts, keywords
    (cached after the first call; refresh=true extracts them again)."""
    try:
        return study_tools.cached_key_points(document_id, refresh=refresh)
    except vector_store.DocumentNotFound:
        raise HTTPException(status_code=404, detail=_NOT_AVAILABLE)
    except AIError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)
    except study_tools.StudyToolError as exc:
        raise HTTPException(status_code=502, detail=exc.message)


@app.delete("/documents/{document_id}")
def delete_document(document_id: str):
    if not vector_store.is_valid_document_id(document_id) or not vector_store.delete_document(document_id):
        raise HTTPException(status_code=404, detail="Document not found.")
    rag.forget_document(document_id)
    study_tools.forget_document(document_id)
    return {"deleted": document_id}
