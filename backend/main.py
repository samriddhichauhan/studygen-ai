import io
import logging
import os

import requests
from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError

logger = logging.getLogger("studygen")

# ---------------------------------------------------------------------------
# Configuration (override with environment variables)
# ---------------------------------------------------------------------------
OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "phi")
# (connect timeout, read timeout) in seconds. Small local models on a CPU can
# take a while to answer, so the read timeout is generous.
OLLAMA_CONNECT_TIMEOUT = float(os.getenv("OLLAMA_CONNECT_TIMEOUT", "5"))
OLLAMA_READ_TIMEOUT = float(os.getenv("OLLAMA_READ_TIMEOUT", "120"))
MAX_UPLOAD_MB = int(os.getenv("MAX_UPLOAD_MB", "20"))
FRONTEND_ORIGINS = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    ).split(",")
    if origin.strip()
]

app = FastAPI(title="StudyGen API")

app.add_middleware(
    CORSMiddleware,
    allow_origins=FRONTEND_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/")
def home():
    return {"message": "StudyGen Backend Running 🚀"}


# ---------------------------------------------------------------------------
# Ollama
# ---------------------------------------------------------------------------
class OllamaError(Exception):
    """Raised when the AI model could not produce a response.

    Carries the HTTP status the API should answer with, so callers never
    mistake an error message for model output.
    """

    def __init__(self, message: str, status_code: int = 503):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def call_ollama(prompt: str) -> str:
    try:
        response = requests.post(
            f"{OLLAMA_URL}/api/generate",
            json={"model": OLLAMA_MODEL, "prompt": prompt, "stream": False},
            timeout=(OLLAMA_CONNECT_TIMEOUT, OLLAMA_READ_TIMEOUT),
        )
    except requests.exceptions.ConnectionError:
        raise OllamaError(
            "The AI service (Ollama) is not reachable. "
            "Start it with 'ollama serve' and try again.",
            503,
        )
    except requests.exceptions.Timeout:
        raise OllamaError("The AI model took too long to respond. Please try again.", 504)
    except requests.exceptions.RequestException as exc:
        logger.exception("Unexpected error calling Ollama")
        raise OllamaError(f"Could not contact the AI service: {exc}", 502)

    if response.status_code == 404:
        raise OllamaError(
            f"The AI model '{OLLAMA_MODEL}' is not installed. "
            f"Run 'ollama pull {OLLAMA_MODEL}'.",
            503,
        )
    if not response.ok:
        raise OllamaError(f"The AI service returned an error (HTTP {response.status_code}).", 502)

    try:
        data = response.json()
    except ValueError:
        raise OllamaError("The AI service sent an invalid response.", 502)

    if data.get("error"):
        raise OllamaError(f"The AI service reported an error: {data['error']}", 502)

    text = (data.get("response") or "").strip()
    if not text:
        raise OllamaError("The AI model returned an empty response. Please try again.", 502)
    return text


def generate_summary(text: str) -> str:
    prompt = f"Summarize this in simple bullet points:\n{text[:800]}"
    return call_ollama(prompt)


def ask_question(context: str, question: str) -> str:
    prompt = f"""
You are a helpful study assistant.

Context:
{context[:2000]}

Question:
{question}

Answer in simple student-friendly way.
"""
    return call_ollama(prompt)


# ---------------------------------------------------------------------------
# Upload PDF
# ---------------------------------------------------------------------------
def _display_name(filename: str | None) -> str:
    """Filename for display only; it is never used as a path."""
    name = os.path.basename((filename or "").replace("\\", "/")).strip()
    return name[:255] or "document.pdf"


@app.post("/upload-pdf")
async def upload_pdf(file: UploadFile = File(...)):
    display_name = _display_name(file.filename)

    if not display_name.lower().endswith(".pdf"):
        raise HTTPException(status_code=400, detail="Only PDF files are allowed.")

    max_bytes = MAX_UPLOAD_MB * 1024 * 1024
    content = await file.read(max_bytes + 1)
    if len(content) > max_bytes:
        raise HTTPException(
            status_code=413, detail=f"The PDF is larger than the {MAX_UPLOAD_MB} MB limit."
        )
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded file is empty.")
    if not content.lstrip()[:5] == b"%PDF-":
        raise HTTPException(status_code=400, detail="The file is not a valid PDF.")

    # The PDF is parsed from memory: nothing is written to disk, so the
    # user-supplied filename can never influence a file path.
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise HTTPException(
                status_code=400, detail="Password-protected PDFs are not supported."
            )
        text = ""
        for page in reader.pages:
            extracted = page.extract_text()
            if extracted:
                text += extracted + "\n"
    except HTTPException:
        raise
    except (PdfReadError, ValueError, KeyError) as exc:
        logger.warning("Could not parse PDF %r: %s", display_name, exc)
        raise HTTPException(status_code=400, detail="The PDF could not be read. It may be damaged.")
    except Exception:
        logger.exception("Unexpected error parsing PDF %r", display_name)
        raise HTTPException(status_code=500, detail="Something went wrong while reading the PDF.")

    summary = None
    summary_error = None
    if text.strip():
        try:
            summary = generate_summary(text)
        except OllamaError as exc:
            # The upload itself worked, so the extracted text is still returned;
            # the summary failure is reported separately, never as the summary.
            summary_error = exc.message
    else:
        summary_error = "No readable text was found in this PDF, so no summary was generated."

    return {
        "filename": display_name,
        "extracted_text": text[:2000],
        "summary": summary,
        "summary_error": summary_error,
    }


# ---------------------------------------------------------------------------
# Ask (AI chat)
# ---------------------------------------------------------------------------
class AskRequest(BaseModel):
    context: str = ""
    question: str = Field(..., max_length=2000)


@app.post("/ask")
async def ask(data: AskRequest):
    question = data.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Please type a question.")
    if not data.context.strip():
        raise HTTPException(
            status_code=400, detail="There is no PDF text to answer from. Upload a PDF first."
        )

    try:
        answer = ask_question(data.context, question)
    except OllamaError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message)

    return {"answer": answer}
