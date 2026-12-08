"""Flashcards from a document: a question or term on the front, the answer on the back.

Reuses the key-point pipeline: the document is split into sections (chapters
when it has them), Gemini writes cards for each section in ONE request, and
every card is checked against that section's text (wording and embedding
similarity, as for key points) before it is kept. Cards carry the section's
topic and the page that supports them. Storage is in study_db.
"""
import logging
import re

import numpy as np

import config
import vector_store
from gemini_client import call_model
from rag import PLAIN_TEXT, _representative_text, plain_math
from study_tools import (
    StudyToolError,
    _Section,
    _as_text,
    _grounded,
    _is_reference_list,
    _pages_label,
    _sections,
    complete_objects,
    content_words,
    parse_json,
    support,
)

logger = logging.getLogger("studygen")


def _prompt(text: str, pages: str, count: int) -> str:
    return (
        f"Make {count} study flashcards for a student from this part of a document ({pages}), "
        "using ONLY the text below.\n"
        "Rules:\n"
        '- "front" is a clear question, or a key term to define (under 20 words).\n'
        '- "back" answers it in one or two sentences (under 45 words), using the facts and wording of the text.\n'
        "- Cover the most important ideas, definitions, formulas and facts. Never make two cards about the same thing.\n"
        "- Do not use outside knowledge.\n"
        '- "topic" names what this part of the document is about, in 2 to 6 words.\n'
        f"- {PLAIN_TEXT}\n"
        "Reply with JSON only, in exactly this shape:\n"
        '{"topic": "...", "cards": [{"front": "...", "back": "..."}]}\n\n'
        f"Text ({pages}):\n{text}"
    )


def clean_topic(value, fallback: str) -> str:
    topic = _as_text(value).strip(" .:-\"'")
    return topic[:60] if 3 <= len(topic) <= 80 else fallback


def _merge(sections: list[_Section], limit: int) -> list[_Section]:
    """At most `limit` sections (one Gemini request each): neighbours are combined."""
    if len(sections) <= limit:
        return sections
    merged = []
    for group in np.array_split(np.arange(len(sections)), limit):
        parts = [sections[i] for i in group]
        labels = [p.label for p in parts if p.label]
        label = labels[0] if len(labels) == 1 else (f"{labels[0]} – {labels[-1]}" if labels else "")
        merged.append(_Section([r for p in parts for r in p.rows], label))
    return merged


def _quotas(total: int, n: int) -> list[int]:
    base, extra = divmod(total, n)
    return [base + (1 if i < extra else 0) for i in range(n)]


def _is_duplicate(card: dict, kept: list[dict]) -> bool:
    front = content_words(card["front"])
    back = content_words(card["back"])
    for other in kept:
        f2, b2 = content_words(other["front"]), content_words(other["back"])
        if front and f2 and len(front & f2) / len(front | f2) > 0.6:
            return True
        if back and b2 and len(back & b2) / len(back | b2) > 0.75:
            return True
    return False


def check_card(raw, section: _Section) -> tuple[dict | None, str]:
    """(card without topic, "") or (None, why it was rejected)."""
    if not isinstance(raw, dict):
        return None, "not an object"
    front = plain_math(_as_text(raw.get("front") or raw.get("question") or raw.get("term")))
    back = plain_math(_as_text(raw.get("back") or raw.get("answer") or raw.get("definition")))
    if not (5 <= len(front) <= 200):
        return None, "front missing or too long"
    if not (2 <= len(back) <= 400):
        return None, "back missing or too long"
    claim = f"{front} {back}"
    (page, similarity), = section.locate([claim])
    if not _grounded(section, claim, similarity):
        return None, "not supported by the document"
    if support(back, section.words) < 0.34 and not re.search(r"\d", back):
        return None, "answer not supported by the document"
    return {"front": front, "back": back, "page": page}, ""


def generate_flashcards(document_id: str, count: int) -> list[dict]:
    """About `count` checked cards, spread over the document's sections.

    Raises vector_store.DocumentNotFound, gemini_client.AIError and StudyToolError.
    """
    rows = vector_store.all_chunks(document_id)
    if not rows:
        raise StudyToolError("This document has no text to make flashcards from.")
    rows = [r for r in rows if not _is_reference_list(r["text"])] or rows
    sections = _merge(_sections(rows), max(1, config.FLASHCARDS_MAX_SECTIONS))
    quotas = _quotas(count, len(sections))

    cards: list[dict] = []
    used_topics: set[str] = set()
    for section, quota in zip(sections, quotas):
        if quota == 0:
            continue
        pages = _pages_label(section.first, section.last)
        ask = min(quota + 2, 14)  # a couple spare for cards that fail the checks
        output = call_model(
            _prompt(_representative_text(section.rows, config.KEYPOINTS_SECTION_CHARS), pages, ask),
            json_mode=True, temperature=0.3, max_tokens=110 * ask + 200,
            read_timeout=config.STUDY_READ_TIMEOUT,
        )
        data = parse_json(output)
        raw_cards = data.get("cards") if isinstance(data, dict) else data
        if not isinstance(raw_cards, list):
            raw_cards = complete_objects(output, "front")  # cut off by the token limit
        fallback = section.label or pages.capitalize()
        topic = clean_topic(data.get("topic") if isinstance(data, dict) else "", fallback)
        # Documents about one subject often get the same topic for every part:
        # tell repeated names apart by their pages.
        if topic.lower() in used_topics:
            topic = f"{topic} ({pages})"
        used_topics.add(topic.lower())
        kept = 0
        for raw in raw_cards:
            if kept == quota:
                break
            card, reason = check_card(raw, section)
            if card and _is_duplicate(card, cards):
                card, reason = None, "duplicate"
            if not card:
                logger.info("Flashcards: rejected a card (%s): %.80s", reason, raw)
                continue
            cards.append({**card, "topic": topic})
            kept += 1

    if not cards:
        raise StudyToolError("The AI model couldn't write flashcards that match this document. Please try again.")

    logger.info("Flashcards: %d/%d for %s", len(cards), count, document_id)
    return cards
