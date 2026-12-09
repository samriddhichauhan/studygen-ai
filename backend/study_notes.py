"""Study notes for the whole document: the Notes tab.

Unlike the summary and the old key points, which saw a *sample* of each
section, notes are written from every page of text:

1. Plan. The page texts are rebuilt from the stored chunks (minus their
   overlap) and grouped into consecutive parts that fit one request, breaking
   at chapter headings where possible. Bibliography pages are set aside and
   reported, never silently dropped.
2. Write. One request per part, in reading order. Each request carries the
   whole document's outline and what the previous part covered, so parts
   continue each other instead of repeating. The model returns JSON: topics
   with Markdown explanations, definitions, formulas with their variables,
   facts, takeaways and exam material. Output that can't be parsed is retried
   in two halves.
3. Check. Every statement is compared with the part's text (shared wording,
   meaning, and numbers). Statements the PDF doesn't support are not dropped
   or passed off as the PDF's: they are moved into clearly labelled
   "AI explanation" call-outs. Page references are checked against the page
   text and corrected or removed. Pages and headings that the notes barely
   cover get one fill-in request.
4. Assemble. Sections are rendered to Markdown in one consistent layout; a
   deduplicated exam-preparation section (formulas, definitions, questions,
   recurring concepts with their page counts) and a coverage report (pages
   without text, skipped pages, failed parts, weakly covered pages) are added.

Generation runs as a background job so the browser can show progress and the
sections written so far. Any section can be regenerated on its own.
"""
from __future__ import annotations

import logging
import math
import re
import threading
import time
from collections import Counter, OrderedDict
from dataclasses import dataclass, field

import numpy as np

import config
import embeddings
import vector_store
from gemini_client import AIError, call_model
from rag import _numbers, plain_math
from study_tools import StudyToolError, content_words, parse_json, support

logger = logging.getLogger("studygen")

MODES = ("concise", "detailed")
AI_LABEL = "AI explanation (not from the PDF)"


# ---------------------------------------------------------------------------
# Page texts and the plan
# ---------------------------------------------------------------------------
def _merge_overlap(previous: str, following: str, limit: int = 400) -> str:
    """Join two consecutive chunks of one page, dropping the text the second
    repeats from the first (chunks overlap by up to CHUNK_OVERLAP characters)."""
    for k in range(min(limit, len(previous), len(following)), 9, -1):
        if previous.endswith(following[:k]):
            return previous + following[k:]
    return previous + "\n" + following


def page_texts(rows: list[dict]) -> dict[int, str]:
    """{page: its full text}, rebuilt from the chunks in reading order."""
    pages: dict[int, str] = {}
    for row in rows:
        page = row["page"]
        pages[page] = _merge_overlap(pages[page], row["text"]) if page in pages else row["text"]
    return {p: _normalize(t) for p, t in pages.items()}


def _normalize(text: str) -> str:
    """PDF extraction sometimes splits decimals ("α = 0 .6"): join them so numbers can be checked."""
    return re.sub(r"(?<=\d) \.(?=\d)", ".", text)


_REFERENCE_MARKERS = re.compile(
    r"\bdoi\b|\bISBN\b|\barXiv\b|\bProceedings\b|\bJournal\b|\bvol\.|\bpp\.|https?://|\bet al\.|"
    r"\(\d{4}[a-z]?\)\.|, \d{4}\.|\[\d{1,3}\]\s+[A-Z][a-z]+ [A-Z]",
    re.I,
)
# "References [1] Jimmy Ba, ..." / "Bibliography Smith, J. (2004)..." (chunk text has no line breaks).
_REFERENCES_HEADING = re.compile(
    r"(?:^|\s)(?:References|REFERENCES|Bibliography|BIBLIOGRAPHY|Works Cited)\s+(?=\[\d{1,3}\]|\d{1,3}\.\s|[A-Z][A-Za-z'’-]+,\s)"
)


def is_bibliography(text: str, strict: bool = False) -> bool:
    """Mostly reference entries: citation markers per character."""
    if len(text) < 300:
        return False
    markers = len(_REFERENCE_MARKERS.findall(text))
    return markers >= (max(10, len(text) / 200) if strict else max(6, len(text) / 350))


def split_references(pages: dict[int, str]) -> tuple[dict[int, str], dict[int, str], list[int]]:
    """(texts to make notes from, {page: why it was left out}, pages whose end was trimmed).

    The bibliography is left out: from a "References" heading on, pages that
    are mostly references are skipped, and a page where the references start
    keeps the text before them (a conclusion often shares that page). Pages
    after the references that are not references (appendices) are kept."""
    texts, skipped, trimmed = {}, {}, []
    in_references = False
    for page in sorted(pages):
        text = pages[page]
        heading = _REFERENCES_HEADING.search(text)
        if heading and is_bibliography(text[heading.start():]):
            in_references = True
            body = text[:heading.start()].strip()
            if len(body) >= 200:
                texts[page] = body
                trimmed.append(page)
            else:
                skipped[page] = "a list of references"
        elif (in_references and is_bibliography(text)) or is_bibliography(text, strict=True):
            skipped[page] = "a list of references"
        else:
            in_references = False
            texts[page] = text
    if not texts:  # nothing but references: make notes from them anyway
        return dict(pages), {}, []
    return texts, skipped, trimmed


_TOP_HEADING = re.compile(r"^(?:chapter|unit|part|lesson|module)\s+\S+|^\d{1,2}\s+[A-Z]", re.I)


@dataclass
class Part:
    index: int
    pages: list[int]
    texts: dict[int, str]
    headings: list[tuple[str, int]] = field(default_factory=list)  # (heading, first page) inside this part
    chunks: list[tuple[int, str]] = field(default_factory=list)    # (page, text) of its chunks, for coverage checks

    @property
    def first(self) -> int:
        return self.pages[0]

    @property
    def last(self) -> int:
        return self.pages[-1]

    @property
    def chars(self) -> int:
        return sum(len(t) for t in self.texts.values())

    def source(self) -> str:
        return "\n\n".join(f"[Page {p}]\n{self.texts[p]}" for p in self.pages)


@dataclass
class Plan:
    parts: list[Part]
    pages: dict[int, str]
    headings: list[tuple[str, int]]       # whole document outline
    skipped: dict[int, str]               # page -> why it was not used for notes
    trimmed: list[int]                    # pages whose references at the end were left out
    without_text: list[int]
    page_count: int
    rows: list[dict]


def _headings(rows: list[dict]) -> list[tuple[str, int]]:
    seen, out = set(), []
    for row in rows:
        heading = (row.get("section") or "").strip()
        if heading and heading.lower() not in seen:
            seen.add(heading.lower())
            out.append((heading, row["page"]))
    return out


def part_budget(total_chars: int, mode: str) -> int:
    budget = config.NOTES_DETAILED_PART_CHARS if mode == "detailed" else config.NOTES_CONCISE_PART_CHARS
    return max(budget, math.ceil(total_chars / max(1, config.NOTES_MAX_PARTS)))


def make_plan(document_id: str, mode: str) -> Plan:
    """Raises vector_store.DocumentNotFound and StudyToolError."""
    info = vector_store.document_info(document_id)
    rows = vector_store.all_chunks(document_id)
    if not rows:
        raise StudyToolError("This document has no text to make notes from.")
    pages = page_texts(rows)
    headings = _headings(rows)
    without = [int(p) for p in str(info.get("pages_without_text") or "").split(",") if p.strip().isdigit()]

    texts, skipped, trimmed = split_references(pages)
    pages = {**pages, **texts}  # trimmed pages: without their references
    usable = _usable_rows(rows, texts, trimmed)
    budget = part_budget(sum(len(r["text"]) for r in usable), mode)

    # Parts end where a section ends, not where a page ends: a section that
    # runs onto the next page stays in one request, so no part starts in the
    # middle of a topic it knows nothing about. A page can then be shared by
    # two parts. Sections longer than a part are split, at page breaks where possible.
    units: list[tuple[bool, list[dict]]] = []   # (starts a chapter, rows)
    for segment in _segments(usable):
        top = bool(segment[0]["section"]) and bool(_TOP_HEADING.match(segment[0]["section"]))
        for i, piece in enumerate(_split(segment, budget)):
            units.append((top and i == 0, piece))
    groups: list[list[dict]] = [[]]
    size = 0
    for top, piece in units:
        length = sum(len(r["text"]) for r in piece)
        if groups[-1] and (size + length > budget or (top and size >= 0.6 * budget)):
            groups.append([])
            size = 0
        groups[-1].extend(piece)
        size += length

    first_row = {}
    for row in usable:
        first_row.setdefault((row["section"] or "").lower(), row["chunk_index"])
    parts = []
    for i, group in enumerate(groups):
        part_texts = page_texts(group)
        part = Part(i, sorted(part_texts), part_texts)
        indexes = {r["chunk_index"] for r in group}
        part.headings = [(h, p) for h, p in headings if first_row.get(h.lower()) in indexes]
        part.chunks = [(r["page"], r["text"]) for r in group]
        parts.append(part)
    return Plan(parts, pages, headings, skipped, trimmed, without, int(info.get("page_count") or max(pages)), rows)


