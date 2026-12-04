"""Split pages into overlapping, sentence-aligned chunks.

Chunks never cross a page boundary, so every chunk has exactly one page
number and answers can cite pages precisely.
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
    for page in pages:
        for text in chunk_text(page.text, size, overlap):
            chunks.append(Chunk(index=len(chunks), page=page.number, text=text))
    return chunks
