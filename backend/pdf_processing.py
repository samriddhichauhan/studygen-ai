"""Read every page of a PDF (from memory) and collect its metadata."""
import io
import logging
import re
from dataclasses import dataclass, field

from pypdf import PdfReader
from pypdf.errors import DependencyError

import config

logger = logging.getLogger("studygen")

# A page with fewer visible characters than this is treated as having no text
# (blank, or an image-only / scanned page).
MIN_PAGE_CHARS = 20


class PdfProcessingError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


@dataclass
class Page:
    number: int  # 1-based, as shown in PDF viewers
    text: str


@dataclass
class ExtractedDocument:
    pages: list[Page]                       # only pages that contain text
    page_count: int                         # all pages, including empty ones
    pages_without_text: list[int] = field(default_factory=list)
    metadata: dict = field(default_factory=dict)

    @property
    def full_text(self) -> str:
        return "\n\n".join(p.text for p in self.pages)

    @property
    def has_text(self) -> bool:
        return bool(self.pages)

    @property
    def likely_scanned(self) -> bool:
        """True when most pages have no extractable text."""
        return self.page_count > 0 and len(self.pages_without_text) / self.page_count >= 0.5


def clean_text(text: str) -> str:
    text = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"(\w)-\n(\w)", r"\1\2", text)          # re-join hyphenated line breaks
    text = re.sub(r"[ \t\f\v]+", " ", text)                 # collapse spaces
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)                  # at most one blank line
    return text.strip()


def _metadata(reader: PdfReader) -> dict:
    meta = {}
    try:
        info = reader.metadata or {}
    except Exception:  # broken info dictionaries are common; they are optional
        info = {}
    for key in ("title", "author", "subject", "creator", "producer"):
        try:
            value = getattr(info, key, None)
        except Exception:
            value = None
        if value:
            meta[key] = str(value).strip()[:300]
    try:
        created = info.creation_date if info else None
        if created:
            meta["created"] = created.isoformat()
    except Exception:
        pass
    return meta


PASSWORD_MESSAGE = (
    "This PDF is password-protected. Remove the password (for example by printing it to a new PDF) "
    "and upload it again."
)
DAMAGED_MESSAGE = "The PDF could not be read. It may be damaged or not a real PDF; try saving it again."


def _open(content: bytes) -> PdfReader:
    """A reader for the PDF, decrypting it when it opens without a password.

    Many textbooks and handouts are encrypted only to restrict printing or
    copying: they open with an empty password and can be read normally."""
    reader = PdfReader(io.BytesIO(content))
    if reader.is_encrypted:
        try:
            ok = reader.decrypt("")
        except DependencyError:
            logger.warning("An encrypted PDF needs the 'cryptography' package to be read")
            raise PdfProcessingError(
                "This PDF is encrypted and the server can't decrypt it. Ask the administrator to "
                "install the backend requirements again (the 'cryptography' package is missing)."
            )
        except Exception as exc:
            logger.info("Could not decrypt PDF: %s", type(exc).__name__)
            raise PdfProcessingError(PASSWORD_MESSAGE)
        if not ok:  # PasswordType.NOT_DECRYPTED: a password is needed to open it
            raise PdfProcessingError(PASSWORD_MESSAGE)
    return reader


def extract_pdf(content: bytes) -> ExtractedDocument:
    try:
        reader = _open(content)
        page_count = len(reader.pages)
    except PdfProcessingError:
        raise
    except Exception as exc:  # pypdf raises many types for broken files
        logger.warning("Could not parse PDF: %s: %s", type(exc).__name__, str(exc)[:200])
        raise PdfProcessingError(DAMAGED_MESSAGE)

    if page_count == 0:
        raise PdfProcessingError("The PDF has no pages.")
    if page_count > config.MAX_PAGES:
        raise PdfProcessingError(
            f"The PDF has {page_count} pages; the limit is {config.MAX_PAGES}.", 413
        )

    pages, empty = [], []
    for index, page in enumerate(reader.pages, start=1):
        try:
            text = clean_text(page.extract_text() or "")
        except Exception as exc:  # one bad page should not sink the document
            logger.warning("Text extraction failed on page %d: %s", index, exc)
            text = ""
        if len(re.sub(r"\s", "", text)) < MIN_PAGE_CHARS:
            empty.append(index)
        else:
            pages.append(Page(number=index, text=text))

    return ExtractedDocument(
        pages=pages,
        page_count=page_count,
        pages_without_text=empty,
        metadata=_metadata(reader),
    )