def _usable_rows(rows: list[dict], texts: dict[int, str], trimmed: list[int]) -> list[dict]:
    """The chunks notes are made from: none from skipped pages, and on a page
    where the references start, only the text before them."""
    out = []
    for row in rows:
        page = row["page"]
        if page not in texts:
            continue
        text = _normalize(row["text"])
        if page in trimmed:
            heading = _REFERENCES_HEADING.search(text)
            if heading and is_bibliography(text[heading.start():]):
                text = text[:heading.start()].strip()
            elif text[:60] not in texts[page]:
                continue  # after the references heading
            if not text:
                continue
        out.append({**row, "text": text, "section": row.get("section") or ""})
    return out


def _segments(rows: list[dict]) -> list[list[dict]]:
    """Consecutive chunks under the same heading."""
    segments: list[list[dict]] = []
    for row in rows:
        if segments and segments[-1][-1]["section"] == row["section"]:
            segments[-1].append(row)
        else:
            segments.append([row])
    return segments


def _split(segment: list[dict], budget: int) -> list[list[dict]]:
    """A section longer than a part, in pieces that fit, cut at page breaks where possible."""
    if sum(len(r["text"]) for r in segment) <= budget:
        return [segment]
    pieces: list[list[dict]] = [[]]
    size = 0
    for row in segment:
        length = len(row["text"])
        if pieces[-1] and size + length > budget:
            # Step back to the last page break in the piece if that keeps it reasonably full.
            current = pieces[-1]
            cut = next((k for k in range(len(current) - 1, 0, -1) if current[k]["page"] != current[k - 1]["page"]), 0)
            if cut and sum(len(r["text"]) for r in current[:cut]) >= 0.6 * budget:
                pieces[-1], carry = current[:cut], current[cut:]
            else:
                carry = []
            pieces.append(carry)
            size = sum(len(r["text"]) for r in carry)
        pieces[-1].append(row)
        size += length
    return [p for p in pieces if p]


# ---------------------------------------------------------------------------
# Prompts
# ---------------------------------------------------------------------------
_SHAPE = """{
  "title": "a short title naming the main topics of THIS part (not the document's title)",
  "overview": "2 to 4 sentences: what this part covers and why it matters",
  "topics": [
    {
      "heading": "topic heading (use the document's own headings, in order)",
      "pages": [first page, last page],
      "content": "Markdown notes for this topic (see rules)",
      "added_explanation": "optional: your own extra explanation, analogy or real-world example that is NOT in the text, or empty",
      "takeaways": ["key takeaway", "..."]
    }
  ],
  "definitions": [{"term": "a term the text defines or explains", "definition": "its meaning, from the text", "page": 0}],
  "formulas": [{"formula": "the formula as plain text", "meaning": "what it calculates or states", "variables": [{"symbol": "x", "meaning": "what x stands for"}], "page": 0}],
  "facts": [{"text": "an important fact, name, date or number from the text", "page": 0}],
  "keywords": ["important terms and names that appear in the text"],
  "short_answer_points": [{"text": "a one- or two-sentence revision point a student could write in a short answer", "page": 0}],
  "long_answer_questions": [{"question": "an essay-style question this text can answer", "answer": "a full model answer of several sentences, from the text", "pages": [0]}],
  "exam_questions": [{"question": "a practice question", "answer": "its answer, from the text", "page": 0}],
  "common_mistakes": ["a misunderstanding or confusion students commonly have about this material, and the correct idea"]
}"""

_RULES_COMMON = (
    "- Use ONLY the source text for the notes. Never add facts, numbers, names, dates or formulas the text does "
    "not contain. If you want to add a helpful explanation, analogy or example of your own, put it ONLY in that "
    'topic\'s "added_explanation" field; it will be labelled as yours.\n'
    "- The source text is split by page markers like [Page 7]. After every important statement in \"content\", "
    "add the page it comes from, written exactly like (p. 7) or (pp. 7–8).\n"
    "- In \"content\" use Markdown: short paragraphs, \"- \" bullets, \"1. \" numbered steps, **bold** for key "
    "terms, and Markdown tables (| a | b |). Do not use # headings inside \"content\". "
    "Write formulas as plain text, like E = m * c^2 or sqrt(d_k), never LaTeX or $ signs.\n"
    "- Reproduce a table from the source as a Markdown table ONLY when you can read its rows and columns "
    "reliably. PDF text often runs table cells together; when you cannot tell which value belongs to which row and "
    "column, do not guess: state the table's main findings in sentences and refer to it (for example \"Table 3, "
    "p. 9\"). When the text compares things (methods, models, types, advantages and disadvantages), add a "
    "comparison table built from what the text says.\n"
    "- For figures, describe what the figure shows using the text's caption and explanation.\n"
    "- For every formula, list every variable and what it stands for.\n"
    "- Skip page furniture: page numbers, running headers, copyright and licence notices.\n"
    "- Leave a list empty when the text has nothing for it (many texts have no formulas).\n"
    "- \"common_mistakes\" may use your teaching experience; everything else must come from the text.\n"
)

_RULES = {
    "detailed": (
        "You are an experienced teacher writing DETAILED study notes that a student can learn from without "
        "opening the original. Students will prepare for exams from these notes.\n"
        "Rules:\n"
        "- Cover EVERY topic, concept, definition, explanation, example, formula, table, figure, result and "
        "important number in the source text, in the order they appear, from the first page to the last. Later "
        "pages matter as much as earlier ones. Do not summarise: keep the detail, and explain it in clear, "
        "simple language.\n"
        "- Make one topic per section or subsection of the text. Explain complex ideas step by step (numbered "
        "steps). Keep the text's own examples and applications.\n"
        "- Give each topic 1 to 3 takeaways.\n"
        "- Give 3 to 8 short_answer_points, 1 or 2 long_answer_questions, 3 to 6 exam_questions and 2 to 4 "
        "common_mistakes for this part.\n"
    ),
    "concise": (
        "You are an experienced teacher writing CONCISE revision notes for a student revising before an exam.\n"
        "Rules:\n"
        "- Cover every topic of the source text, in order, from the first page to the last, but keep each topic "
        "to its essentials: 3 to 8 tight bullet points with the key facts, terms, numbers and formulas. Keep "
        "every definition and formula.\n"
        "- Give each topic 1 takeaway.\n"
        "- Give 2 to 5 short_answer_points, at most 1 long_answer_question, 2 to 4 exam_questions and 1 to 3 "
        "common_mistakes for this part.\n"
    ),
}


def _outline(plan: Plan, limit: int = 60) -> str:
    lines = [f"- {h} (p. {p})" for h, p in plan.headings[:limit]]
    if len(plan.headings) > limit:
        lines.append(f"- ... and {len(plan.headings) - limit} more headings")
    return "\n".join(lines)


def notes_prompt(part: Part, plan: Plan, mode: str, filename: str, previous: dict | None) -> str:
    pages = _page_range(part.first, part.last)
    context = []
    if plan.headings:
        context.append(f"Outline of the whole document (for context only):\n{_outline(plan)}")
    if previous and previous.get("topics"):
        covered = "; ".join(previous["topics"][:12])
        context.append(
            f'The previous part ("{previous.get("title", "")}") already covered: {covered}. '
            "This part's first page may continue that part's last topic mid-way: write full notes for the continued "
            'material too, under the same heading followed by " (continued)". Do not repeat what the previous '
            "part's pages said."
        )
    return (
        f"{_RULES[mode]}{_RULES_COMMON}\n"
        f'You are writing the notes for part {part.index + 1} of {len(plan.parts)} of "{filename}" ({pages}).\n'
        + ("\n\n".join(context) + "\n\n" if context else "")
        + f"Reply with JSON only, in exactly this shape:\n{_SHAPE}\n\n"
        f"Source text ({pages}):\n{part.source()}"
    )


