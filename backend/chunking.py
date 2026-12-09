"""Split pages into overlapping, sentence-aligned chunks.

Chunks never cross a page boundary, so every chunk has exactly one page
number and answers can cite pages precisely. Each chunk also records the
section heading it falls under ("Chapter 3: Newton's Laws"), which is added to
the text used for searching and shown to the model with the excerpt, so a
passage that never repeats its topic's name can still be found by it.
"""
import re
from dataclasses import dataclass

import config

from pdf_processing import Page

_SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+|\n{2,}")


@dataclass
class Chunk:
    index: int   # position in the whole document, 0-based
    page: int    # 1-based page number
    text: str
    section: str = ""  # the heading this chunk falls under ("" before the first heading)

    @property
    def search_text(self) -> str:
        """The text embedded and keyword-indexed: the heading gives context."""
        return search_text(self.text, self.section)


def search_text(text: str, section: str) -> str:
    if not section or text.startswith(section):
        return text
    return f"{section}\n{text}"


_KEYWORD_HEADING = re.compile(
    r"^(?:chapter|unit|section|part|lesson|module|topic|appendix)\s+(?:\d+|[ivxlc]+|[a-z])\b", re.IGNORECASE)
_NUMBERED_HEADING = re.compile(r"^\d+(?:\.\d+){1,3}\.?\s+[A-Z]|^\d+\s+[A-Z][a-z]")


def is_heading(line: str) -> bool:
    """A chapter or section title: "Chapter 3: Forces", "2.4 Friction", "KINEMATICS".

    Deliberately strict: a sentence, a list step ("1. Measure the mass") or a
    table row must never be taken for a heading."""
    line = line.strip()
    words = line.split()
    if not 3 <= len(line) <= 90 or not 1 <= len(words) <= 12 or line[-1] in ".,;?!":
        return False
    letters = sum(c.isalpha() for c in line)
    if letters < 0.5 * len(line.replace(" ", "")):
        return False  # mostly numbers: a table row or a formula
    if _KEYWORD_HEADING.match(line) or _NUMBERED_HEADING.match(line):
        return True
    return line.isupper() and letters >= 4 and len(words) <= 8


def _sections(text: str, current: str) -> list[tuple[str, str]]:
    """Split a page's text at headings: [(heading, text under it), ...]."""
    parts: list[tuple[str, list[str]]] = [(current, [])]
    for line in text.split("\n"):
        if is_heading(line):
            parts.append((" ".join(line.split()), [line]))
        else:
            parts[-1][1].append(line)
    out = []
    for heading, body in parts:
        body_text = "\n".join(body).strip()
        if body_text:
            out.append((heading, body_text))
    return out


def split_sentences(text: str) -> list[str]:
    parts = [p.strip() for p in _SENTENCE_END.split(text)]
    return [re.sub(r"\s*\n\s*", " ", p) for p in parts if p]


def _hard_split(sentence: str, size: int) -> list[str]:
    """Break a sentence longer than `size` at word boundaries."""
    words, pieces, current = sentence.split(), [], ""
    for word in words:
        if current and len(current) + 1 + len(word) > size:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
        while len(current) > size:  # a single enormous "word"
            pieces.append(current[:size])
            current = current[size:]
    if current:
        pieces.append(current)
    return pieces


def chunk_text(text: str, size: int, overlap: int) -> list[str]:
    units: list[str] = []
    for sentence in split_sentences(text):
        units.extend(_hard_split(sentence, size) if len(sentence) > size else [sentence])

    chunks, start = [], 0
    while start < len(units):
        end, length = start, 0
        while end < len(units) and (end == start or length + 1 + len(units[end]) <= size):
            length += len(units[end]) + (1 if end > start else 0)
            end += 1
        chunks.append(" ".join(units[start:end]))
        if end >= len(units):
            break
        # Step back so the next chunk repeats about `overlap` characters.
        back, carried = end, 0
        while back - 1 > start and carried + len(units[back - 1]) <= overlap:
            back -= 1
            carried += len(units[back]) + 1
        start = back
    return chunks


def chunk_pages(
    pages: list[Page],
    size: int | None = None,
    overlap: int | None = None,
) -> list[Chunk]:
    size = size or config.CHUNK_SIZE
    overlap = config.CHUNK_OVERLAP if overlap is None else overlap
    chunks: list[Chunk] = []
    section = ""
    for page in pages:
        for section, text in _sections(page.text, section):
            for piece in chunk_text(text, size, overlap):
                chunks.append(Chunk(index=len(chunks), page=page.number, text=piece, section=section))
        # The last heading carries over to the next page.
    return chunks