def fill_in_prompt(part: Part, mode: str, filename: str, passages: list[tuple[int, str]], headings: list[str],
                   covered: list[str]) -> str:
    missing = "".join(f"\n- {h}" for h in headings)
    text = "\n\n".join(f"[Page {p}]\n{t}" for p, t in passages)
    return (
        f"{_RULES[mode]}{_RULES_COMMON}\n"
        f'Notes for {_page_range(part.first, part.last)} of "{filename}" were written, but they missed material '
        f"from the passages below. Write notes ONLY for what these passages contain that the existing topics do not "
        f"already cover. Existing topics: {'; '.join(covered) or 'none'}."
        + (f"\nHeadings that were not covered:{missing}" if headings else "")
        + "\nGive only topics (plus any definitions, formulas and facts they contain); leave the exam lists empty.\n"
        f"Reply with JSON only, in exactly this shape:\n{_SHAPE}\n\n"
        f"Source text:\n{text}"
    )


# ---------------------------------------------------------------------------
# Checking the model's notes against the text
# ---------------------------------------------------------------------------
_CITE = re.compile(
    r"\s*\((?:see\s+)?(?:pp?\.|pages?)\s*(\d+(?:\s*(?:[-–,;]|and)\s*(?:(?:pp?\.|pages?)\s*)?\d+)*)\)", re.I)
_NUMBER_IN_TEXT = re.compile(r"(?<![\w.])\d+(?:[.,]\d+)*(?![\w])")


def _page_range(first: int, last: int) -> str:
    return f"page {first}" if first == last else f"pages {first}–{last}"


def cite(pages) -> str:
    pages = sorted({int(p) for p in pages})
    if not pages:
        return ""
    if len(pages) == 1:
        return f"(p. {pages[0]})"
    if pages[-1] - pages[0] == len(pages) - 1:
        return f"(pp. {pages[0]}–{pages[-1]})"
    return "(pp. " + ", ".join(map(str, pages)) + ")"


def _cited(text: str) -> list[int]:
    pages = []
    for match in _CITE.finditer(text):
        numbers = [int(n) for n in re.findall(r"\d+", match.group(1))]
        if re.search(r"[-–]", match.group(1)) and len(numbers) == 2 and 0 <= numbers[1] - numbers[0] <= 30:
            numbers = list(range(numbers[0], numbers[1] + 1))
        pages.extend(numbers)
    return pages


def _plain(text: str) -> str:
    """Text without Markdown markers and page citations, for checking."""
    text = _CITE.sub("", text)
    text = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", text)
    return re.sub(r"[*_`|>#]", " ", text)


def _as_text(value) -> str:
    return re.sub(r"[ \t]+", " ", str(value)).strip() if isinstance(value, (str, int, float)) else ""


def _as_list(value) -> list:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def _math_numbers(text: str) -> str:
    """Write powers and minus signs the way PDF text extraction flattens them
    ("10^19" -> "1019", "10^-9" / "10−9" -> "10-9"), so numbers can be compared."""
    return re.sub(r"(?<=\d)\s*\^\s*\(?(-?\d+)\)?", r"\1", text.replace("−", "-").replace("·", " "))


TABLE_LABEL = "check the values against the table"


def _flattened_table_numbers(text: str) -> set[str]:
    """Numbers from stretches of a page that are mostly numbers: a table whose
    rows and columns PDF extraction ran together into one line."""
    tokens = text.split()
    found: set[str] = set()
    window = 24
    for start in range(0, max(1, len(tokens) - window + 1), window // 2):
        chunk = tokens[start:start + window]
        numeric = [t for t in chunk if re.fullmatch(r"[(]?[-+]?\d[\d.,]*[)%]?[KkMm]?", t)]
        if len(chunk) >= 12 and len(numeric) / len(chunk) >= 0.45:
            found |= {n for n in _numbers(" ".join(numeric)) if len(n) > 1}
    return found


class Checker:
    """Grounding and page checks for one part."""

    def __init__(self, part: Part, rows: list[dict]):
        self.part = part
        self.page_words = {p: content_words(t) for p, t in part.texts.items()}
        self.words = set().union(*self.page_words.values()) if self.page_words else set()
        self.text = "\n".join(part.texts[p] for p in part.pages)
        self.numbers = _numbers(_math_numbers(self.text))
        self.lower = self.text.lower()
        self.alnum = re.sub(r"[^a-z0-9]", "", self.lower)
        own = [r for r in rows if r["page"] in part.texts]
        self.vectors = np.array([r["embedding"] for r in own], dtype=float) if own else np.zeros((0, 1))
        self._similarity: dict[str, float] = {}
        self.table_numbers = {page: _flattened_table_numbers(text) for page, text in part.texts.items()}
        self.tables_checked = 0
        self.corrected = 0
        self.marked = 0

    def prepare(self, claims: list[str]) -> None:
        """Embed every claim of the part in one batch (the model runs locally)."""
        todo = [c for c in dict.fromkeys(claims) if c and c not in self._similarity]
        if not todo or not len(self.vectors):
            return
        sims = np.array(embeddings.embed_texts(todo), dtype=float) @ self.vectors.T
        for claim, row in zip(todo, sims):
            self._similarity[claim] = float(row.max())

    def similarity(self, claim: str) -> float:
        if claim not in self._similarity:
            self.prepare([claim])
        return self._similarity.get(claim, 0.0)

    def grounded(self, text: str) -> bool:
        claim = _plain(text)
        words = content_words(claim)
        if len(words) < 3:
            return True  # too short to judge ("Advantages:", a table divider)
        if _numbers(_math_numbers(claim)) - self.numbers - {str(p) for p in self.part.pages}:
            return False  # a number the text doesn't contain
        wording = support(claim, self.words)
        return wording >= 0.5 or (wording >= 0.3 and self.similarity(claim) >= 0.45)

    def scores(self, text: str) -> dict[int, float]:
        words = content_words(_plain(text))
        return {p: (len(words & w) / len(words) if words else 0.0) for p, w in self.page_words.items()}

    def table_check(self, text: str) -> str:
        """Label a statement that quotes several values from a table whose layout
        the PDF text lost: which value belongs to which row can't be checked."""
        values = {n for n in _numbers(_math_numbers(_plain(text))) if len(n) > 1}
        for page in self.part.pages:
            if len(values & self.table_numbers[page]) >= 3:
                self.tables_checked += 1
                return f"{text} *({TABLE_LABEL} on p. {page})*"
        return text

    def best_pages(self, text: str, prefer=None) -> list[int]:
        """The page sharing most of the text's words; a page in `prefer` (the
        topic's own pages) wins unless another page is clearly better."""
        scores = self.scores(text)
        best = max(scores.values(), default=0.0)
        if best < 0.35:
            return []
        if prefer:
            near = [p for p in self.part.pages if p in prefer and scores[p] >= max(0.35, best - 0.1)]
            if near:
                return [max(near, key=lambda p: scores[p])]
        return [p for p in self.part.pages if scores[p] == best][:1]

    def fix_citations(self, text: str, prefer=None) -> str:
        """Keep cited pages that support the statement; otherwise cite the page that does, or none."""
        cited = _cited(text)
        body = _CITE.sub("", text).rstrip()
        words = content_words(_plain(body))
        if len(words) < 3:
            return text if cited and all(p in self.part.texts for p in cited) else body
        scores = self.scores(body)
        best = max(scores.values(), default=0.0)
        # A paraphrase shares fewer words: a cited page close to the best one is kept.
        valid = [p for p in dict.fromkeys(cited) if p in scores and (scores[p] >= 0.3 or scores[p] >= 0.75 * best > 0)]
        if cited and len(valid) == len(set(cited)):
            return f"{body} {cite(valid)}"
        pages = valid or self.best_pages(body, prefer)
        if cited or pages:
            self.corrected += bool(cited) and set(pages) != set(cited)
        return f"{body} {cite(pages)}" if pages else body

    def page_for(self, text: str, page) -> int | None:
        """The given page if it supports the text, else the page that does."""
        try:
            page = int(page)
        except (TypeError, ValueError):
            page = None
        if page in self.page_words and support(text, self.page_words[page]) >= 0.3:
            return page
        best = self.best_pages(text)
        if page and best and best[0] != page:
            self.corrected += 1
        return best[0] if best else (page if page in self.page_words else None)

    def formula_found(self, formula: str) -> int | None:
        """Page whose text contains the formula, judged on its letters and digits
        (PDF extraction loses spacing, sub/superscripts and symbols)."""
        tokens = [t for t in re.findall(r"[a-z0-9]+", formula.lower())
                  if t not in ("sqrt", "sum", "exp", "log", "ln", "frac", "times", "cdot", "max", "min")]
        if not tokens:
            return None
        key = "".join(tokens)
        for page in self.part.pages:
            alnum = re.sub(r"[^a-z0-9]", "", self.part.texts[page].lower())
            if key in alnum:
                return page
        # Extraction scatters and reorders formulas (superscripts before
        # subscripts, fractions over several lines): all of its symbols must
        # still be close together on one page. Single letters alone prove
        # nothing ("E = m * c^2": every page has an e, an m and a c), so the
        # formula also needs a name of 2+ letters to anchor it.
        names = sorted({t for t in tokens if len(t) > 1 and not t.isdigit()}, key=len, reverse=True)
        if not names:
            return None
        span = len(key) + 30
        for page in self.part.pages:
            alnum = re.sub(r"[^a-z0-9]", "", self.part.texts[page].lower())
            for match in re.finditer(re.escape(names[0]), alnum):
                window = alnum[max(0, match.start() - span):match.end() + span]
                if all(t in window for t in tokens):
                    return page
        return None


_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[A-Z(\"'])")
_TABLE_DIVIDER = re.compile(r"^\s*\|?\s*:?-{2,}")


def check_content(markdown: str, checker: Checker, prefer=None) -> tuple[str, list[str]]:
    """(content with checked citations, unsupported statements taken out of it)."""
    out, removed = [], []
    for line in plain_math(markdown).replace("\r", "").split("\n"):
        stripped = line.strip()
        if not stripped or _TABLE_DIVIDER.match(stripped):
            out.append(line)
            continue
        if stripped.startswith("|"):
            # Table rows stay in their table (moving one out would break it); a row
            # with numbers the PDF text doesn't contain is marked for checking.
            numbers = _numbers(_math_numbers(_plain(stripped))) - checker.numbers
            if numbers and any(len(n) > 1 for n in numbers):
                checker.marked += 1
                line = re.sub(r"^(\s*\|?\s*)([^|]*?)(\s*\|)", r"\1\2 *(unverified: numbers not found in the PDF text)*\3",
                              line, count=1)
            out.append(line)
            continue
        is_item = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", line)
        if is_item:
            if checker.grounded(stripped):
                out.append(checker.table_check(checker.fix_citations(line, prefer)))
            else:
                checker.marked += 1
                removed.append(_CITE.sub("", re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", stripped)).strip())
            continue
        # A paragraph: check it sentence by sentence.
        kept = []
        for sentence in _SENTENCE_SPLIT.split(stripped):
            if checker.grounded(sentence):
                kept.append(checker.table_check(checker.fix_citations(sentence, prefer)))
            else:
                checker.marked += 1
                removed.append(_CITE.sub("", sentence).strip())
        if kept:
            out.append(" ".join(kept))
    out = _flag_numeric_tables(out, checker, prefer)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()
    return text, [r for r in removed if r]


CHECK_LABEL = "Check against the PDF"
_NUMERIC_CELL = re.compile(r"^[\s(]*[-+]?\d[\d.,]*\s*(?:[%KkMm×x]|\*?\s*10\^?-?\d+)?[)\s]*$")


def _flag_numeric_tables(lines: list[str], checker: Checker, prefer) -> list[str]:
    """After a table that is mostly numbers, add a note to check it against the
    PDF: such tables are rebuilt from text that has lost the table's layout, so
    a value can end up in the wrong row even when every number is in the PDF."""
    out: list[str] = []
    table: list[str] = []

    def flush():
        if not table:
            return
        out.extend(table)
        body = [r for r in table[2:] if r.strip().startswith("|")]
        cells = [c.strip() for r in body for c in r.strip().strip("|").split("|")]
        cells = [c for c in cells if c not in ("", "-", "–", "—", "n/a")]  # empty cells say nothing either way
        numeric = sum(1 for c in cells if _NUMERIC_CELL.match(c))
        if cells and numeric / len(cells) >= 0.4 and len(body) >= 3:
            pages = (sorted({p for r in table for p in _cited(r)}) or checker.best_pages(" ".join(table), prefer)
                     or sorted(prefer or [])[:1] or checker.part.pages[:1])
            where = f" on {cite(pages)[1:-1]}" if pages else ""
            out.extend(["", f"> **{CHECK_LABEL}:** this table was rebuilt from the PDF's text, which loses the table "
                        f"layout. Check the values against the original table{where} before relying on them."])
        table.clear()

    for line in lines:
        if line.strip().startswith("|"):
            table.append(line)
        else:
            flush()
            out.append(line)
    flush()
    return out


def _claims(data: dict) -> list[str]:
    """Every statement in a part's JSON, to embed in one batch."""
    claims = []
    for topic in _as_list(data.get("topics")):
        if isinstance(topic, dict):
            for line in _as_text(topic.get("content")).split("\n"):
                claims += [_plain(s) for s in _SENTENCE_SPLIT.split(line.strip()) if s]
            claims += [_plain(_as_text(t)) for t in _as_list(topic.get("takeaways"))]
    for key, field_name in (("facts", "text"), ("short_answer_points", "text"), ("definitions", "definition"),
                            ("exam_questions", "answer"), ("long_answer_questions", "answer")):
        for item in _as_list(data.get(key)):
            if isinstance(item, dict):
                claims.append(_plain(_as_text(item.get(field_name))))
    return [c for c in claims if len(content_words(c)) >= 3]


def _page_numbers(value) -> list[int]:
    return [int(p) for p in _as_list(value) if isinstance(p, int) or (isinstance(p, str) and p.strip().isdigit())]


def _text_of(item, *keys) -> str:
    if isinstance(item, dict):
        for key in keys:
            if item.get(key):
                return _as_text(item[key])
        return ""
    return _as_text(item)


def clean_part(part: Part, data: dict, checker: Checker) -> dict:
    """The model's JSON for one part, checked: the section's structured notes."""
    checker.prepare(_claims(data))
    topics = []
    for raw in _as_list(data.get("topics")):
        if not isinstance(raw, dict):
            continue
        heading = re.sub(r"^#+\s*", "", _as_text(raw.get("heading"))).strip(" :")[:120]
        content_raw = raw.get("content")
        if isinstance(content_raw, list):  # bullets as a list instead of Markdown
            content_raw = "\n".join(f"- {_as_text(c)}" for c in content_raw)
        claimed = [p for p in _page_numbers(raw.get("pages")) if p in part.texts]
        prefer = set(range(min(claimed), max(claimed) + 1)) if claimed else None
        content, removed = check_content(content_raw if isinstance(content_raw, str) else _as_text(content_raw),
                                         checker, prefer)
        added = [s for s in [_as_text(raw.get("added_explanation"))] if len(s) > 3]
        added = [plain_math(_CITE.sub("", s)) for s in added + removed]
        takeaways, ai_takeaways = [], []
        for t in _as_list(raw.get("takeaways"))[:4]:
            t = _as_text(t)
            if len(t) < 4:
                continue
            if checker.grounded(t):
                takeaways.append(checker.fix_citations(t, prefer))
            else:
                checker.marked += 1
                ai_takeaways.append(_CITE.sub("", t))
        if not (heading or content):
            continue
        pages = claimed or [p for p in _cited(content) if p in part.texts] or [part.first]
        topics.append({
            "heading": heading or "Notes",
            "pages": [min(pages), max(pages)],
            "content": content,
            "ai": added + ai_takeaways,
            "takeaways": takeaways,
        })
    topics.sort(key=lambda t: t["pages"][0])  # reading order (fill-in topics slot in)

    definitions = []
    for raw in _as_list(data.get("definitions"))[:30]:
        term, meaning = _text_of(raw, "term"), _text_of(raw, "definition", "meaning")
        if not term or not meaning or len(term) > 100:
            continue
        core = re.sub(r"\s*\([^)]*\)", "", term).strip().lower()  # "Feed-Forward Network (FFN)"
        in_text = term.lower() in checker.lower or (len(core) > 2 and core in checker.lower)
        ok = in_text and checker.grounded(f"{term} {meaning}") and support(meaning, checker.words) >= 0.4
        checker.marked += not ok
        definitions.append({"term": term, "definition": plain_math(meaning), "ai": not ok,
                            "page": checker.page_for(f"{term} {meaning}", raw.get("page") if isinstance(raw, dict) else None)})

    formulas = []
    for raw in _as_list(data.get("formulas"))[:20]:
        formula = plain_math(_text_of(raw, "formula", "equation"))
        if not formula or len(formula) > 200:
            continue
        found = checker.formula_found(formula)
        variables = []
        for v in _as_list(raw.get("variables") if isinstance(raw, dict) else None)[:15]:
            symbol, meaning = _text_of(v, "symbol", "variable"), _text_of(v, "meaning", "description")
            if symbol and meaning:
                ok = support(meaning, checker.words) >= 0.5 or checker.grounded(meaning)
                variables.append({"symbol": plain_math(symbol), "meaning": meaning, "ai": not ok})
        meaning = _text_of(raw, "meaning", "description")
        checker.marked += found is None
        formulas.append({
            "formula": formula,
            "meaning": meaning,
            "variables": variables,
            "ai": found is None,
            "page": found or checker.page_for(f"{formula} {meaning}", raw.get("page") if isinstance(raw, dict) else None),
        })

    def checked_items(key, text_keys, limit):
        out = []
        for raw in _as_list(data.get(key))[:limit]:
            text = _text_of(raw, *text_keys)
            if len(text) < 4:
                continue
            ok = checker.grounded(text)
            checker.marked += not ok
            out.append({"text": _CITE.sub("", text).strip(), "ai": not ok,
                        "page": checker.page_for(text, raw.get("page") if isinstance(raw, dict) else None)})
        return out

    facts = checked_items("facts", ("text", "fact"), 20)
    short_points = checked_items("short_answer_points", ("text", "point"), 12)

    questions = []
    for raw in _as_list(data.get("exam_questions"))[:10]:
        question, answer = _text_of(raw, "question"), _text_of(raw, "answer")
        if len(question) < 8 or len(answer) < 2:
            continue
        ok = checker.grounded(answer) or support(f"{question} {answer}", checker.words) >= 0.5
        checker.marked += not ok
        questions.append({"question": question, "answer": _CITE.sub("", answer).strip(), "ai": not ok,
                          "page": checker.page_for(f"{question} {answer}", raw.get("page") if isinstance(raw, dict) else None)})

    long_answers = []
    for raw in _as_list(data.get("long_answer_questions"))[:3]:
        question, answer = _text_of(raw, "question"), _as_text(raw.get("answer")) if isinstance(raw, dict) else ""
        if len(question) < 8 or len(answer) < 20:
            continue
        content, removed = check_content(answer, checker)
        pages = [p for p in _page_numbers(raw.get("pages")) if p in part.texts] or [p for p in _cited(content) if p in part.texts]
        long_answers.append({"question": question, "answer": content, "ai": removed, "pages": sorted(set(pages))})

    mistakes = [_CITE.sub("", _as_text(m)).strip() for m in _as_list(data.get("common_mistakes"))[:6]]
    keywords = [k for k in (_as_text(k) for k in _as_list(data.get("keywords"))[:20]) if 2 < len(k) <= 60]

    title = re.sub(r"^#+\s*", "", _as_text(data.get("title"))).strip(" :")[:120]
    title = re.sub(r"\s*\((?:pages?|pp?\.)\s*[\d\s,–-]+\)\s*$", "", title, flags=re.I)  # "(Pages 1-4)"
    if not title or title.lower() in ("title", "notes", "summary"):
        title = part.headings[0][0] if part.headings else _page_range(part.first, part.last).capitalize()
    overview, overview_ai = check_content(_as_text(data.get("overview")), checker)
    overview = _CITE.sub("", overview).strip()
    return {
        "title": title,
        "overview": overview,
        "overview_ai": overview_ai,
        "topics": topics,
        "definitions": definitions,
        "formulas": formulas,
        "facts": facts,
        "keywords": keywords,
        "exam": {
            "short_answer_points": short_points,
            "long_answer_questions": long_answers,
            "questions": questions,
            "common_mistakes": [m for m in mistakes if len(m) > 8],
        },
    }


def merge_fill_in(section: dict, extra: dict) -> None:
    """Add the topics (and items) of a fill-in request to a section."""
    for topic in extra["topics"]:
        words = content_words(re.sub(r"^[\d.]+\s+|\(continued\)", "", topic["heading"], flags=re.I))
        same = next((t for t in section["topics"] if words and len(words & content_words(t["heading"])) / len(words) >= 0.6), None)
        if same is None:
            section["topics"].append(topic)
            continue
        # More about a topic that is already there: add it to that topic.
        same["content"] = f"{same['content']}\n\n{topic['content']}".strip()
        same["ai"] += topic["ai"]
        same["takeaways"] += topic["takeaways"]
        same["pages"] = [min(same["pages"][0], topic["pages"][0]), max(same["pages"][1], topic["pages"][1])]
    section["topics"].sort(key=lambda t: t["pages"][0])
    for key in ("definitions", "formulas", "facts", "keywords"):
        section[key] += extra[key]


# ---------------------------------------------------------------------------
# Coverage
# ---------------------------------------------------------------------------
def _section_words(section: dict) -> set[str]:
    parts = [section["title"], section["overview"], " ".join(section["overview_ai"])]
    for t in section["topics"]:
        parts += [t["heading"], t["content"], " ".join(t["takeaways"])]
    parts += [f"{d['term']} {d['definition']}" for d in section["definitions"]]
    parts += [f"{f['formula']} {f['meaning']}" for f in section["formulas"]]
    parts += [f["text"] for f in section["facts"]]
    return content_words(" ".join(parts))


# Share of a passage's distinctive words the notes must use for it to count as covered.
# Measured per chunk (~800 characters), so one skipped paragraph on an otherwise
# well-covered page is still noticed.
COVERAGE_MIN = {"detailed": 0.3, "concise": 0.15}


def _real_heading(heading: str) -> bool:
    """A section title rather than a table header or label picked up as one ("EN-DE EN-FR")."""
    words = re.findall(r"[A-Za-z]{4,}", heading)
    return bool(re.match(r"^(?:chapter|unit|part|section|lesson|module|\d)", heading, re.I) and words) or len(words) >= 2


def _distinctive(text: str) -> set[str]:
    return {w for w in content_words(text) if not w.isdigit() and len(w) > 3}


def coverage(part: Part, section: dict, mode: str) -> tuple[dict[int, float], list[tuple[int, str]], list[str]]:
    """({page: share of its words the notes use}, passages the notes barely use, headings they never mention)."""
    words = _section_words(section)
    shares = {}
    for page in part.pages:
        page_words = _distinctive(part.texts[page])
        if len(page_words) >= 25:  # not a figure, a title page or a short closing page
            shares[page] = round(len(page_words & words) / len(page_words), 2)
    weak = []
    for page, text in part.chunks:
        chunk_words = _distinctive(text)
        if len(chunk_words) >= 15 and len(chunk_words & words) / len(chunk_words) < COVERAGE_MIN[mode]:
            weak.append((page, text))
    missing = []
    for heading, _ in part.headings:
        if not _real_heading(heading):
            continue
        heading_words = content_words(re.sub(r"^\s*(?:chapter|unit|part|section)?\s*[\divxlc.]+\s*", "", heading, flags=re.I))
        if heading_words and len(heading_words & words) / len(heading_words) < 0.5:
            missing.append(heading)
    return shares, weak, missing


# ---------------------------------------------------------------------------
# Generating one part
# ---------------------------------------------------------------------------
TRANSIENT_WAIT = 20  # seconds before retrying a part Gemini was too busy for


class PartFailed(Exception):
    def __init__(self, message: str, stop: bool = False):
        super().__init__(message)
        self.message = message
        self.stop = stop  # no further requests can succeed (quota, key)


def _ask(prompt: str, mode: str, temperature: float) -> dict | None:
    max_tokens = config.NOTES_DETAILED_MAX_TOKENS if mode == "detailed" else config.NOTES_CONCISE_MAX_TOKENS
    output = call_model(prompt, json_mode=True, temperature=temperature, max_tokens=max_tokens,
                        read_timeout=max(config.STUDY_READ_TIMEOUT, 240))
    data = parse_json(output)
    return data if isinstance(data, dict) and isinstance(data.get("topics"), list) else None


def _call(prompt_for, part: Part, mode: str) -> dict:
    """The model's JSON for a part. Unusable output is retried once; then the
    part is written in two halves (long parts can exceed the output limit)."""
    for attempt in range(2):
        try:
            for temperature in (0.3, 0.5):
                data = _ask(prompt_for(part), mode, temperature)
                if data is not None:
                    return data
            break
        except AIError as exc:
            transient = exc.status_code == 504 or (exc.status_code == 503 and "temporarily" in exc.message)
            if transient and attempt == 0:
                # Gemini is overloaded: the client already retried quickly; wait longer, once.
                logger.info("Notes: Gemini busy for %s; waiting before one more try", _page_range(part.first, part.last))
                time.sleep(TRANSIENT_WAIT)
                continue
            raise PartFailed(exc.message, stop=exc.status_code in (429, 503) and not transient)
    if len(part.pages) < 2:
        raise PartFailed("The AI model's reply for this part could not be read, twice.")
    logger.info("Notes: retrying %s in two halves", _page_range(part.first, part.last))
    middle = len(part.pages) // 2
    merged: dict = {}
    for pages in (part.pages[:middle], part.pages[middle:]):
        half = Part(part.index, pages, {p: part.texts[p] for p in pages},
                    [(h, p) for h, p in part.headings if p in pages], [c for c in part.chunks if c[0] in pages])
        data = _call(prompt_for, half, mode)
        if not merged:
            merged = data
            continue
        for key, value in data.items():
            if isinstance(value, list):
                merged[key] = _as_list(merged.get(key)) + value
    return merged


def _snippet(text: str, length: int = 70) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else text[:length].rsplit(" ", 1)[0] + "…"


def _fill_in_passages(part: Part, weak: list[tuple[int, str]], missing: list[str]) -> list[tuple[int, str]]:
    """The weakly covered chunks plus the chunks where missed headings start, in
    reading order, neighbours joined (overlap removed), within one part's budget."""
    wanted = set(weak)
    for heading in missing:
        for page, text in part.chunks:
            if heading in text:
                wanted.add((page, text))
                break
    passages: list[tuple[int, str]] = []
    used = 0
    for page, text in part.chunks:
        if (page, text) not in wanted:
            continue
        if passages and passages[-1][0] == page:
            passages[-1] = (page, _merge_overlap(passages[-1][1], text))
        else:
            passages.append((page, text))
        used += len(text)
        if used > config.NOTES_DETAILED_PART_CHARS:
            break
    return passages


def write_part(part: Part, plan: Plan, mode: str, filename: str, previous: dict | None) -> dict:
    """Notes for one part: generate, check, and fill in what was missed. Raises PartFailed."""
    checker = Checker(part, plan.rows)
    data = _call(lambda p: notes_prompt(p, plan, mode, filename, previous), part, mode)
    section = clean_part(part, data, checker)
    shares, weak, missing = coverage(part, section, mode)

    if config.NOTES_FILL_IN and (weak or missing) and section["topics"]:
        passages = _fill_in_passages(part, weak, missing)
        pages = sorted({p for p, _ in passages})
        covered = [t["heading"] for t in section["topics"]]
        try:
            extra = _ask(fill_in_prompt(part, mode, filename, passages, missing, covered), mode, 0.3)
        except AIError as exc:
            logger.info("Notes: fill-in for %s failed: %s", _page_range(part.first, part.last), exc.message)
            extra = None
        if extra:
            before = len(section["topics"])
            merge_fill_in(section, clean_part(part, extra, checker))
            logger.info("Notes: fill-in added %d topics for %s", len(section["topics"]) - before, pages)
            shares, weak, missing = coverage(part, section, mode)

    if not section["topics"]:
        raise PartFailed("The AI model wrote no usable notes for these pages.")
    section.update({
        "pages": {"start": part.first, "end": part.last},
        "page_list": part.pages,
        "status": "ok",
        "error": "",
        "coverage": shares,
        "weak_pages": sorted({p for p, _ in weak}),
        "weak_passages": [{"page": p, "start": _snippet(t)} for p, t in weak],
        "missing_headings": missing,
        "citations_corrected": checker.corrected,
        "ai_marked": checker.marked,
        "tables_checked": checker.tables_checked,
    })
    return section


def failed_section(part: Part, message: str) -> dict:
    return {
        "title": _page_range(part.first, part.last).capitalize()
        + (f" (from “{part.headings[0][0]}”)" if part.headings else ""),
        "pages": {"start": part.first, "end": part.last},
        "page_list": part.pages,
        "status": "failed",
        "error": message,
        "topics": [], "definitions": [], "formulas": [], "facts": [], "keywords": [],
        "overview": "", "overview_ai": [],
        "exam": {"short_answer_points": [], "long_answer_questions": [], "questions": [], "common_mistakes": []},
        "coverage": {}, "weak_pages": [], "weak_passages": [], "missing_headings": [], "citations_corrected": 0, "ai_marked": 0,
    }


# ---------------------------------------------------------------------------
# Markdown
# ---------------------------------------------------------------------------
def _cell(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def _ai_quote(lines: list[str]) -> list[str]:
    lines = [l for l in lines if l]
    if not lines:
        return []
    if len(lines) == 1:
        return [f"> **{AI_LABEL}:** {lines[0]}", ""]
    return [f"> **{AI_LABEL}:**"] + [f"> - {l}" for l in lines] + [""]


def render_section(number: int, section: dict, mode: str) -> str:
    pages = section["pages"]
    out = [f"## {number}. {section['title']}", f"*{_page_range(pages['start'], pages['end']).capitalize()}*", ""]
    if section["status"] != "ok":
        out += [f"> **These pages could not be processed:** {section['error']}", ""]
        return "\n".join(out).strip()
    if section["overview"]:
        out += [section["overview"], ""]
    out += _ai_quote(section["overview_ai"])
    for topic in section["topics"]:
        # Topic headings keep the document's own numbering ("3.2 Attention"), so they match the PDF.
        out += [f"### {topic['heading']} {cite(range(topic['pages'][0], topic['pages'][1] + 1))}", ""]
        if topic["content"]:
            out += [topic["content"], ""]
        out += _ai_quote(topic["ai"])
        if topic["takeaways"]:
            out += ["**Key takeaways**", ""] + [f"- {t}" for t in topic["takeaways"]] + [""]

    if section["definitions"]:
        out += ["### Key terms", "", "| Term | Meaning | Page |", "| --- | --- | --- |"]
        for d in section["definitions"]:
            tag = " *(AI explanation)*" if d["ai"] else ""
            out.append(f"| **{_cell(d['term'])}** | {_cell(d['definition'])}{tag} | {d['page'] or ''} |")
        out.append("")
    if section["formulas"]:
        out += ["### Formulas", ""]
        for f in section["formulas"]:
            where = f" {cite([f['page']])}" if f["page"] else ""
            tag = " *(AI-written form: check it against the PDF)*" if f["ai"] else ""
            out.append(f"- `{f['formula']}`{(' — ' + f['meaning']) if f['meaning'] else ''}{where}{tag}")
            for v in f["variables"]:
                out.append(f"  - `{v['symbol']}`: {v['meaning']}{' *(AI explanation)*' if v['ai'] else ''}")
        out.append("")
    facts = [f for f in section["facts"] if not f["ai"]]
    if facts and mode == "detailed":
        out += ["### Important facts and figures", ""]
        out += [f"- {f['text']} {cite([f['page']]) if f['page'] else ''}".rstrip() for f in facts] + [""]
    return "\n".join(out).strip()


def _owners(section: dict) -> dict[int, int]:
    """{id(definition or formula): index of the one topic it belongs to}: the topic
    whose text mentions it, else the narrowest topic containing its page."""
    owners = {}
    topics = section["topics"]
    for item in section["definitions"] + section["formulas"]:
        key = (item.get("term") or re.split(r"[\s=(]", item.get("formula", ""), maxsplit=1)[0]).lower()
        on_page = [i for i, t in enumerate(topics) if item["page"] and t["pages"][0] <= item["page"] <= t["pages"][1]]
        mentions = [i for i in on_page or range(len(topics))
                    if key and key in f"{topics[i]['heading']} {topics[i]['content']}".lower()]
        choice = (mentions or on_page or [None])[0]
        if len(mentions) > 1 or (not mentions and len(on_page) > 1):
            pool = mentions or on_page
            choice = min(pool, key=lambda i: topics[i]["pages"][1] - topics[i]["pages"][0])
        if choice is not None:
            owners[id(item)] = choice
    return owners


def _evidence_topics(sections: list[dict], plan: Plan, limit: int) -> list[str]:
    """Topics ranked by how much of the PDF covers them (pages, definitions, formulas)."""
    ranked = []
    for s in sections:
        owner = _owners(s)
        for i, t in enumerate(s["topics"]):
            first, last = t["pages"]
            span = range(first, last + 1)
            defs = sum(1 for d in s["definitions"] if owner.get(id(d)) == i and not d["ai"])
            forms = sum(1 for f in s["formulas"] if owner.get(id(f)) == i and not f["ai"])
            chars = sum(len(plan.pages.get(p, "")) for p in span)
            score = chars / 2500 + 1.5 * defs + 2 * forms
            reason = [f"{len(span)} page{'s' if len(span) > 1 else ''}"]
            if defs:
                reason.append(f"{defs} definition{'s' if defs > 1 else ''}")
            if forms:
                reason.append(f"{forms} formula{'s' if forms > 1 else ''}")
            ranked.append((score, t["heading"], cite(span), ", ".join(reason)))
    ranked.sort(key=lambda r: -r[0])
    return [f"- **{h}** {c}: {r}" for _, h, c, r in ranked[:limit]]


def _recurring(sections: list[dict], plan: Plan, limit: int) -> list[str]:
    terms = [d["term"] for s in sections for d in s["definitions"] if not d["ai"]]
    terms += [k for s in sections for k in s["keywords"]]
    seen, found = set(), []
    for term in terms:
        key = term.lower().strip()
        if key in seen or len(key) < 3:
            continue
        seen.add(key)
        pattern = re.compile(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])")
        pages = [p for p in sorted(plan.pages) if p not in plan.skipped and pattern.search(plan.pages[p].lower())]
        if len(pages) >= 2:
            found.append((len(pages), term, pages))
    found.sort(key=lambda f: (-f[0], f[1].lower()))
    return [f"- **{t}**: appears on {n} pages {cite(p)}" for n, t, p in found[:limit]]


def render_exam(sections: list[dict], plan: Plan, mode: str) -> str:
    ok = [s for s in sections if s["status"] == "ok"]
    many = mode == "detailed"
    out = [
        "## Exam preparation",
        "",
        "> **How this section was made.** Topics and concepts are ranked by evidence in the PDF itself (how many "
        "pages cover them, how often they recur, how many definitions and formulas they contain). The PDF says "
        "nothing about past exams, so nothing here claims a topic is \"frequently asked\". Questions and answers "
        "were written by AI from the text; answers it could not match to the text are marked.",
        "",
    ]
    topics = _evidence_topics(ok, plan, 12 if many else 8)
    if topics:
        out += ["### Important topics to prepare", ""] + topics + [""]
    recurring = _recurring(ok, plan, 15 if many else 10)
    if recurring:
        out += ["### Frequently testable concepts (most recurring in the PDF)", ""] + recurring + [""]

    seen: set[frozenset] = set()

    def fresh(text: str) -> bool:
        key = frozenset(content_words(text))
        if not key or any(len(key & k) / len(key | k) >= 0.8 for k in seen):
            return False
        seen.add(key)
        return True

    points = [p for s in ok for p in s["exam"]["short_answer_points"] if fresh(p["text"])]
    if points:
        out += ["### Short-answer revision points", ""]
        out += [f"- {p['text']} {cite([p['page']]) if p['page'] else ''}{' *(AI explanation)*' if p['ai'] else ''}".rstrip()
                for p in points] + [""]

    long_answers = [q for s in ok for q in s["exam"]["long_answer_questions"] if fresh(q["question"])]
    if long_answers:
        out += ["### Long-answer questions", ""]
        for n, q in enumerate(long_answers, start=1):
            out += [f"**{n}. {q['question']}** {cite(q['pages'])}".rstrip(), "", q["answer"], ""]
            out += _ai_quote(q["ai"])

    formulas, known = [], set()
    for s in ok:
        for f in s["formulas"]:
            key = re.sub(r"\s", "", f["formula"].lower())
            if key not in known:
                known.add(key)
                formulas.append(f)
    definitions, terms = [], set()
    for s in ok:
        for d in s["definitions"]:
            if d["term"].lower() not in terms:
                terms.add(d["term"].lower())
                definitions.append(d)
    if formulas or definitions:
        out += ["### Important formulas and definitions", ""]
    if formulas:
        out += ["| Formula | Meaning | Page |", "| --- | --- | --- |"]
        out += [f"| `{_cell(f['formula'])}` | {_cell(f['meaning'])}{' *(AI-written form)*' if f['ai'] else ''} | {f['page'] or ''} |"
                for f in formulas] + [""]
    if definitions:
        definitions.sort(key=lambda d: d["term"].lower())
        out += ["| Term | Definition | Page |", "| --- | --- | --- |"]
        out += [f"| **{_cell(d['term'])}** | {_cell(d['definition'])}{' *(AI explanation)*' if d['ai'] else ''} | {d['page'] or ''} |"
                for d in definitions] + [""]

    questions = [q for s in ok for q in s["exam"]["questions"] if fresh(q["question"])]
    if questions:
        out += ["### Practice exam questions with answers", ""]
        for n, q in enumerate(questions, start=1):
            mark = " *(answer includes AI explanation)*" if q["ai"] else ""
            out.append(f"{n}. **{q['question']}**  ")
            out.append(f"   *Answer:* {q['answer']} {cite([q['page']]) if q['page'] else ''}{mark}".rstrip())
        out.append("")

    mistakes = [m for s in ok for m in s["exam"]["common_mistakes"] if fresh(m)]
    if mistakes:
        out += ["### Common mistakes and confusing concepts", "",
                f"> **{AI_LABEL}:** written by AI as teaching guidance; check each point against the notes above.", ""]
        out += [f"- {m}" for m in mistakes] + [""]
    return "\n".join(out).strip()


def build_report(sections: list[dict], plan: Plan, duplicates: int) -> dict:
    failed = [s for s in sections if s["status"] != "ok"]
    def pages_of(section):
        return section.get("page_list") or range(section["pages"]["start"], section["pages"]["end"] + 1)

    # A page shared by a failed part and a written one is listed as failed: part of it is missing.
    failed_pages = sorted({p for s in failed for p in pages_of(s) if p in plan.pages and p not in plan.skipped})
    weak = sorted({p for s in sections for p in s.get("weak_pages", [])})
    processed = sorted({p for s in sections if s["status"] == "ok" for p in pages_of(s)})
    return {
        "page_count": plan.page_count,
        "pages_processed": processed,
        "pages_without_text": plan.without_text,
        "pages_skipped": [{"page": p, "reason": r} for p, r in sorted(plan.skipped.items())],
        "pages_trimmed": plan.trimmed,
        "pages_failed": failed_pages,
        "failed_sections": [{"index": i, "pages": s["pages"], "error": s["error"]}
                            for i, s in enumerate(sections) if s["status"] != "ok"],
        "weak_pages": weak,
        "weak_passages": [w for s in sections for w in s.get("weak_passages", [])][:15],
        "missing_headings": [h for s in sections for h in s.get("missing_headings", [])],
        "citations_corrected": sum(s.get("citations_corrected", 0) for s in sections),
        "ai_marked": sum(s.get("ai_marked", 0) for s in sections),
        "tables_checked": sum(s.get("tables_checked", 0) for s in sections),
        "duplicates_removed": duplicates,
    }


def _pages_list(pages: list[int]) -> str:
    if not pages:
        return ""
    runs, start = [], pages[0]
    for a, b in zip(pages, pages[1:] + [None]):
        if b != a + 1:
            runs.append(str(start) if start == a else f"{start}–{a}")
            start = b
    return ", ".join(runs)


def render_report(report: dict) -> str:
    processed = len(report["pages_processed"])
    out = ["## About these notes", "",
           f"- **Pages turned into notes:** {processed} of {report['page_count']}"
           + (f" (pages {_pages_list(report['pages_processed'])})" if processed else "")]
    if report["pages_without_text"]:
        out.append(f"- **Pages with no readable text (scanned images or blank), not in the notes:** "
                   f"{_pages_list(report['pages_without_text'])}")
    for reason in sorted({s["reason"] for s in report["pages_skipped"]}):
        pages = [s["page"] for s in report["pages_skipped"] if s["reason"] == reason]
        out.append(f"- **Pages left out because they are {reason}:** {_pages_list(pages)}")
    if report.get("pages_trimmed"):
        out.append(f"- **Pages where only the reference list at the end was left out:** {_pages_list(report['pages_trimmed'])}")
    if report["pages_failed"]:
        out.append(f"- **Pages that could not be processed (regenerate their section to try again):** "
                   f"{_pages_list(report['pages_failed'])}")
    if report.get("weak_passages"):
        out.append("- **Passages the notes cover only briefly (often author notes or captions; check them in the PDF):**")
        out += [f"  - p. {w['page']}: “{w['start']}”" for w in report["weak_passages"]]
    if report["missing_headings"]:
        out.append("- **Headings in the PDF the notes may not cover:** " + "; ".join(report["missing_headings"][:20]))
    out.append(f"- **Checks:** every statement was compared with the PDF text; {report['ai_marked']} that the PDF "
               f"doesn't support were moved into labelled AI explanations; {report['citations_corrected']} page "
               f"references were corrected; {report['duplicates_removed']} repeated points were removed.")
    if report.get("tables_checked"):
        out.append(f"- **Values from tables:** {report['tables_checked']} statements quote values from tables whose "
                   "layout the PDF's text lost (so which value belongs to which row can't be checked); each is "
                   "labelled with the page to check.")
    out.append("- Text marked **AI explanation** was added by AI and is not from the PDF. Everything else is from "
               "the PDF, with its page.")
    return "\n".join(out)


def _dedupe(sections: list[dict]) -> int:
    """Remove bullets that repeat a bullet of an earlier section almost word for word."""
    seen: list[set[str]] = []
    removed = 0
    for s in sections:
        for topic in s["topics"]:
            lines = []
            for line in topic["content"].split("\n"):
                if re.match(r"^\s*[-*•]\s+", line):
                    words = content_words(_plain(line))
                    if len(words) >= 6 and any(len(words & w) / len(words | w) >= 0.85 for w in seen):
                        removed += 1
                        continue
                    if len(words) >= 6:
                        seen.append(words)
                lines.append(line)
            topic["content"] = "\n".join(lines)
    return removed


_CONTINUED = re.compile(r"\s*\((?:continued|cont\.?)\)\s*$", re.I)


def _topic_key(heading: str) -> str:
    return re.sub(r"\s+", " ", _CONTINUED.sub("", heading)).strip().lower()


def _join_topics(sections: list[dict]) -> None:
    """One heading per topic. Within a section, a topic the model split in two
    ("4 Why Self-Attention" and "4 Why Self-Attention (continued)") becomes
    one. A topic that runs on into the next section, because a page is shared
    by two parts, is headed "(continued)" there rather than repeated as if new.
    Safe to run again on assembled sections (after regenerating one)."""
    earlier: set[str] = set()
    for s in sections:
        joined: dict[str, dict] = {}
        topics = []
        for topic in s["topics"]:
            key = _topic_key(topic["heading"])
            first = joined.get(key)
            if first is None:
                joined[key] = topic
                topics.append(topic)
                continue
            first["content"] = "\n\n".join(c for c in (first["content"], topic["content"]) if c)
            first["pages"] = [min(first["pages"][0], topic["pages"][0]), max(first["pages"][1], topic["pages"][1])]
            first["ai"] = first["ai"] + [a for a in topic["ai"] if a not in first["ai"]]
            first["takeaways"] = first["takeaways"] + [t for t in topic["takeaways"] if t not in first["takeaways"]]
        for topic in topics:
            key = _topic_key(topic["heading"])
            base = _CONTINUED.sub("", topic["heading"]).strip()
            topic["heading"] = f"{base} (continued)" if key in earlier else base
        s["topics"] = topics
        earlier |= set(joined)


def assemble(document_id: str, mode: str, filename: str, plan: Plan, sections: list[dict]) -> dict:
    _join_topics([s for s in sections if s["status"] == "ok"])
    duplicates = _dedupe([s for s in sections if s["status"] == "ok"])
    report = build_report(sections, plan, duplicates)
    titles = Counter(s["title"].lower() for s in sections)
    for i, s in enumerate(sections):
        s["index"] = i
        if titles[s["title"].lower()] > 1 and s["status"] == "ok" and "(pages" not in s["title"].lower():
            s["title"] = f"{s['title']} ({_page_range(s['pages']['start'], s['pages']['end'])})"
        s["markdown"] = render_section(i + 1, s, mode)
    return {
        "document_id": document_id,
        "mode": mode,
        "filename": filename,
        "generated_at": time.time(),
        "sections": sections,
        "exam": {"title": "Exam preparation", "markdown": render_exam(sections, plan, mode)},
        "report": {**report, "title": "About these notes", "markdown": render_report(report)},
    }


# ---------------------------------------------------------------------------
# Jobs: generation in the background, with progress
# ---------------------------------------------------------------------------
class _Job:
    def __init__(self, document_id: str, mode: str):
        self.document_id, self.mode = document_id, mode
        self.status = "running"   # running | done | failed
        self.total = 0
        self.done = 0
        self.stage = "Reading the document"
        self.sections: list[dict] = []
        self.error = ""
        self.started = time.time()


_results: OrderedDict[tuple[str, str], dict] = OrderedDict()
_jobs: dict[tuple[str, str], _Job] = {}
_lock = threading.Lock()
_regenerating: set[tuple[str, str]] = set()


def _previous(sections: list[dict], index: int) -> dict | None:
    for s in reversed(sections[:index]):
        if s["status"] == "ok":
            return {"title": s["title"], "topics": [t["heading"] for t in s["topics"]]}
    return None


def _filename(document_id: str) -> str:
    return str(vector_store.document_info(document_id).get("filename") or "document.pdf")


def _run(job: _Job) -> None:
    key = (job.document_id, job.mode)
    try:
        plan = make_plan(job.document_id, job.mode)
        filename = _filename(job.document_id)
        job.total = len(plan.parts)
        stop_reason = ""
        sections: list[dict] = []
        for part in plan.parts:
            job.stage = f"Writing notes for {_page_range(part.first, part.last)}"
            if stop_reason:
                sections.append(failed_section(part, stop_reason))
            else:
                try:
                    sections.append(write_part(part, plan, job.mode, filename, _previous(sections, part.index)))
                except PartFailed as exc:
                    logger.warning("Notes: %s failed: %s", _page_range(part.first, part.last), exc.message)
                    sections.append(failed_section(part, exc.message))
                    if exc.stop:
                        stop_reason = exc.message
            job.done += 1
            job.sections = [{**s, "index": i, "markdown": render_section(i + 1, s, job.mode)}
                            for i, s in enumerate(sections)]
        if all(s["status"] != "ok" for s in sections):
            raise StudyToolError(sections[0]["error"] if sections else "No notes could be written.")
        job.stage = "Checking and assembling the notes"
        result = assemble(job.document_id, job.mode, filename, plan, sections)
        with _lock:
            _results[key] = result
            while len(_results) > 32:
                _results.popitem(last=False)
            job.status = "done"
    except vector_store.DocumentNotFound:
        job.error, job.status = "This document is no longer available. Please upload the PDF again.", "failed"
    except (StudyToolError, AIError) as exc:
        job.error, job.status = exc.message, "failed"
    except Exception:
        logger.exception("Notes generation failed")
        job.error, job.status = "Something went wrong while writing the notes.", "failed"


def _snapshot(job: _Job | None, result: dict | None, mode: str) -> dict:
    if job is not None and job.status == "running":
        return {"status": "running", "mode": mode, "error": "",
                "progress": {"done": job.done, "total": job.total, "stage": job.stage,
                             "elapsed": round(time.time() - job.started)},
                "notes": {"sections": job.sections, "exam": None, "report": None} if job.sections else None}
    if result is not None:
        return {"status": "done", "mode": mode, "error": "", "progress": None, "notes": result}
    if job is not None and job.status == "failed":
        return {"status": "failed", "mode": mode, "error": job.error, "progress": None, "notes": None}
    return {"status": "none", "mode": mode, "error": "", "progress": None, "notes": None}


def start(document_id: str, mode: str, refresh: bool = False) -> dict:
    """Start writing notes (or return the ones already written / being written)."""
    vector_store.document_info(document_id)  # DocumentNotFound once deleted or expired
    key = (document_id, mode)
    with _lock:
        job = _jobs.get(key)
        if job and job.status == "running":
            return _snapshot(job, None, mode)
        if not refresh and key in _results:
            return _snapshot(None, _results[key], mode)
        if key in _regenerating:
            raise StudyToolError("A section of these notes is being regenerated. Try again in a moment.")
        _results.pop(key, None)
        job = _jobs[key] = _Job(document_id, mode)
    threading.Thread(target=_run, args=(job,), daemon=True, name=f"notes-{mode}").start()
    return _snapshot(job, None, mode)


def status(document_id: str, mode: str) -> dict:
    key = (document_id, mode)
    with _lock:
        return _snapshot(_jobs.get(key), _results.get(key), mode)


def regenerate_section(document_id: str, mode: str, index: int) -> dict:
    """Write one section again (for example one that failed) and reassemble the notes.

    Raises DocumentNotFound, StudyToolError, AIError and IndexError."""
    key = (document_id, mode)
    with _lock:
        job = _jobs.get(key)
        if job and job.status == "running":
            raise StudyToolError("These notes are still being written. Wait for them to finish first.")
        result = _results.get(key)
        if result is None:
            raise StudyToolError("Generate the notes first.")
        if key in _regenerating:
            raise StudyToolError("This section is already being regenerated.")
        _regenerating.add(key)
    try:
        plan = make_plan(document_id, mode)
        if not 0 <= index < len(plan.parts) or len(plan.parts) != len(result["sections"]):
            raise IndexError(index)
        part = plan.parts[index]
        sections = [dict(s) for s in result["sections"]]
        try:
            sections[index] = write_part(part, plan, mode, result["filename"], _previous(sections, index))
        except PartFailed as exc:
            raise AIError(exc.message, 429 if exc.stop else 502)
        updated = assemble(document_id, mode, result["filename"], plan, sections)
        updated["generated_at"] = result["generated_at"]
        with _lock:
            _results[key] = updated
        return updated
    finally:
        with _lock:
            _regenerating.discard(key)


def forget_document(document_id: str) -> None:
    with _lock:
        for mode in MODES:
            _results.pop((document_id, mode), None)
            _jobs.pop((document_id, mode), None)
